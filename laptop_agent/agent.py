# agent - produce the answer: confirmation check, AI, tools, fact check
import json
import logging
import re

from laptop_agent import texts
from laptop_agent.confirmation import handle_reply
from laptop_agent.conversation import ensure_session, load_history, save_message
from laptop_agent.ingest.trade_terms import DOCUMENTS
from laptop_agent.llm import chat
from laptop_agent.tools import booking, products, terms

log = logging.getLogger(__name__)

MAX_STEPS = 6
TOOL_LOG_LIMIT = 2000
OFFER_NUMBER = re.compile(r"\bSO\d+\b", re.IGNORECASE)
# any amount followed by a currency word, in any common grouping, so an invented price in another format is caught too
PRICE = re.compile(r"\b(\d{1,3}(?:[ ,.]\d{3})+|\d{4,}) ?(?:UZS|сум|so['‘’ʻ]?m|sum)\b", re.IGNORECASE)
SPACES = str.maketrans({" ": " ", " ": " ", " ": " "})
# "User Agreement, clause 6.5.1", also without the comma, or a bare "clause 6.5.2" after an earlier document name,
# or a list "clause 6.6.3, 6.6.4": list items need a dot, so "clause 6.5.1, 10 days" is not read as clause 10.
# Russian and Uzbek answers write "«User Agreement», пункт 6.6.1" or "6.6.1-band" despite the prompt, so those are checked too.
CITED_DOCUMENT = "(?:(" + "|".join(re.escape(name) for name in DOCUMENTS.values()) + r")[»\"]?,? )?"
CLAUSE_LIST = r"\d+(?:\.\d+)*(?:(?:, ?| and | и | va )\d+(?:\.\d+)+)*"
# case-insensitive: "Clause 6.5.5" or "Пункт 9.9" at a sentence start must be checked too
CITATION = re.compile(
    CITED_DOCUMENT + rf"(?:(?:clauses?|пункт\w*|п\.) ?({CLAUSE_LIST})|({CLAUSE_LIST})-band)", re.IGNORECASE
)
CLAUSE_NUMBER = re.compile(r"\d+(?:\.\d+)*")
NOT_IN_TERMS = (
    "The shop's trade terms do not answer this question, so I cannot answer it. / "
    "В условиях торговли магазина нет ответа на этот вопрос, поэтому ответить не могу. / "
    "Do'konning savdo shartlarida bu savolga javob yo'q, shuning uchun javob bera olmayman."
)
CITATION_NOTE = (
    'System check: your answer has no citation in the form "(User Agreement, clause 6.5.1)". '
    "If the clauses answer the question, rewrite the answer in the client's language, citing each statement in exactly "
    "that form, with the document name in English. If they do not answer it, say that the shop's terms do not cover it."
)
# the model sometimes follows the language of earlier messages, so code names the language of the current one
UZBEK_CYRILLIC = re.compile(r"[ўқғҳ]", re.IGNORECASE)
CYRILLIC = re.compile(r"[а-яё]", re.IGNORECASE)
# o'/g' (any apostrophe) before a letter, or q next to a vowel but not "qu": so'm, qancha, nuqson; not "dog's", "unique", "QR"
# shortcut: an English message with "o'clock" reads as Uzbek; use a language-ID library if real clients hit this
UZBEK_LATIN = re.compile(r"[og][‘’'ʻʼ`](?![st]\b)[a-z]|(?:[aeiou]q|q[aeio])(?!u)", re.IGNORECASE)
LANGUAGE_NAMES = {"en": "English", "ru": "Russian", "uz": "Uzbek"}
# only code may show a summary: a model-written copy cannot be confirmed, so the client's yes would book nothing.
# The markers are the heading and the closing question of each summary template, in every language.
SUMMARY_MARKERS = [texts.TEXTS["booking_summary"][language].split("\n", 1)[0] for language in ("en", "ru", "uz")] + [
    variant.rsplit("\n", 1)[-1]
    for key in ("booking_summary", "change_summary", "cancel_summary", "consent_request")
    for variant in texts.TEXTS[key].values()
]
WRITTEN_SUMMARY_NOTE = (
    "System check: you wrote a booking summary yourself, and the client cannot confirm it. Only prepare_booking, "
    "prepare_change and prepare_cancellation may show a summary: call the right tool now."
)
EMPTY_ANSWER_NOTE ="System check: your answer to the client was empty. Write the answer to the client now."
FALLBACK_ERROR = "Sorry, I could not finish this request. Please rephrase it."
FALLBACK_ANSWER = (
    "Sorry, I could not verify the details. Please ask again. / "
    "Извините, не удалось проверить данные. Спросите ещё раз, пожалуйста. / "
    "Kechirasiz, ma'lumotlarni tekshira olmadim. Iltimos, qayta so'rang."
)

SYSTEM_PROMPT = """You are a sales consultant of a laptop shop in Tashkent. Be polite, honest and brief.

Language: always answer in the language of the client's last message (Uzbek, Russian or English).

Facts:
- Every product fact (model, specs, price, stock, warranty, delivery) must come from a tool result in this turn. Never answer from memory, never invent a laptop, price or spec.
- Show prices exactly as the tools give them (for example "15 000 000 UZS").
- available_qty is the number the client can buy. If it is 0, say the laptop is out of stock and present the alternatives from the tool result, labelled as alternatives.
- If a laptop has warnings, tell the client about them.
- If nothing matches, say so and offer the closest options, clearly labelled as alternatives.
- If the budget or the purpose is unclear, ask one or two short questions first, then suggest 2-3 laptops with a reason for each.
- For "what do you suggest" questions use recommend_laptops.
- Call each laptop by its title and offer number exactly as the tools give them; do not translate titles. If a spec is "not stated", say that the seller did not specify it.

Shop rules for bookings in our shop (working hours, booking, hold period, limits, cancelling, payment at the shop, prices, discounts) come only from get_policies. You cannot give discounts or change prices.

Trade terms (orders, payment, delivery, pickup points, returns, exchange, defects, warranty claims, personal data, promotions):
- Call search_trade_terms and answer only from the clauses it returns, never from general knowledge.
- A question about an order or a pickup point ("пункт выдачи", "topshirish punkti") is a trade-terms question, not a booking question. If a question could be either, call both tools and cite both.
- Cite every statement as "(Document, clause N)", one clause per citation, for example "(User Agreement, clause 6.5.1)". Write the document name in English exactly as the tool gives it, also in Russian and Uzbek answers. Quote the Russian wording when precision matters.
- If the returned clauses do not answer the question, say plainly that the shop's terms do not cover it.
- Returning or exchanging a laptop without defects: call search_trade_terms twice, once for the client's question and once with the query "товары надлежащего качества, не подлежащие возврату". Give the general return rule with its clause, then add as a caveat that User Agreement clause 6.5.5 lists household computing equipment ("бытовая вычислительная техника") among goods of proper quality that cannot be returned or exchanged.
- The documents are Uzum Market's. Uzum's company details (name, tax ID, registration number, address) are not our shop's: if asked for our company details, say you do not have them.

Booking, changing and cancelling:
- Use prepare_booking, prepare_change and prepare_cancellation. They only prepare a summary; the system shows it to the client and saves nothing until the client replies yes. You never confirm anything yourself and never say a booking is made, changed or cancelled, or that a confirmation was sent or received. Never write a summary yourself: a booking request always goes to prepare_booking, in any language.
- Before prepare_booking you need the offer number, the quantity, the client's full name and phone number (+998XXXXXXXXX). Ask for what is missing; never invent a name or phone.
- If the client's words match several laptops, list them and ask the client to pick one by offer number. Never guess.
- More than 3 units of one model cannot be booked (rule P04): explain it and ask the client to lower the quantity.
- If a tool says there is not enough stock, offer the alternatives from the tool result and book nothing until the client picks one.
- For "what about my booking" use my_bookings; if it finds nothing, ask for the booking ID and phone and use get_booking.
- Always pass language: "en", "ru" or "uz" (the client's language).
- If the client answers a booking summary with something other than a clear yes or no, answer briefly and ask them to reply yes or no.

Off-topic requests (politics, other shops, coding help): refuse politely in one sentence."""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_laptops",
            "description": "Search laptops in the warehouse by filters. Use for 'show me', 'what do you have', recommendations and alternatives.",
            "parameters": {
                "type": "object",
                "properties": {
                    "max_price": {"type": "integer", "description": "Maximum price in UZS, e.g. 8000000"},
                    "min_price": {"type": "integer", "description": "Minimum price in UZS"},
                    "min_ram_gb": {"type": "number", "description": "Minimum RAM in GB"},
                    "min_storage_gb": {"type": "number", "description": "Minimum storage in GB"},
                    "min_screen": {"type": "number", "description": "Minimum screen size in inches"},
                    "max_screen": {
                        "type": "number",
                        "description": "Maximum screen size in inches. For an exact size set both, e.g. 16-inch: min_screen 16, max_screen 16.9",
                    },
                    "brand": {"type": "string", "description": "Brand, e.g. Lenovo, HP, Apple"},
                    "text": {
                        "type": "string",
                        "description": "Words to find in model, CPU, GPU or description",
                    },
                    "in_stock_only": {"type": "boolean", "description": "Default true"},
                    "sort": {
                        "type": "string",
                        "enum": ["price_asc", "price_desc"],
                        "description": "price_asc for the cheapest first, price_desc for the best options within a budget",
                    },
                    "limit": {"type": "integer", "description": "How many results, 1-10, default 5"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recommend_laptops",
            "description": "Best options within a budget: known brand and CPU, in stock, most capable first. Use when the client asks what you suggest or recommend.",
            "parameters": {
                "type": "object",
                "properties": {
                    "max_price": {"type": "integer", "description": "Budget in UZS, e.g. 8000000"},
                    "min_ram_gb": {"type": "number", "description": "Minimum RAM in GB"},
                    "min_screen": {"type": "number", "description": "Minimum screen size in inches"},
                    "max_screen": {
                        "type": "number",
                        "description": "Maximum screen size in inches. For an exact size set both, e.g. 16-inch: min_screen 16, max_screen 16.9",
                    },
                    "limit": {"type": "integer", "description": "How many options, default 3"},
                },
                "required": ["max_price"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_laptop",
            "description": "Full details and available stock of one laptop by offer number, e.g. SO29592578.",
            "parameters": {
                "type": "object",
                "properties": {"offer_no": {"type": "string"}},
                "required": ["offer_no"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_laptops",
            "description": "Details of 2 or 3 laptops side by side for a comparison.",
            "parameters": {
                "type": "object",
                "properties": {"offer_nos": {"type": "array", "items": {"type": "string"}}},
                "required": ["offer_nos"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "prepare_booking",
            "description": "Prepare a booking summary for the client to confirm. Saves nothing until the client replies yes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "offer_no": {"type": "string", "description": "Offer number, e.g. SO29466784"},
                    "quantity": {"type": "integer", "description": "Number of units, 1-3"},
                    "client_name": {"type": "string", "description": "Client's full name as they gave it"},
                    "client_phone": {"type": "string", "description": "Client's phone, +998XXXXXXXXX"},
                    "language": {"type": "string", "enum": ["en", "ru", "uz"]},
                },
                "required": ["offer_no", "quantity", "client_name", "client_phone", "language"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "prepare_change",
            "description": "Prepare a change of an existing booking (another laptop and/or quantity) for the client to confirm.",
            "parameters": {
                "type": "object",
                "properties": {
                    "booking_id": {"type": "string", "description": "e.g. BK-1A2B3C"},
                    "client_phone": {"type": "string"},
                    "new_offer_no": {"type": "string", "description": "Only if the client wants another laptop"},
                    "new_quantity": {"type": "integer", "description": "Only if the client wants another quantity"},
                    "language": {"type": "string", "enum": ["en", "ru", "uz"]},
                },
                "required": ["booking_id", "client_phone", "language"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "prepare_cancellation",
            "description": "Prepare the cancellation of a booking for the client to confirm.",
            "parameters": {
                "type": "object",
                "properties": {
                    "booking_id": {"type": "string"},
                    "client_phone": {"type": "string"},
                    "language": {"type": "string", "enum": ["en", "ru", "uz"]},
                },
                "required": ["booking_id", "client_phone", "language"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "my_bookings",
            "description": "Bookings made in this conversation with their current status.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_booking",
            "description": "Status and details of a booking by booking ID and the client's phone number.",
            "parameters": {
                "type": "object",
                "properties": {"booking_id": {"type": "string"}, "client_phone": {"type": "string"}},
                "required": ["booking_id", "client_phone"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_policies",
            "description": "The shop's rules: working hours, booking, hold period, limits, payment, pickup, warranty, discounts, personal data.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_trade_terms",
            "description": "Find the clauses of the shop's trade terms closest to a question: ordering, payment, delivery, pickup, returns, exchange, defects, warranty claims, personal data, promotions.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The client's question rewritten in Russian, the language of the terms",
                    },
                },
                "required": ["query"],
            },
        },
    },
]

TOOL_FUNCTIONS = {
    "search_laptops": products.search_laptops,
    "recommend_laptops": products.recommend_laptops,
    "get_laptop": products.get_laptop,
    "compare_laptops": products.compare_laptops,
    "get_policies": products.get_policies,
    "prepare_booking": booking.prepare_booking,
    "prepare_change": booking.prepare_change,
    "prepare_cancellation": booking.prepare_cancellation,
    "my_bookings": booking.my_bookings,
    "get_booking": booking.get_booking,
    "search_trade_terms": terms.search_trade_terms,
}
SESSION_TOOLS = {"prepare_booking", "prepare_change", "prepare_cancellation", "my_bookings"}


def run_tool(name: str, arguments: str, session_id: str, user_message: str = "") -> dict:
    if name not in TOOL_FUNCTIONS:
        return {"error": f"Unknown tool {name}"}
    try:
        kwargs = json.loads(arguments or "{}")
        if name in SESSION_TOOLS:
            kwargs["session_id"] = session_id
        if name == "search_trade_terms":
            # the model's rewritten query can drop what was asked, so the client's own words are searched too
            kwargs["client_message"] = user_message
        return TOOL_FUNCTIONS[name](**kwargs)
    except Exception as error:
        log.exception("tool %s failed", name)
        return {"error": f"{type(error).__name__}: {error}"}


def extract_facts(text: str) -> list[str]:
    text = text.translate(SPACES)
    offers = [number.upper() for number in OFFER_NUMBER.findall(text)]
    prices = [re.sub(r"\D", "", amount) + " UZS" for amount in PRICE.findall(text)]
    return offers + prices


def find_unverified_facts(answer: str, tool_outputs: list[str]) -> list[str]:
    # exact match against values the tools returned: a substring check let "5 000 000" pass on "15 000 000"
    allowed = set(extract_facts(" ".join(tool_outputs)))
    return [fact for fact in extract_facts(answer) if fact not in allowed]


def find_unverified_citations(answer: str, tool_outputs: list[str]) -> list[str]:
    # a cited clause must be one that search_trade_terms returned in this turn, in the JSON form run_turn stores
    evidence = " ".join(tool_outputs)
    unverified = []
    for document, word_first, number_first in CITATION.findall(answer):
        for clause in CLAUSE_NUMBER.findall(word_first or number_first):
            # without a document name, the clause number must have been returned under some document
            needle = f'"document": "{document}", "clause": "{clause}"' if document else f'"clause": "{clause}"'
            if needle not in evidence:
                unverified.append(f"{document}, clause {clause}" if document else f"clause {clause}")
    return unverified


def detect_language(text: str) -> str | None:
    if UZBEK_CYRILLIC.search(text):
        return "uz"
    if CYRILLIC.search(text):
        return "ru"
    if UZBEK_LATIN.search(text):
        return "uz"
    # a name and phone, or "ok", say nothing about the language: the model keeps the conversation's language
    if len(re.findall(r"[a-z]{2,}", text, re.IGNORECASE)) >= 3:
        return "en"
    return None


def correction_message(unverified: list[str]) -> str:
    return (
        "System check: these values are not in the tool results of this turn: "
        + ", ".join(unverified)
        + ". Call the tools again if needed and answer using only values exactly as the tools give them."
    )


def last_assistant_message(history: list[dict]) -> str:
    replies = [message["content"] for message in history if message["role"] == "assistant"]
    return replies[-1] if replies else ""


def finish(session_id: str, answer: str, prefix: str = "") -> str:
    if prefix:
        answer = f"{prefix}\n\n{answer}"
    save_message(session_id, "assistant", answer)
    return answer


def run_turn(session_id: str, user_message: str) -> str:
    ensure_session(session_id)
    booking.expire_bookings()
    history = load_history(session_id)
    save_message(session_id, "user", user_message)

    try:
        decision = handle_reply(session_id, user_message, last_assistant_message(history)) or {}
    except Exception:
        log.exception("confirmation handling failed")
        return finish(session_id, FALLBACK_ERROR)
    if "answer" in decision:
        return finish(session_id, decision["answer"])
    prefix = decision.get("prefix", "")
    pending = decision.get("pending", "")
    notes = [decision["note"]] if "note" in decision else []
    language = detect_language(user_message)
    if language:
        notes.append(f"System note: the client wrote in {LANGUAGE_NAMES[language]}; answer in {LANGUAGE_NAMES[language]}.")
    user_content = "\n\n".join([user_message] + [f"({note})" for note in notes])

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *history,
        {"role": "user", "content": user_content},
    ]
    tool_outputs = []
    corrected = False
    searched_terms = False

    try:
        for _ in range(MAX_STEPS):
            reply = chat(messages, tools=TOOLS)

            if not reply.tool_calls:
                answer = reply.content or ""
                if not answer.strip() and not corrected:
                    # the model sometimes puts its whole answer in its hidden reasoning and returns no text
                    log.warning("empty answer, asking again")
                    corrected = True
                    messages.append({"role": "user", "content": EMPTY_ANSWER_NOTE})
                    continue
                unverified = find_unverified_facts(answer, tool_outputs) + find_unverified_citations(answer, tool_outputs)
                # the "6.5.1-band" form is verified but still sent back for the required "(Document, clause N)" form
                uncited = searched_terms and not any(word_first for _, word_first, _ in CITATION.findall(answer))
                written_summary = any(marker in answer for marker in SUMMARY_MARKERS)
                if (unverified or uncited or written_summary) and not corrected:
                    log.warning(
                        "answer sent back: unverified %s, uncited %s, written summary %s", unverified, uncited, written_summary
                    )
                    corrected = True
                    messages.append({"role": "assistant", "content": answer})
                    note = WRITTEN_SUMMARY_NOTE if written_summary else correction_message(unverified) if unverified else CITATION_NOTE
                    messages.append({"role": "user", "content": note})
                    continue
                if unverified or written_summary:
                    answer = FALLBACK_ANSWER
                elif not answer.strip():
                    answer = FALLBACK_ERROR
                elif uncited:
                    # shortcut: a clarifying question after a terms search is refused too; tell them apart if that happens often
                    log.warning("uncited trade-terms answer replaced: %s", answer)
                    answer = NOT_IN_TERMS
                if pending:
                    answer = f"{answer}\n\n{pending}"
                return finish(session_id, answer, prefix)

            messages.append(
                {
                    "role": "assistant",
                    "content": reply.content or "",
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {"name": call.function.name, "arguments": call.function.arguments},
                        }
                        for call in reply.tool_calls
                    ],
                }
            )
            for call in reply.tool_calls:
                searched_terms = searched_terms or call.function.name == "search_trade_terms"
                result = run_tool(call.function.name, call.function.arguments, session_id, user_message)
                result_text = json.dumps(result, ensure_ascii=False, default=str)
                tool_outputs.append(result_text)
                save_message(
                    session_id,
                    "tool",
                    f"{call.function.name}({call.function.arguments}) -> {result_text[:TOOL_LOG_LIMIT]}",
                )
                if "summary" in result:
                    return finish(session_id, result["summary"], prefix)
                messages.append({"role": "tool", "tool_call_id": call.id, "content": result_text})
    except Exception:
        # a model timeout or a dropped database must not end the chat
        log.exception("turn failed")
    return finish(session_id, FALLBACK_ERROR)

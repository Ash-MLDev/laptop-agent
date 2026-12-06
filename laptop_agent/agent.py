# agent - produce the answer: confirmation check, AI, tools, fact check
import json
import logging
import re

from laptop_agent import texts
from laptop_agent.confirmation import handle_reply
from laptop_agent.conversation import ensure_session, load_history, save_message
from laptop_agent.ingest.trade_terms import DOCUMENTS
from laptop_agent.llm import chat
from laptop_agent.prompt import SYSTEM_PROMPT, TOOLS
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
# Latin Uzbek without o'/g'/q ("Salom, menga noutbuk kerak") has none of these words, so it is not read as English
ENGLISH_WORDS = {
    "the", "a", "an", "is", "are", "i", "you", "what", "how", "do", "does", "can", "my", "your",
    "for", "to", "and", "of", "have", "need", "want", "please", "show", "me", "it",
}
LANGUAGE_NAMES = {"en": "English", "ru": "Russian", "uz": "Uzbek"}
# only code may show a summary: a model-written copy cannot be confirmed, so the client's yes would book nothing.
# The markers are the closing question of each summary template and the booking summary heading, in every language.
SUMMARY_QUESTIONS = [
    variant.rsplit("\n", 1)[-1]
    for key in ("booking_summary", "change_summary", "cancel_summary", "consent_request")
    for variant in texts.TEXTS[key].values()
]
# "Bron ma'lumotlari:" just means "Booking details:", so a status answer may start with it: headings count only without one
SUMMARY_HEADINGS = [variant.split("\n", 1)[0] for variant in texts.TEXTS["booking_summary"].values()]
STATUS_TOOLS = {"my_bookings", "get_booking"}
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
        # the pattern ignores case, so "user agreement" is checked as "User Agreement"
        document = next((name for name in DOCUMENTS.values() if name.lower() == document.lower()), document)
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
    # a name and phone, "ok", or Uzbek without its marks say nothing: the model keeps the conversation's language
    if ENGLISH_WORDS & set(re.findall(r"[a-z]+", text.lower())):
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
    called = set()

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
                uncited = "search_trade_terms" in called and not any(word_first for _, word_first, _ in CITATION.findall(answer))
                written_summary = any(question in answer for question in SUMMARY_QUESTIONS) or (
                    not called & STATUS_TOOLS and any(heading in answer for heading in SUMMARY_HEADINGS)
                )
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
                called.add(call.function.name)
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

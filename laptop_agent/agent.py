import json
import logging
import re

from laptop_agent.conversation import ensure_session, load_history, save_message
from laptop_agent.llm import chat
from laptop_agent.tools import products

log = logging.getLogger(__name__)

MAX_STEPS = 6
TOOL_LOG_LIMIT = 2000
OFFER_NUMBER = re.compile(r"\bSO\d+\b", re.IGNORECASE)
PRICE = re.compile(r"\b\d{1,3}(?: \d{3})+ UZS\b")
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

Shop rules: working hours, booking, hold period, limits, payment, pickup and discounts come only from get_policies. You cannot give discounts or change prices.

Returns, exchange, defects, warranty claims, delivery terms and personal data: do not answer from general knowledge.

Never say a laptop is booked or reserved.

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
                    "max_screen": {"type": "number", "description": "Maximum screen size in inches"},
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
                    "max_screen": {"type": "number", "description": "Maximum screen size in inches"},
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
            "name": "get_policies",
            "description": "The shop's rules: working hours, booking, hold period, limits, payment, pickup, warranty, discounts, personal data.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

TOOL_FUNCTIONS = {
    "search_laptops": products.search_laptops,
    "recommend_laptops": products.recommend_laptops,
    "get_laptop": products.get_laptop,
    "compare_laptops": products.compare_laptops,
    "get_policies": products.get_policies,
}


def run_tool(name: str, arguments: str) -> dict:
    if name not in TOOL_FUNCTIONS:
        return {"error": f"Unknown tool {name}"}
    try:
        kwargs = json.loads(arguments or "{}")
        return TOOL_FUNCTIONS[name](**kwargs)
    except Exception as error:
        log.exception("tool %s failed", name)
        return {"error": f"{type(error).__name__}: {error}"}


def find_unverified_facts(answer: str, tool_outputs: list[str]) -> list[str]:
    evidence = " ".join(tool_outputs).upper()
    answer = answer.replace("\u00a0", " ")
    facts = [number.upper() for number in OFFER_NUMBER.findall(answer)] + PRICE.findall(answer)
    return [fact for fact in facts if fact.upper() not in evidence]


def correction_message(unverified: list[str]) -> str:
    return (
        "System check: these values are not in the tool results of this turn: "
        + ", ".join(unverified)
        + ". Call the tools again if needed and answer using only values exactly as the tools give them."
    )


def run_turn(session_id: str, user_message: str) -> str:
    ensure_session(session_id)
    history = load_history(session_id)
    save_message(session_id, "user", user_message)

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *history,
        {"role": "user", "content": user_message},
    ]
    tool_outputs = []
    corrected = False

    for _ in range(MAX_STEPS):
        reply = chat(messages, tools=TOOLS)

        if not reply.tool_calls:
            answer = reply.content or ""
            unverified = find_unverified_facts(answer, tool_outputs)
            if unverified and not corrected:
                log.warning("unverified facts in answer: %s", unverified)
                corrected = True
                messages.append({"role": "assistant", "content": answer})
                messages.append({"role": "user", "content": correction_message(unverified)})
                continue
            if unverified:
                answer = FALLBACK_ANSWER
            save_message(session_id, "assistant", answer)
            return answer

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
            result = run_tool(call.function.name, call.function.arguments)
            result_text = json.dumps(result, ensure_ascii=False, default=str)
            tool_outputs.append(result_text)
            save_message(
                session_id,
                "tool",
                f"{call.function.name}({call.function.arguments}) -> {result_text[:TOOL_LOG_LIMIT]}",
            )
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result_text})

    answer = "Sorry, I could not finish this request. Please rephrase it."
    save_message(session_id, "assistant", answer)
    return answer

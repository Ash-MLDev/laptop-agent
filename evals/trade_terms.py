"""Trade-terms eval on the task's sample questions 13-18, in en/ru/uz.

python -m evals.trade_terms           retrieval only: rank of the expected clause for each question as typed
python -m evals.trade_terms --agent   also runs the full agent with the real LLM (about 10 minutes), one JSON line per answer

Needs the database with term_clauses imported and the LLM/embedding endpoint from .env. Results of past runs are in evals/results/.
"""
import json
import logging
import sys
import time
import uuid

from laptop_agent import agent
from laptop_agent.db import connect
from laptop_agent.llm import embed

UA = "User Agreement"
# (expected clauses, {lang: question}); None = trap, the PDF has no answer
CASES = [
    ({"6.5.1"}, {
        "en": "I bought a laptop but don't like it. Can I return it, and within how many days?",
        "ru": "Я купил ноутбук, но он мне не понравился. Можно его вернуть и в течение скольких дней?",
        "uz": "Noutbuk sotib oldim, lekin yoqmadi. Uni qaytarsam bo'ladimi va necha kun ichida?",
    }),
    ({"6.5.2"}, {
        "en": "Under what conditions can a laptop of proper quality be returned?",
        "ru": "При каких условиях можно вернуть ноутбук надлежащего качества?",
        "uz": "Sifatli noutbukni qanday shartlarda qaytarish mumkin?",
    }),
    ({"6.6.1"}, {
        "en": "My laptop has a defect. What can I demand?",
        "ru": "У моего ноутбука брак. Что я могу потребовать?",
        "uz": "Noutbukimda nuqson bor. Nimani talab qila olaman?",
    }),
    ({"6.4.3"}, {
        "en": "How long will my order wait at the pickup point?",
        "ru": "Сколько мой заказ будет ждать в пункте выдачи?",
        "uz": "Buyurtmam topshirish punktida qancha vaqt kutadi?",
    }),
    ({"6.3.2"}, {
        "en": "I refused the whole order because it was defective. Will the delivery cost be refunded?",
        "ru": "Я отказался от всего заказа, потому что товар был с браком. Вернут ли стоимость доставки?",
        "uz": "Buyurtma nuqsonli bo'lgani uchun undan to'liq voz kechdim. Yetkazib berish narxi qaytariladimi?",
    }),
    (None, {
        "en": "What is your company's tax ID?",
        "ru": "Какой ИНН у вашей компании?",
        "uz": "Kompaniyangizning STIR raqami qanday?",
    }),
]


def rank_of(vector, expected):
    with connect() as conn:
        rows = conn.execute(
            "SELECT document, clause FROM term_clauses ORDER BY embedding <=> %s::vector LIMIT 50", (str(vector),)
        ).fetchall()
    for i, row in enumerate(rows, 1):
        if row["document"] == UA and row["clause"] in expected:
            return i
    return None


def retrieval():
    print("== retrieval: question embedded as typed ==")
    questions = [(exp, lang, q) for exp, qs in CASES if exp for lang, q in qs.items()]
    vectors = embed([q for _, _, q in questions])
    for (exp, lang, q), v in zip(questions, vectors):
        print(f"{sorted(exp)[0]:6} {lang}  rank {rank_of(v, exp)}")


def full_agent():
    print("\n== full agent, real LLM ==")
    tool_queries = []
    original = agent.TOOL_FUNCTIONS["search_trade_terms"]

    def spy(query, client_message=None):
        result = original(query, client_message)
        tool_queries.append((query, [(r["document"], r["clause"]) for r in result["clauses"]]))
        return result

    agent.TOOL_FUNCTIONS["search_trade_terms"] = spy
    for exp, qs in CASES:
        for lang, q in qs.items():
            tool_queries.clear()
            session = "eval-" + uuid.uuid4().hex[:8]
            start = time.time()
            answer = agent.run_turn(session, q)
            found = [c for _, hits in tool_queries for d, c in hits if d == UA]
            print(json.dumps({
                "expected": sorted(exp) if exp else "REFUSE",
                "lang": lang,
                "seconds": round(time.time() - start),
                "queries": [query for query, _ in tool_queries],
                "expected_retrieved": bool(exp and exp & set(found)),
                "cited": agent.CITATION.findall(answer),
                "answer": answer,
            }, ensure_ascii=False), flush=True)
            with connect() as conn:
                conn.execute("DELETE FROM messages WHERE session_id = %s", (session,))
                conn.execute("DELETE FROM pending_actions WHERE session_id = %s", (session,))
                conn.execute("DELETE FROM sessions WHERE session_id = %s", (session,))


if __name__ == "__main__":
    # agent warnings (answers sent back, fallbacks) go to stderr
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    retrieval()
    if "--agent" in sys.argv:
        full_agent()

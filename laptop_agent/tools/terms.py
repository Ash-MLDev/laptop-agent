from laptop_agent.db import connect
from laptop_agent.llm import embed

TOP_CLAUSES = 5  # the right clause ranked 1st or 2nd for every sample question; 5 leaves room for other wordings

SEARCH = """
    SELECT document, clause, text
    FROM term_clauses
    ORDER BY embedding <=> %s::vector
    LIMIT %s
"""


def search_trade_terms(query: str) -> dict:
    vector = embed([query])[0]
    with connect() as conn:
        rows = conn.execute(SEARCH, (str(vector), TOP_CLAUSES)).fetchall()
    return {"clauses": rows}

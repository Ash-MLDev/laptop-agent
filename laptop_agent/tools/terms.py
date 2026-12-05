from laptop_agent.db import connect
from laptop_agent.llm import embed

TOP_CLAUSES = 5  # the right clause ranked 1st or 2nd for every sample question; 5 leaves room for other wordings

SEARCH = """
    SELECT document, clause, text
    FROM term_clauses
    ORDER BY embedding <=> %s::vector
    LIMIT %s
"""


def search_trade_terms(query: str, client_message: str | None = None) -> dict:
    # the model's Russian query first, then the clauses only the client's own words found (bge-m3 reads all three languages)
    texts = [query, client_message] if client_message else [query]
    clauses = {}
    with connect() as conn:
        for vector in embed(texts):
            for row in conn.execute(SEARCH, (str(vector), TOP_CLAUSES)).fetchall():
                clauses.setdefault((row["document"], row["clause"]), row)
    return {"clauses": list(clauses.values())}

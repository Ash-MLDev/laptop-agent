from laptop_agent.db import connect
from laptop_agent.ingest.trade_terms import split_clauses, with_headings
from laptop_agent.tools import terms

SAMPLE = """\
1. Contents list entry, not a clause
Document 1 of 6 Source: https://legal.uzum.uz/user-agreement.html
Preamble text.
6.
Shopping
6.5.1. The buyer may return goods
within 10 days.
15 days is not a clause number.
309376127. A wrapped tax ID is not one either.
9 .
Claims
Document 2 of 6 Source: https://legal.uzum.uz/application-ua.html
1.1 General rule
"""


def test_split_clauses_keeps_document_and_clause_number():
    assert split_clauses(SAMPLE) == [
        {"document": "User Agreement", "clause": "6", "text": "Shopping"},
        {
            "document": "User Agreement",
            "clause": "6.5.1",
            "text": "The buyer may return goods within 10 days. 15 days is not a clause number. "
            "309376127. A wrapped tax ID is not one either.",
        },
        {"document": "User Agreement", "clause": "9", "text": "Claims"},
        {"document": "Appendix 1 to the User Agreement (EDBS)", "clause": "1.1", "text": "General rule"},
    ]


def test_with_headings_puts_parent_headings_in_front():
    clauses = [
        {"document": "User Agreement", "clause": "6", "text": "Shopping"},
        {"document": "User Agreement", "clause": "6.6", "text": "Defective goods"},
        {"document": "User Agreement", "clause": "6.6.1", "text": "The buyer may demand a replacement."},
        {"document": "Privacy Policy", "clause": "6.6", "text": "Other document"},
    ]
    assert with_headings(clauses) == [
        "Shopping",
        "Shopping Defective goods",
        "Shopping Defective goods The buyer may demand a replacement.",
        "Other document",
    ]


def test_search_trade_terms_returns_closest_clause_first(monkeypatch):
    def unit_vector(position: int) -> list[float]:
        return [1.0 if i == position else 0.0 for i in range(1024)]

    with connect() as conn:
        conn.execute("DELETE FROM term_clauses WHERE document = 'Test document'")
        for clause, position in (("1.1", 0), ("1.2", 1)):
            conn.execute(
                "INSERT INTO term_clauses (document, clause, text, embedding) VALUES ('Test document', %s, 'x', %s::vector)",
                (clause, str(unit_vector(position))),
            )
    # the question's vector points at clause 1.2, so no model call is needed
    monkeypatch.setattr(terms, "embed", lambda texts: [unit_vector(1)])
    try:
        found = [(row["document"], row["clause"]) for row in terms.search_trade_terms("any question")["clauses"]]
        assert found[0] == ("Test document", "1.2")
        assert len(found) == terms.TOP_CLAUSES
    finally:
        with connect() as conn:
            conn.execute("DELETE FROM term_clauses WHERE document = 'Test document'")

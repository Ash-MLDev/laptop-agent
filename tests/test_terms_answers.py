from types import SimpleNamespace

import pytest

from laptop_agent import agent
from laptop_agent.db import connect

RETURN_CLAUSE = {"document": "User Agreement", "clause": "6.5.1", "text": "... в течение 10 календарных дней ..."}
TAX_ID_CLAUSE = {"document": "User Agreement", "clause": "1", "text": "... ИНН: 309376127 ..."}


@pytest.fixture
def session_id(make_session):
    session_id = make_session()
    yield session_id
    with connect() as conn:
        conn.execute("DELETE FROM messages WHERE session_id = %s", (session_id,))
        conn.execute("DELETE FROM sessions WHERE session_id = %s", (session_id,))


def fake_model(monkeypatch, clauses: list[dict], answer: str, first_answers: tuple[str, ...] = ()) -> None:
    """The model searches the terms once, gives first_answers in order, then the same answer every time it is asked."""
    search_call = SimpleNamespace(
        id="call-1", function=SimpleNamespace(name="search_trade_terms", arguments='{"query": "вопрос"}')
    )
    replies = iter(
        [SimpleNamespace(content="", tool_calls=[search_call])]
        + [SimpleNamespace(content=text, tool_calls=None) for text in first_answers]
    )
    monkeypatch.setattr(agent, "chat", lambda messages, tools: next(replies, SimpleNamespace(content=answer, tool_calls=None)))
    monkeypatch.setitem(agent.TOOL_FUNCTIONS, "search_trade_terms", lambda query: {"clauses": clauses})


def test_terms_answer_without_citation_is_refused(monkeypatch, session_id):
    # the trap question: Uzum's tax ID is in the retrieved clause, but an uncited answer never reaches the client
    fake_model(monkeypatch, [TAX_ID_CLAUSE], "Our tax ID is 309376127.")
    assert agent.run_turn(session_id, "What is your company's tax ID?") == agent.NOT_IN_TERMS


def test_citation_of_a_clause_not_retrieved_is_not_shown(monkeypatch, session_id):
    fake_model(monkeypatch, [RETURN_CLAUSE], "You can return it within 14 days (User Agreement, clause 6.5.9).")
    assert agent.run_turn(session_id, "Can I return it?") == agent.FALLBACK_ANSWER


def test_answer_citing_a_retrieved_clause_is_shown(monkeypatch, session_id):
    answer = "You can return it within 10 days (User Agreement, clause 6.5.1)."
    fake_model(monkeypatch, [RETURN_CLAUSE], answer)
    assert agent.run_turn(session_id, "Can I return it?") == answer


def test_empty_answer_is_asked_again(monkeypatch, session_id):
    answer = "You can return it within 10 days (User Agreement, clause 6.5.1)."
    fake_model(monkeypatch, [RETURN_CLAUSE], answer, first_answers=("",))
    assert agent.run_turn(session_id, "Can I return it?") == answer


def test_citation_in_another_form_is_asked_again(monkeypatch, session_id):
    answer = "10 kun ichida qaytarish mumkin (User Agreement, clause 6.5.1)."
    fake_model(monkeypatch, [RETURN_CLAUSE], answer, first_answers=("10 kun ichida qaytarish mumkin (6.5.1-band).",))
    assert agent.run_turn(session_id, "Qaytarsam bo'ladimi?") == answer


def test_citations_in_looser_forms_are_checked_too():
    evidence = ['{"clauses": [{"document": "User Agreement", "clause": "6.5.1", "text": "..."}]}']
    answer = "10 days (User Agreement, clause 6.5.1; clause 6.5.2). Not returnable: User Agreement clause 6.5.5."
    assert agent.find_unverified_citations(answer, evidence) == ["clause 6.5.2", "User Agreement, clause 6.5.5"]

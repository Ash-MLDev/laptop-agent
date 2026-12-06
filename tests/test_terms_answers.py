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
    monkeypatch.setitem(agent.TOOL_FUNCTIONS, "search_trade_terms", lambda query, client_message: {"clauses": clauses})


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


def test_fact_check_needs_exact_values():
    evidence = ['{"offer_no": "SO12345", "price": "15 000 000 UZS"}']
    assert agent.find_unverified_facts("SO12345 costs 15 000 000 UZS, or 15 000 000 сум", evidence) == []
    assert agent.find_unverified_facts("SO1234 costs 5 000 000 UZS", evidence) == ["SO1234", "5000000 UZS"]
    assert agent.find_unverified_facts("It costs 9 999 999 сум or 8,000,000 so'm", evidence) == ["9999999 UZS", "8000000 UZS"]


def test_model_error_gives_fallback_answer(monkeypatch, session_id):
    def broken(messages, tools):
        raise TimeoutError("model timed out")

    monkeypatch.setattr(agent, "chat", broken)
    assert agent.run_turn(session_id, "Hello") == agent.FALLBACK_ERROR


def test_citations_in_looser_forms_are_checked_too():
    evidence = ['{"clauses": [{"document": "User Agreement", "clause": "6.5.1", "text": "..."}]}']
    answer = "10 days (User Agreement, clause 6.5.1; clause 6.5.2). Not returnable: User Agreement clause 6.5.5."
    assert agent.find_unverified_citations(answer, evidence) == ["clause 6.5.2", "User Agreement, clause 6.5.5"]


def test_russian_citations_are_checked():
    evidence = ['{"clauses": [{"document": "User Agreement", "clause": "6.6.1", "text": "..."}]}']
    answer = "Согласно «User Agreement», пункт 6.6.1, можно. См. также пункты 6.6.1 и 6.6.7, п. 6.6.8."
    assert agent.find_unverified_citations(answer, evidence) == ["clause 6.6.7", "clause 6.6.8"]


def test_uzbek_citations_are_checked():
    evidence = ['{"clauses": [{"document": "User Agreement", "clause": "6.6.1", "text": "..."}]}']
    answer = "Mumkin (User Agreement, 6.6.1-band). Shuningdek 6.6.1 va 6.6.7-bandlar, 9-bandga qarang. 3 dona band qilaman."
    assert agent.find_unverified_citations(answer, evidence) == ["clause 6.6.7", "clause 9"]


def test_every_clause_of_a_cited_list_is_checked():
    evidence = ['{"clauses": [{"document": "User Agreement", "clause": "6.6.3", "text": "..."}]}']
    answer = "(User Agreement, clause 6.6.3, 6.6.4), clauses 6.6.3 and 6.6.9. Per clause 6.6.3, 14 days."
    assert agent.find_unverified_citations(answer, evidence) == ["User Agreement, clause 6.6.4", "clause 6.6.9"]


def test_language_of_the_current_message_is_detected():
    for text in ["I bought a laptop but don't like it. Can I return it?", "Is the QR code unique? My dog's laptop broke."]:
        assert agent.detect_language(text) == "en"
    for text in ["Какой у вас график работы?", "да, бронируйте"]:
        assert agent.detect_language(text) == "ru"
    for text in [
        "Talabaman, byudjetim 8 mln so'm, asosan Word va Zoom uchun.",
        "Buyurtmam topshirish punktida qancha vaqt kutadi?",
        "Noutbukimda nuqson bor. Nimani talab qila olaman?",
        "Kompaniyangizning STIR raqami qanday?",
        "Менга ноутбук керак, қанча туради?",
    ]:
        assert agent.detect_language(text) == "uz"
    # Uzbek without o'/g'/q is not English: the model keeps the conversation's language
    for text in ["Salom, menga noutbuk kerak", "Assalomu alaykum, Lenovo bormi?", "Menga arzon noutbuk kerak, byudjetim 7 million"]:
        assert agent.detect_language(text) is None
    for text in ["Aziz Karimov, +998901234567", "yes", "SO29466784"]:
        assert agent.detect_language(text) is None


def test_capitalised_citations_are_checked():
    evidence = ['{"clauses": [{"document": "User Agreement", "clause": "6.5.5", "text": "..."}]}']
    answer = "Clause 6.5.5 of the User Agreement applies. Пункт 9.9 тоже."
    assert agent.find_unverified_citations(answer, evidence) == ["clause 9.9"]


def test_lowercase_document_name_is_verified():
    evidence = ['{"document": "User Agreement", "clause": "6.5.1", "text": "..."}']
    assert agent.find_unverified_citations("Yes (user agreement, clause 6.5.1).", evidence) == []

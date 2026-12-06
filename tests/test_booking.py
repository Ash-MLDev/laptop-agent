import threading
from types import SimpleNamespace

from laptop_agent import agent
from laptop_agent.confirmation import classify_reply, handle_reply
from laptop_agent.conversation import save_message
from laptop_agent.db import connect
from laptop_agent.tools.products import search_laptops
from laptop_agent.staff import complete_booking
from laptop_agent.tools.booking import (
    expire_bookings,
    normalize_phone,
    prepare_booking,
    prepare_cancellation,
    prepare_change,
)

NAME = "Aziz Karimov"
PHONE = "+998901234567"


def query_one(sql: str, params: tuple = ()) -> dict:
    with connect() as conn:
        return conn.execute(sql, params).fetchone()


def count_bookings(offer_no: str) -> int:
    return query_one("SELECT count(*) AS n FROM bookings WHERE offer_no = %s", (offer_no,))["n"]


def available(offer_no: str) -> int:
    return query_one("SELECT available_qty FROM laptops_available WHERE offer_no = %s", (offer_no,))["available_qty"]


def book(session_id: str, offer_no: str, quantity: int = 1) -> str:
    summary = prepare_booking(session_id, offer_no, quantity, NAME, PHONE, "ru")["summary"]
    answer = handle_reply(session_id, "да", summary)["answer"]
    return answer.split("Номер брони: ")[1].split(".")[0]


def test_replies_are_classified_strictly():
    assert classify_reply("Да!") == "yes"
    assert classify_reply("ha") == "yes"
    assert classify_reply("yo‘q") == "no"
    for vague in ["maybe", "sounds good, but…", "ok", "да, но позже", ""]:
        assert classify_reply(vague) is None


def test_phone_is_normalized():
    assert normalize_phone("+998 90 123-45-67") == PHONE
    assert normalize_phone("998901234567") == PHONE
    assert normalize_phone("901234567") == PHONE
    assert normalize_phone("+7 901 234 56 78") is None


def test_prepare_saves_no_booking(make_laptop, make_session):
    offer_no, session_id = make_laptop(), make_session()
    result = prepare_booking(session_id, offer_no, 1, NAME, PHONE, "ru")
    assert "Сводка брони" in result["summary"]
    assert count_bookings(offer_no) == 0


def test_yes_to_summary_creates_booking(make_laptop, make_session):
    offer_no, session_id = make_laptop(), make_session()
    booking_id = book(session_id, offer_no)
    row = query_one("SELECT status, confirmation_message, total_uzs FROM bookings WHERE booking_id = %s", (booking_id,))
    assert row == {"status": "confirmed", "confirmation_message": "да", "total_uzs": 5_000_000}
    assert available(offer_no) == 0
    event = query_one("SELECT new_status, actor FROM booking_events WHERE booking_id = %s", (booking_id,))
    assert event == {"new_status": "confirmed", "actor": "client"}


def test_vague_reply_books_nothing(make_laptop, make_session):
    offer_no, session_id = make_laptop(), make_session()
    summary = prepare_booking(session_id, offer_no, 1, NAME, PHONE, "en")["summary"]
    assert handle_reply(session_id, "sounds good, but…", summary) == {"pending": summary}
    assert count_bookings(offer_no) == 0


def test_yes_after_a_vague_reply_books(monkeypatch, make_laptop, make_session):
    # the live demo bug: after "maybe" the model's reply hid the summary, so the next yes confirmed nothing
    offer_no, session_id = make_laptop(), make_session()
    summary = prepare_booking(session_id, offer_no, 1, NAME, PHONE, "en")["summary"]
    save_message(session_id, "assistant", summary)
    monkeypatch.setattr(agent, "chat", lambda messages, tools: SimpleNamespace(content='Please reply "yes" or "no".', tool_calls=None))
    assert agent.run_turn(session_id, "maybe").endswith(summary)
    assert count_bookings(offer_no) == 0
    assert agent.run_turn(session_id, "yes").startswith("Booked.")
    assert count_bookings(offer_no) == 1


def test_search_hides_expired_offers_and_echoes_budget(make_laptop):
    offer_no = make_laptop(valid_until="2026-01-01")
    result = search_laptops(text="Testbrand", max_price=6_000_000)
    assert offer_no not in [card["offer_no"] for card in result["results"]]
    assert result["max_price"] == "6 000 000 UZS"


def test_no_declines_summary(make_laptop, make_session):
    offer_no, session_id = make_laptop(), make_session()
    summary = prepare_booking(session_id, offer_no, 1, NAME, PHONE, "en")["summary"]
    assert "nothing was saved" in handle_reply(session_id, "no", summary)["answer"]
    assert count_bookings(offer_no) == 0
    assert handle_reply(session_id, "yes", summary) is None


def test_yes_to_a_later_question_goes_to_the_model(make_laptop, make_session):
    offer_no, session_id = make_laptop(), make_session()
    summary = prepare_booking(session_id, offer_no, 1, NAME, PHONE, "en")["summary"]
    assert handle_reply(session_id, "yes", "Shall I show cheaper models?") is None
    assert count_bookings(offer_no) == 0
    # the old summary is closed, so a later yes cannot book it
    assert handle_reply(session_id, "yes", summary) is None


def test_no_to_a_later_question_keeps_nothing_pending(make_laptop, make_session):
    offer_no, session_id = make_laptop(), make_session()
    prepare_booking(session_id, offer_no, 1, NAME, PHONE, "en")
    assert handle_reply(session_id, "no", "Do you need a bag too?") is None
    assert count_bookings(offer_no) == 0


def test_summary_older_than_15_minutes_is_refused(make_laptop, make_session):
    offer_no, session_id = make_laptop(), make_session()
    summary = prepare_booking(session_id, offer_no, 1, NAME, PHONE, "en")["summary"]
    with connect() as conn:
        conn.execute("UPDATE pending_actions SET shown_at = now() - interval '16 minutes' WHERE session_id = %s", (session_id,))
    answer = handle_reply(session_id, "yes", summary)["answer"]
    assert "Booking summary" in answer
    assert count_bookings(offer_no) == 0


def test_price_change_needs_new_confirmation(make_laptop, make_session):
    offer_no, session_id = make_laptop(), make_session()
    summary = prepare_booking(session_id, offer_no, 1, NAME, PHONE, "en")["summary"]
    with connect() as conn:
        conn.execute("UPDATE laptops SET price_uzs = 5500000 WHERE offer_no = %s", (offer_no,))
    answer = handle_reply(session_id, "yes", summary)["answer"]
    assert "5 500 000 UZS" in answer
    assert count_bookings(offer_no) == 0


def test_offer_that_lapses_before_yes_is_refused(make_laptop, make_session):
    offer_no, session_id = make_laptop(), make_session()
    summary = prepare_booking(session_id, offer_no, 1, NAME, PHONE, "en")["summary"]
    with connect() as conn:
        conn.execute("UPDATE laptops SET offer_valid_until = current_date - 1 WHERE offer_no = %s", (offer_no,))
    assert "no longer possible" in handle_reply(session_id, "yes", summary)["answer"]
    assert count_bookings(offer_no) == 0


def test_more_than_three_units_is_refused(make_laptop, make_session):
    offer_no, session_id = make_laptop(stock_qty=10), make_session()
    result = prepare_booking(session_id, offer_no, 5, NAME, PHONE, "en")
    assert "P04" in result["error"]
    assert "summary" not in result


def test_not_enough_stock_is_refused(make_laptop, make_session):
    offer_no, session_id = make_laptop(stock_qty=1), make_session()
    result = prepare_booking(session_id, offer_no, 2, NAME, PHONE, "en")
    assert result["available_qty"] == 1
    assert "summary" not in result


def test_expired_offer_is_refused(make_laptop, make_session):
    offer_no, session_id = make_laptop(valid_until="2026-01-01"), make_session()
    result = prepare_booking(session_id, offer_no, 1, NAME, PHONE, "en")
    assert "expired" in result["error"]


def test_consent_is_asked_before_personal_data(make_laptop, make_session):
    offer_no, session_id = make_laptop(), make_session(consent=False)
    summary = prepare_booking(session_id, offer_no, 1, NAME, PHONE, "en")["summary"]
    assert "P10" in summary
    assert query_one("SELECT kind FROM pending_actions WHERE session_id = %s", (session_id,))["kind"] == "consent"
    result = handle_reply(session_id, "yes", summary)
    assert "prepare_booking" in result["note"]
    assert query_one("SELECT pd_consent_at FROM sessions WHERE session_id = %s", (session_id,))["pd_consent_at"]
    assert count_bookings(offer_no) == 0


def test_stock_never_goes_negative_with_parallel_yes(make_laptop, make_session):
    offer_no = make_laptop(stock_qty=1)
    sessions = [make_session() for _ in range(5)]
    summaries = [prepare_booking(s, offer_no, 1, NAME, PHONE, "en")["summary"] for s in sessions]
    start = threading.Barrier(len(sessions))

    def confirm(session_id: str, summary: str) -> None:
        start.wait()
        handle_reply(session_id, "yes", summary)

    threads = [threading.Thread(target=confirm, args=pair) for pair in zip(sessions, summaries)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert count_bookings(offer_no) == 1
    assert available(offer_no) == 0


def test_double_yes_books_once(make_laptop, make_session):
    offer_no, session_id = make_laptop(stock_qty=3), make_session()
    summary = prepare_booking(session_id, offer_no, 1, NAME, PHONE, "en")["summary"]
    handle_reply(session_id, "yes", summary)
    assert handle_reply(session_id, "yes", summary) is None
    assert count_bookings(offer_no) == 1


def test_cancel_after_yes(make_laptop, make_session):
    offer_no, session_id = make_laptop(), make_session()
    booking_id = book(session_id, offer_no)
    summary = prepare_cancellation(session_id, booking_id, PHONE, "en")["summary"]
    assert count_bookings(offer_no) == 1
    assert "is cancelled" in handle_reply(session_id, "yes", summary)["answer"]
    row = query_one("SELECT status, cancelled_at FROM bookings WHERE booking_id = %s", (booking_id,))
    assert row["status"] == "cancelled" and row["cancelled_at"] is not None
    assert available(offer_no) == 1


def test_cancel_needs_matching_phone(make_laptop, make_session):
    offer_no, session_id = make_laptop(), make_session()
    booking_id = book(session_id, offer_no)
    assert "error" in prepare_cancellation(session_id, booking_id, "+998900000000", "en")


def test_change_quantity_after_yes(make_laptop, make_session):
    offer_no, session_id = make_laptop(stock_qty=3), make_session()
    booking_id = book(session_id, offer_no)
    summary = prepare_change(session_id, booking_id, PHONE, "en", new_quantity=3)["summary"]
    handle_reply(session_id, "yes", summary)
    row = query_one("SELECT quantity, total_uzs FROM bookings WHERE booking_id = %s", (booking_id,))
    assert row == {"quantity": 3, "total_uzs": 15_000_000}
    assert available(offer_no) == 0


def test_change_to_zero_quantity_is_refused(make_laptop, make_session):
    offer_no, session_id = make_laptop(stock_qty=3), make_session()
    booking_id = book(session_id, offer_no)
    result = prepare_change(session_id, booking_id, PHONE, "en", new_quantity=0)
    assert "at least 1" in result["error"]
    assert query_one("SELECT quantity FROM bookings WHERE booking_id = %s", (booking_id,))["quantity"] == 1


def test_expired_booking_releases_stock(make_laptop, make_session):
    offer_no, session_id = make_laptop(), make_session()
    booking_id = book(session_id, offer_no)
    with connect() as conn:
        conn.execute("UPDATE bookings SET expires_at = now() - interval '1 minute' WHERE booking_id = %s", (booking_id,))
    assert available(offer_no) == 1
    expire_bookings()
    assert query_one("SELECT status FROM bookings WHERE booking_id = %s", (booking_id,))["status"] == "expired"
    event = query_one(
        "SELECT actor FROM booking_events WHERE booking_id = %s AND new_status = 'expired'", (booking_id,)
    )
    assert event["actor"] == "system"


def test_completed_booking_takes_stock(make_laptop, make_session):
    offer_no, session_id = make_laptop(stock_qty=2), make_session()
    booking_id = book(session_id, offer_no)
    assert complete_booking(booking_id).endswith("completed")
    assert query_one("SELECT stock_qty FROM laptops WHERE offer_no = %s", (offer_no,))["stock_qty"] == 1
    assert available(offer_no) == 1
    assert complete_booking(booking_id).startswith(booking_id + ": cannot complete")


def test_summary_written_by_the_model_is_never_shown(monkeypatch, make_laptop, make_session):
    # live demo bug: the model wrote its own copy of a summary, so the client's "ha" confirmed nothing
    offer_no, session_id = make_laptop(), make_session()
    fake = prepare_booking(session_id, offer_no, 1, NAME, PHONE, "en")["summary"]
    with connect() as conn:
        conn.execute("DELETE FROM pending_actions WHERE session_id = %s", (session_id,))
    monkeypatch.setattr(agent, "chat", lambda messages, tools: SimpleNamespace(content=fake, tool_calls=None))
    assert agent.run_turn(session_id, "Book it") == agent.FALLBACK_ANSWER
    assert count_bookings(offer_no) == 0


def test_status_answer_with_a_summary_heading_is_shown(monkeypatch, make_session):
    # "Bron ma'lumotlari:" means "Booking details:": after my_bookings it is a status answer, not a written summary
    session_id = make_session()
    status_call = SimpleNamespace(id="call-1", function=SimpleNamespace(name="my_bookings", arguments="{}"))
    answer = "Bron ma'lumotlari:\n- Bronlar topilmadi."
    replies = iter([SimpleNamespace(content="", tool_calls=[status_call]), SimpleNamespace(content=answer, tool_calls=None)])
    monkeypatch.setattr(agent, "chat", lambda messages, tools: next(replies))
    assert agent.run_turn(session_id, "Bronim qanday?") == answer

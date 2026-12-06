import uuid

import pytest

from laptop_agent.db import connect
from laptop_agent.ingest.migrate import migrate

TEST_OFFER = "SO999000001"
TEST_SESSION_PREFIX = "test-"


@pytest.fixture(scope="session")
def database():
    # not autouse: tests of pure logic (reply classifier, regexes, chunking) run without the database
    migrate()


def remove_test_data() -> None:
    with connect() as conn:
        conn.execute(
            "DELETE FROM booking_events WHERE booking_id IN (SELECT booking_id FROM bookings WHERE offer_no = %s)",
            (TEST_OFFER,),
        )
        conn.execute("DELETE FROM pending_actions WHERE session_id LIKE %s", (TEST_SESSION_PREFIX + "%",))
        conn.execute("DELETE FROM bookings WHERE offer_no = %s", (TEST_OFFER,))
        conn.execute("DELETE FROM messages WHERE session_id LIKE %s", (TEST_SESSION_PREFIX + "%",))
        conn.execute("DELETE FROM sessions WHERE session_id LIKE %s", (TEST_SESSION_PREFIX + "%",))
        conn.execute("DELETE FROM laptops WHERE offer_no = %s", (TEST_OFFER,))


@pytest.fixture
def make_laptop(database):
    remove_test_data()

    def create(stock_qty: int = 1, price_uzs: int = 5_000_000, valid_until: str = "2099-01-01") -> str:
        with connect() as conn:
            conn.execute(
                """
                INSERT INTO laptops (offer_no, brand, model, cpu, price_uzs, stock_qty, offer_valid_until)
                VALUES (%s, 'Testbrand', 'Test Laptop 15', 'Test CPU', %s, %s, %s)
                """,
                (TEST_OFFER, price_uzs, stock_qty, valid_until),
            )
        return TEST_OFFER

    yield create
    remove_test_data()


@pytest.fixture
def make_session(database):
    def create(consent: bool = True) -> str:
        session_id = TEST_SESSION_PREFIX + uuid.uuid4().hex[:8]
        with connect() as conn:
            conn.execute(
                "INSERT INTO sessions (session_id, pd_consent_at) VALUES (%s, CASE WHEN %s THEN now() END)",
                (session_id, consent),
            )
        return session_id

    return create

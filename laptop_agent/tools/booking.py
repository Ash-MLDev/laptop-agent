import re
import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

from laptop_agent import texts
from laptop_agent.db import connect
from laptop_agent.tools.products import find_alternatives, format_uzs, laptop_title

HOLD_HOURS = 48
MAX_UNITS = 3
LANGUAGES = {"en", "ru", "uz"}
PHONE = re.compile(r"^\+998\d{9}$")
TASHKENT = ZoneInfo("Asia/Tashkent")
NOT_FOUND = "No booking with this ID and phone number."

BOOKING_WITH_LAPTOP = """
    SELECT b.*, l.brand, l.model
    FROM bookings b JOIN laptops l ON l.offer_no = b.offer_no
"""

EXPIRE_BOOKINGS = """
    WITH expired AS (
        UPDATE bookings SET status = 'expired'
        WHERE status = 'confirmed' AND expires_at <= now()
        RETURNING booking_id
    )
    INSERT INTO booking_events (booking_id, old_status, new_status, actor, note)
    SELECT booking_id, 'confirmed', 'expired', 'system', 'hold period ended' FROM expired
"""

START_ACTION = """
    INSERT INTO pending_actions (
        session_id, kind, shown_text, booking_id, offer_no, quantity,
        unit_price_uzs, total_uzs, client_name, client_phone, language
    ) VALUES (
        %(session_id)s, %(kind)s, %(shown_text)s, %(booking_id)s, %(offer_no)s, %(quantity)s,
        %(unit_price_uzs)s, %(total_uzs)s, %(client_name)s, %(client_phone)s, %(language)s
    )
"""


def pick_language(language: str | None) -> str:
    return language if language in LANGUAGES else "en"


def normalize_phone(phone: str | None) -> str | None:
    digits = re.sub(r"[\s\-()]", "", phone or "")
    if digits.startswith("998"):
        digits = "+" + digits
    if re.fullmatch(r"\d{9}", digits):
        digits = "+998" + digits
    return digits if PHONE.match(digits) else None


def format_time(moment: datetime) -> str:
    return moment.astimezone(TASHKENT).strftime("%d.%m.%Y %H:%M")


def new_booking_id() -> str:
    return "BK-" + secrets.token_hex(3).upper()


def log_event(conn, booking_id: str, old_status: str | None, new_status: str, actor: str, note: str) -> None:
    conn.execute(
        "INSERT INTO booking_events (booking_id, old_status, new_status, actor, note) VALUES (%s, %s, %s, %s, %s)",
        (booking_id, old_status, new_status, actor, note),
    )


def expire_bookings() -> int:
    with connect() as conn:
        return conn.execute(EXPIRE_BOOKINGS).rowcount


def start_action(conn, session_id: str, kind: str, shown_text: str, **fields) -> None:
    conn.execute(
        "UPDATE pending_actions SET status = 'superseded' WHERE session_id = %s AND status = 'pending'",
        (session_id,),
    )
    params = {
        "booking_id": None, "offer_no": None, "quantity": None, "unit_price_uzs": None,
        "total_uzs": None, "client_name": None, "client_phone": None, "language": "en",
        **fields, "session_id": session_id, "kind": kind, "shown_text": shown_text,
    }
    conn.execute(START_ACTION, params)


def check_quantity(quantity: int) -> str | None:
    if quantity < 1:
        return "Quantity must be at least 1."
    if quantity > MAX_UNITS:
        return (
            f"Shop rule P04: at most {MAX_UNITS} units of one model in one booking. "
            "Explain the limit and ask the client to lower the quantity."
        )
    return None


def offer_expired(laptop: dict) -> bool:
    return laptop["offer_valid_until"] < datetime.now(TASHKENT).date()


def check_laptop(laptop: dict | None, offer_no: str, quantity: int, own_units: int = 0) -> dict | None:
    if laptop is None:
        return {"error": f"There is no laptop {offer_no} in the warehouse."}
    if offer_expired(laptop):
        return {"error": f"The offer {offer_no} expired on {laptop['offer_valid_until']} and cannot be booked."}
    if "price_suspicious" in laptop["data_flags"]:
        return {"error": "This offer has an unrealistic price and cannot be booked through the chat."}
    available = max(laptop["available_qty"], 0) + own_units
    if available < quantity:
        alternatives = [card for card in find_alternatives(laptop) if card["offer_no"] != offer_no]
        return {
            "error": f"Only {available} unit(s) of {offer_no} available. Offer the alternatives; book nothing until the client picks one.",
            "available_qty": available,
            "alternatives": alternatives,
        }
    return None


def booking_card(row: dict) -> dict:
    return {
        "booking_id": row["booking_id"],
        "status": row["status"],
        "title": laptop_title(row["brand"], row["model"]),
        "offer_no": row["offer_no"],
        "quantity": row["quantity"],
        "unit_price": format_uzs(row["unit_price_uzs"]),
        "total": format_uzs(row["total_uzs"]),
        "client_name": row["client_name"],
        "client_phone": row["client_phone"],
        "created_at": format_time(row["created_at"]),
        "held_until": format_time(row["expires_at"]),
    }


def find_booking(conn, booking_id: str, client_phone: str) -> dict | None:
    row = conn.execute(
        BOOKING_WITH_LAPTOP + " WHERE b.booking_id = %s", (booking_id.strip().upper(),)
    ).fetchone()
    if row is None or row["client_phone"] != normalize_phone(client_phone):
        return None
    return row


def prepare_consent(session_id: str, language: str) -> dict:
    shown = texts.render("consent_request", language)
    with connect() as conn:
        start_action(conn, session_id, "consent", shown, language=language)
    return {"summary": shown}


def prepare_booking(
    session_id: str,
    offer_no: str,
    quantity: int,
    client_name: str,
    client_phone: str,
    language: str = "en",
) -> dict:
    language = pick_language(language)
    offer_no = offer_no.strip().upper()
    quantity = int(quantity)
    name = " ".join(client_name.split())
    phone = normalize_phone(client_phone)

    quantity_error = check_quantity(quantity)
    if quantity_error:
        return {"error": quantity_error}
    if len(name.split()) < 2:
        return {"error": "Ask the client for their full name (first and last name)."}
    if phone is None:
        return {"error": "The phone number must look like +998XXXXXXXXX. Ask the client again."}

    with connect() as conn:
        laptop = conn.execute("SELECT * FROM laptops_available WHERE offer_no = %s", (offer_no,)).fetchone()
        problem = check_laptop(laptop, offer_no, quantity)
        if problem:
            return problem

        session = conn.execute("SELECT pd_consent_at FROM sessions WHERE session_id = %s", (session_id,)).fetchone()
        if session is None or session["pd_consent_at"] is None:
            return prepare_consent(session_id, language)

        total = laptop["price_uzs"] * quantity
        shown = texts.render(
            "booking_summary",
            language,
            title=laptop_title(laptop["brand"], laptop["model"]),
            offer_no=offer_no,
            quantity=quantity,
            unit_price=format_uzs(laptop["price_uzs"]),
            total=format_uzs(total),
            name=name,
            phone=phone,
            hold_hours=HOLD_HOURS,
        )
        start_action(
            conn, session_id, "create", shown,
            offer_no=offer_no, quantity=quantity, unit_price_uzs=laptop["price_uzs"], total_uzs=total,
            client_name=name, client_phone=phone, language=language,
        )
    return {"summary": shown}


def prepare_change(
    session_id: str,
    booking_id: str,
    client_phone: str,
    language: str = "en",
    new_offer_no: str | None = None,
    new_quantity: int | None = None,
) -> dict:
    language = pick_language(language)
    with connect() as conn:
        booking = find_booking(conn, booking_id, client_phone)
        if booking is None:
            return {"error": NOT_FOUND}
        if booking["status"] != "confirmed":
            return {"error": f"Booking {booking['booking_id']} is {booking['status']}; only confirmed bookings can be changed."}

        offer_no = (new_offer_no or booking["offer_no"]).strip().upper()
        quantity = int(booking["quantity"] if new_quantity is None else new_quantity)
        if offer_no == booking["offer_no"] and quantity == booking["quantity"]:
            return {"error": "The new laptop and quantity are the same as in the booking; nothing to change."}
        quantity_error = check_quantity(quantity)
        if quantity_error:
            return {"error": quantity_error}

        laptop = conn.execute("SELECT * FROM laptops_available WHERE offer_no = %s", (offer_no,)).fetchone()
        own_units = booking["quantity"] if offer_no == booking["offer_no"] else 0
        problem = check_laptop(laptop, offer_no, quantity, own_units)
        if problem:
            return problem

        total = laptop["price_uzs"] * quantity
        shown = texts.render(
            "change_summary",
            language,
            booking_id=booking["booking_id"],
            old_title=laptop_title(booking["brand"], booking["model"]),
            old_offer_no=booking["offer_no"],
            old_quantity=booking["quantity"],
            old_total=format_uzs(booking["total_uzs"]),
            new_title=laptop_title(laptop["brand"], laptop["model"]),
            new_offer_no=offer_no,
            new_quantity=quantity,
            new_total=format_uzs(total),
            expires_at=format_time(booking["expires_at"]),
        )
        start_action(
            conn, session_id, "change", shown,
            booking_id=booking["booking_id"], offer_no=offer_no, quantity=quantity,
            unit_price_uzs=laptop["price_uzs"], total_uzs=total,
            client_phone=booking["client_phone"], language=language,
        )
    return {"summary": shown}


def prepare_cancellation(session_id: str, booking_id: str, client_phone: str, language: str = "en") -> dict:
    language = pick_language(language)
    with connect() as conn:
        booking = find_booking(conn, booking_id, client_phone)
        if booking is None:
            return {"error": NOT_FOUND}
        if booking["status"] != "confirmed":
            return {"error": f"Booking {booking['booking_id']} is {booking['status']}; only confirmed bookings can be cancelled."}

        shown = texts.render(
            "cancel_summary",
            language,
            booking_id=booking["booking_id"],
            title=laptop_title(booking["brand"], booking["model"]),
            offer_no=booking["offer_no"],
            quantity=booking["quantity"],
            total=format_uzs(booking["total_uzs"]),
        )
        start_action(
            conn, session_id, "cancel", shown,
            booking_id=booking["booking_id"], offer_no=booking["offer_no"], quantity=booking["quantity"],
            total_uzs=booking["total_uzs"], client_phone=booking["client_phone"], language=language,
        )
    return {"summary": shown}


def get_booking(booking_id: str, client_phone: str) -> dict:
    with connect() as conn:
        booking = find_booking(conn, booking_id, client_phone)
    if booking is None:
        return {"error": NOT_FOUND}
    return booking_card(booking)


def my_bookings(session_id: str) -> dict:
    with connect() as conn:
        rows = conn.execute(
            BOOKING_WITH_LAPTOP + " WHERE b.session_id = %s ORDER BY b.created_at DESC LIMIT 5",
            (session_id,),
        ).fetchall()
    if not rows:
        return {"bookings": [], "message": "No bookings in this conversation. Ask for the booking ID and phone number."}
    return {"bookings": [booking_card(row) for row in rows]}

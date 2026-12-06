import re

from laptop_agent import texts
from laptop_agent.db import connect
from laptop_agent.tools import booking
from laptop_agent.tools.products import format_uzs, laptop_title

CONFIRMATION_TTL_MINUTES = 15
YES = {
    "yes", "y", "yes please", "confirm", "i confirm", "confirmed", "yes confirm",
    "да", "да подтверждаю", "подтверждаю",
    "ha", "xa", "ha tasdiqlayman", "tasdiqlayman",
}
NO = {
    "no", "n", "no thanks",
    "нет", "нет спасибо", "не надо",
    "yo'q", "yoq", "kerak emas",
}
APOSTROPHES = str.maketrans({"‘": "'", "’": "'", "ʻ": "'", "ʼ": "'", "`": "'"})
CONSENT_NOTE = (
    "System note: the client has just agreed to store personal data. "
    "Continue the booking they asked for: call prepare_booking again with the same details."
)

LATEST_PENDING_ACTION = """
    SELECT *, shown_at < now() - make_interval(mins => %s) AS is_stale
    FROM pending_actions
    WHERE session_id = %s AND status = 'pending'
    ORDER BY id DESC
    LIMIT 1
    FOR UPDATE
"""


def classify_reply(text: str) -> str | None:
    clean = text.lower().translate(APOSTROPHES)
    clean = re.sub(r"[.,!\s]+", " ", clean).strip()
    if clean in YES:
        return "yes"
    if clean in NO:
        return "no"
    return None


def close_action(conn, action: dict, status: str) -> None:
    conn.execute("UPDATE pending_actions SET status = %s WHERE id = %s", (status, action["id"]))


def execute_consent(conn, action: dict, reply: str) -> dict:
    conn.execute(
        "UPDATE sessions SET pd_consent_at = now(), updated_at = now() WHERE session_id = %s",
        (action["session_id"],),
    )
    return {"note": CONSENT_NOTE, "prefix": texts.render("consent_saved", action["language"])}


def execute_create(conn, action: dict, reply: str) -> dict | None:
    conn.execute("SELECT offer_no FROM laptops WHERE offer_no = %s FOR UPDATE", (action["offer_no"],))
    laptop = conn.execute(
        "SELECT price_uzs, available_qty, offer_valid_until FROM laptops_available WHERE offer_no = %s",
        (action["offer_no"],),
    ).fetchone()
    if (
        laptop["price_uzs"] != action["unit_price_uzs"]
        or laptop["available_qty"] < action["quantity"]
        or booking.offer_expired(laptop)
    ):
        return None

    booking_id = booking.new_booking_id()
    created = conn.execute(
        """
        INSERT INTO bookings (
            booking_id, offer_no, quantity, client_name, client_phone, unit_price_uzs, total_uzs,
            status, expires_at, confirmation_message, session_id
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'confirmed', now() + make_interval(hours => %s), %s, %s)
        RETURNING expires_at
        """,
        (
            booking_id, action["offer_no"], action["quantity"], action["client_name"], action["client_phone"],
            action["unit_price_uzs"], action["total_uzs"], booking.HOLD_HOURS, reply, action["session_id"],
        ),
    ).fetchone()
    booking.log_event(conn, booking_id, None, "confirmed", "client", f"client reply: {reply}")
    conn.execute(
        "UPDATE sessions SET client_name = %s, client_phone = %s, updated_at = now() WHERE session_id = %s",
        (action["client_name"], action["client_phone"], action["session_id"]),
    )
    answer = texts.render(
        "booked", action["language"], booking_id=booking_id, expires_at=booking.format_time(created["expires_at"])
    )
    return {"answer": answer}


def execute_change(conn, action: dict, reply: str) -> dict | None:
    current = conn.execute(
        "SELECT *, expires_at > now() AS is_active FROM bookings WHERE booking_id = %s FOR UPDATE",
        (action["booking_id"],),
    ).fetchone()
    if current["status"] != "confirmed" or not current["is_active"]:
        return None

    conn.execute("SELECT offer_no FROM laptops WHERE offer_no = %s FOR UPDATE", (action["offer_no"],))
    laptop = conn.execute(
        "SELECT brand, model, price_uzs, available_qty, offer_valid_until FROM laptops_available WHERE offer_no = %s",
        (action["offer_no"],),
    ).fetchone()
    own_units = current["quantity"] if current["offer_no"] == action["offer_no"] else 0
    if (
        laptop["price_uzs"] != action["unit_price_uzs"]
        or laptop["available_qty"] + own_units < action["quantity"]
        or booking.offer_expired(laptop)
    ):
        return None

    conn.execute(
        "UPDATE bookings SET offer_no = %s, quantity = %s, unit_price_uzs = %s, total_uzs = %s WHERE booking_id = %s",
        (action["offer_no"], action["quantity"], action["unit_price_uzs"], action["total_uzs"], action["booking_id"]),
    )
    note = (
        f"changed {current['offer_no']} x{current['quantity']} -> {action['offer_no']} x{action['quantity']}; "
        f"client reply: {reply}"
    )
    booking.log_event(conn, action["booking_id"], "confirmed", "confirmed", "client", note)
    answer = texts.render(
        "changed",
        action["language"],
        booking_id=action["booking_id"],
        title=laptop_title(laptop["brand"], laptop["model"]),
        offer_no=action["offer_no"],
        quantity=action["quantity"],
        total=format_uzs(action["total_uzs"]),
        expires_at=booking.format_time(current["expires_at"]),
    )
    return {"answer": answer}


def execute_cancel(conn, action: dict, reply: str) -> dict | None:
    current = conn.execute(
        "SELECT status, expires_at > now() AS is_active FROM bookings WHERE booking_id = %s FOR UPDATE",
        (action["booking_id"],),
    ).fetchone()
    if current["status"] != "confirmed" or not current["is_active"]:
        return None

    conn.execute(
        "UPDATE bookings SET status = 'cancelled', cancelled_at = now() WHERE booking_id = %s",
        (action["booking_id"],),
    )
    booking.log_event(conn, action["booking_id"], "confirmed", "cancelled", "client", f"client reply: {reply}")
    return {"answer": texts.render("cancelled", action["language"], booking_id=action["booking_id"])}


EXECUTORS = {
    "consent": execute_consent,
    "create": execute_create,
    "change": execute_change,
    "cancel": execute_cancel,
}


def refresh_summary(session_id: str, action: dict) -> str:
    language = action["language"]
    if action["kind"] == "consent":
        result = booking.prepare_consent(session_id, language)
    elif action["kind"] == "create":
        result = booking.prepare_booking(
            session_id, action["offer_no"], action["quantity"], action["client_name"], action["client_phone"], language
        )
    elif action["kind"] == "change":
        result = booking.prepare_change(
            session_id, action["booking_id"], action["client_phone"], language, action["offer_no"], action["quantity"]
        )
    else:
        result = booking.prepare_cancellation(session_id, action["booking_id"], action["client_phone"], language)

    if "summary" in result:
        return texts.render("refreshed", language) + "\n\n" + result["summary"]
    return texts.render("refresh_failed", language)


def handle_reply(session_id: str, text: str, last_assistant: str) -> dict | None:
    reply = classify_reply(text)
    with connect() as conn:
        action = conn.execute(LATEST_PENDING_ACTION, (CONFIRMATION_TTL_MINUTES, session_id)).fetchone()
        if action is None:
            return None

        shown = action["shown_text"] in last_assistant
        if reply is None:
            # a vague reply: the summary is shown again under the answer, so the next yes still matches it
            return {"pending": action["shown_text"]} if shown and not action["is_stale"] else None

        if not shown:
            # the yes/no answers a later question, not this summary: let the model handle it
            close_action(conn, action, "superseded")
            return None

        if reply == "no":
            close_action(conn, action, "declined")
            key = "consent_declined" if action["kind"] == "consent" else "declined"
            return {"answer": texts.render(key, action["language"])}

        if not action["is_stale"]:
            result = EXECUTORS[action["kind"]](conn, action, text)
            if result is not None:
                close_action(conn, action, "done")
                return result

        close_action(conn, action, "superseded")

    return {"answer": refresh_summary(session_id, action)}

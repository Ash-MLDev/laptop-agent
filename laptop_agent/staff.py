import sys

from laptop_agent.db import connect
from laptop_agent.tools.booking import expire_bookings, log_event

USAGE = "Usage: python -m laptop_agent.staff complete BK-XXXXXX | python -m laptop_agent.staff expire"


def complete_booking(booking_id: str) -> str:
    booking_id = booking_id.strip().upper()
    with connect() as conn:
        booking = conn.execute(
            "SELECT *, expires_at > now() AS is_active FROM bookings WHERE booking_id = %s FOR UPDATE",
            (booking_id,),
        ).fetchone()
        if booking is None:
            return f"{booking_id}: not found"
        if booking["status"] != "confirmed" or not booking["is_active"]:
            return f"{booking_id}: cannot complete, status {booking['status']}, active {booking['is_active']}"

        conn.execute(
            "UPDATE laptops SET stock_qty = stock_qty - %s WHERE offer_no = %s",
            (booking["quantity"], booking["offer_no"]),
        )
        conn.execute(
            "UPDATE bookings SET status = 'completed', completed_at = now() WHERE booking_id = %s",
            (booking_id,),
        )
        log_event(conn, booking_id, "confirmed", "completed", "staff", "paid and collected at the shop")
    return f"{booking_id}: completed"


def main() -> None:
    args = sys.argv[1:]
    if args == ["expire"]:
        print(f"expired: {expire_bookings()}")
    elif len(args) == 2 and args[0] == "complete":
        print(complete_booking(args[1]))
    else:
        print(USAGE)


if __name__ == "__main__":
    main()

from laptop_agent.db import connect

HISTORY_LIMIT = 20


def ensure_session(session_id: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO sessions (session_id) VALUES (%s) ON CONFLICT (session_id) DO NOTHING",
            (session_id,),
        )


def save_message(session_id: str, role: str, content: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO messages (session_id, role, content) VALUES (%s, %s, %s)",
            (session_id, role, content),
        )


def load_history(session_id: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT role, content FROM messages
            WHERE session_id = %s AND role IN ('user', 'assistant')
            ORDER BY id DESC
            LIMIT %s
            """,
            (session_id, HISTORY_LIMIT),
        ).fetchall()
    return list(reversed(rows))

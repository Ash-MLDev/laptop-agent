import logging

from laptop_agent.config import MIGRATIONS_DIR
from laptop_agent.db import connect

log = logging.getLogger(__name__)

def migrate() -> None:
    with connect() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        )
        applied ={row['name'] for row in conn.execute('SELECT name FROM schema_migrations')}
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if path.name in applied:
                continue
            conn.execute(path.read_text(encoding='utf-8'))
            conn.execute('INSERT INTO schema_migrations (name) VALUES (%s)' , (path.name,))
            log.info("applied %s", path.name)

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    migrate()

# CLI: read what the client types, print the agent's answer

import logging
import sys
import uuid

from laptop_agent.agent import run_turn


def main() -> None:
    logging.basicConfig(
        level=logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s"
    )
    session_id = sys.argv[1] if len(sys.argv) > 1 else uuid.uuid4().hex[:12]
    print(f"Session {session_id}. To continue later: python -m laptop_agent.cli {session_id}")
    print("Type 'exit' to quit.\n")

    while True:
        try:
            text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in {"exit", "quit"}:
            break
        if text:
            try:
                answer = run_turn(session_id, text)
            except Exception:
                # run_turn handles model errors itself; this catches a database that is down
                logging.exception("turn failed")
                answer = "Sorry, the service is unavailable right now. Please try again in a minute."
            print(f"\nAgent: {answer}\n")


if __name__ == "__main__":
    main()
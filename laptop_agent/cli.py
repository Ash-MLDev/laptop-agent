# CLI - Talk to the terminal: read what you type, print the answer

import logging # log output lib
import sys # command-line arguments lib
import uuid # random ids lib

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
            print(f"\nAgent: {run_turn(session_id, text)}\n") # main function run_turn is here. Referenced from laptop_agent.agent


if __name__ == "__main__":
    main()
import logging
import re

from pypdf import PdfReader

from laptop_agent.config import DATA_DIR
from laptop_agent.db import connect
from laptop_agent.llm import embed

log = logging.getLogger(__name__)

TERMS_FILE = DATA_DIR / "uzum_trade_agreements.pdf"

# Document names used in citations, same as PDF doc
DOCUMENTS = {
    1: "User Agreement",
    2: "Appendix 1 to the User Agreement (EDBS)",
    3: "Personal Data Processing Policy",
    4: "Privacy Policy",
    5: "Technology Fair promotion rules",
    6: "Installments Are Cheaper promotion rules",
}

CLAUSE_INSERT = """
    INSERT INTO term_clauses (document, clause, text, embedding)
    VALUES (%(document)s, %(clause)s, %(text)s, %(embedding)s::vector)
"""

DOCUMENT_START = re.compile(r"^Document (\d) of 6")
# A clause number: "6." or "6.1" or "6.1.1." etc. Parts have 1-2 digits, so a wrapped tax ID "309376127." is not one.
# The text may start on the next line, and pypdf reads one heading as "9 ." so a space before the dot is allowed.
CLAUSE_START = re.compile(r"^(\d{1,2}(?:\.\d{1,2})+\.?|\d{1,2} ?\.)(?:\s+(.*))?$")


def split_clauses(text: str) -> list[dict]:
    clauses = []
    document = None
    current = None
    for line in text.splitlines():
        line = line.strip()
        document_match = DOCUMENT_START.match(line)
        clause_match = CLAUSE_START.match(line)
        if document_match:
            document = DOCUMENTS[int(document_match.group(1))]
            current = None
        elif clause_match and document:
            current = {
                "document": document,
                "clause": clause_match.group(1).replace(" ", "").rstrip("."),
                "text": clause_match.group(2) or "",
            }
            clauses.append(current)
        elif line and current:
            current["text"] = f"{current['text']} {line}".lstrip()
        # shortcut: text before a document's first numbered clause (its preamble) is skipped, keep it if a question needs it
    return clauses


def read_clauses() -> list[dict]:
    text = "\n".join(page.extract_text() for page in PdfReader(TERMS_FILE).pages)
    return split_clauses(text)


def with_headings(clauses: list[dict]) -> list[str]:
    # "6.6.1" is embedded with the texts of "6" and "6.6" in front: headings carry the topic words a question uses
    texts = {(clause["document"], clause["clause"]): clause["text"] for clause in clauses}
    result = []
    for clause in clauses:
        parts = clause["clause"].split(".")
        parents = [texts.get((clause["document"], ".".join(parts[:i])), "") for i in range(1, len(parts))]
        result.append(" ".join(parents + [clause["text"]]).strip())
    return result


def import_trade_terms() -> None:
    clauses = read_clauses()
    vectors = embed(with_headings(clauses))
    for clause, vector in zip(clauses, vectors, strict=True):
        clause["embedding"] = str(vector)  # "[0.1, -0.2, ...]", the text form pgvector reads

    # Delete and re-insert in one transaction, so a rerun replaces the old clauses
    with connect() as conn, conn.cursor() as cursor:
        cursor.execute("DELETE FROM term_clauses")
        cursor.executemany(CLAUSE_INSERT, clauses)

    log.info("clauses: %d", len(clauses))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    import_trade_terms()

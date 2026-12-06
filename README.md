# Laptop Sales Consultant Agent

A chat agent for a laptop shop in Tashkent. It answers from the warehouse database, the shop's policies and the
trade agreements (RAG). It books, changes and cancels laptop bookings, but only after the client's explicit "yes".
It answers in the client's language: Uzbek, Russian or English.

- `DECISIONS.md`: why things are built this way
- `DEMO.md`: the script for the screen recording, and `demo/demo_log.txt`: a real run of it

## Setup

Needs Python 3.12, Docker and [Ollama](https://ollama.com) (or any OpenAI-compatible endpoint).

```bash
docker compose up -d                       # PostgreSQL 17 + pgvector on port 5433
python -m venv .venv
.venv\Scripts\activate                     # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                     # Linux/macOS: cp .env.example .env
ollama pull gemma4:26b                     # chat model
ollama pull bge-m3                         # embedding model

python -m laptop_agent.ingest.migrate      # applies migrations/*.sql once each
python -m laptop_agent.ingest.warehouse    # Excel -> laptops + policies (cleaned)
python -m laptop_agent.ingest.trade_terms  # PDF -> clauses + embeddings (takes a few minutes)
```

## Run

```bash
python -m laptop_agent.cli                 # new conversation, prints its session id
python -m laptop_agent.cli <session_id>    # continue a conversation after a restart
```

Other commands:

```bash
pytest                                     # 42 tests; 11 of them (pure logic) also run without the database
python -m evals.trade_terms                # retrieval rank of the expected clause, sample questions 13-18 in en/ru/uz
python -m evals.trade_terms --agent        # the same questions through the full agent (about 10 minutes)
python -m laptop_agent.staff complete BK-XXXXXX   # shop staff: client paid and collected, stock goes down
python -m laptop_agent.staff expire               # expire bookings past their hold (also runs on every chat turn)
```

## Configuration (`.env`)

| Variable | Meaning |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST`, `POSTGRES_PORT` | Database connection (also used by `docker-compose.yml`) |
| `LLM_BASE_URL` | OpenAI-compatible endpoint, default Ollama `http://localhost:11434/v1` |
| `LLM_API_KEY` | Key for that endpoint (Ollama ignores it) |
| `LLM_MODEL` | Chat model, default `gemma4:26b` |
| `EMBED_MODEL` | Embedding model, default `bge-m3` (1024 dimensions, fixed in `migrations/004_trade_terms.sql`) |

## Architecture

```mermaid
flowchart TD
    C[Client in CLI] --> T[agent.run_turn]
    T --> H{confirmation.handle_reply<br/>is this a clear yes/no<br/>to the summary just shown?}
    H -- yes / no --> X[code executes or declines<br/>in one transaction, no LLM]
    H -- anything else --> L[LLM with 11 tools]
    L --> P[product tools] --> V[(laptops_available view)]
    L --> B[prepare_* booking tools] --> PA[(pending_actions)]
    L --> R[search_trade_terms] --> TC[(term_clauses, pgvector)]
    L --> G[get_policies] --> PO[(policies)]
    L --> F{fact and citation check<br/>against this turn's tool results}
    F -- passes --> A[answer]
    F -- fails once --> L
    F -- fails twice --> FB[safe fallback answer]
    X --> BK[(bookings + booking_events)]
```

One turn, in `laptop_agent/agent.py`:

1. Save the client's message and expire old bookings.
2. If the message is a clear yes or no and the latest assistant message was a pending summary, code handles it
   (`confirmation.py`). The LLM is not asked. "Yes" re-checks price, stock and the 15-minute limit, then writes the
   booking and its log event in one transaction.
3. Otherwise the LLM gets the system prompt, the last 20 messages and the tools, and loops for up to 6 steps.
4. A `prepare_*` tool returns a summary. It is shown to the client word for word, and the turn ends.
5. Before an answer is shown, code checks that every offer number, UZS price and clause citation in it came from a
   tool result of this turn. If not, the answer goes back to the LLM once, then is replaced by a safe answer.

### Code map

| Path | Job |
|---|---|
| `laptop_agent/cli.py` | Terminal chat loop |
| `laptop_agent/agent.py` | System prompt, tool list, agent loop, fact and citation checks |
| `laptop_agent/confirmation.py` | Yes/no classification and executing confirmed actions (create, change, cancel, consent) |
| `laptop_agent/tools/products.py` | Search, recommend, details, compare, alternatives, policies |
| `laptop_agent/tools/booking.py` | Validation and summaries for booking, change and cancellation; booking lookup; expiry |
| `laptop_agent/tools/terms.py` | Vector search over the trade-agreement clauses |
| `laptop_agent/texts.py` | Fixed client texts (summaries, confirmations) in en/ru/uz |
| `laptop_agent/conversation.py` | Sessions and message history in PostgreSQL |
| `laptop_agent/staff.py` | Staff commands: complete a booking, expire bookings |
| `laptop_agent/ingest/` | Migrations runner, Excel import with cleaning, PDF parsing and embedding |
| `migrations/` | Schema: laptops, policies, sessions, messages, bookings, booking_events, pending_actions, term_clauses |
| `tests/` | Booking, confirmation, concurrency, RAG checks |
| `evals/` | Live eval of the trade-terms questions and results of three runs |

## Tools the LLM can call

| Tool | What it does |
|---|---|
| `search_laptops` | Filters by price, RAM, storage, screen, brand and free text (full-text search over model, CPU, GPU and the seller's description). Only shows units really available. |
| `recommend_laptops` | Best options within a budget: in stock, known brand and CPU, most expensive (most capable) first. |
| `get_laptop` | All details of one offer, including available stock and data warnings. If out of stock, adds the closest alternatives. |
| `compare_laptops` | `get_laptop` for 2-3 offers side by side. |
| `get_policies` | The 10 shop rules from the `Shop_Policies` sheet (hours, hold period, limits, payment, discounts...). |
| `prepare_booking` | Validates offer, quantity (1-3), full name and phone (+998XXXXXXXXX), stock and offer date. Asks for personal data consent first if missing. Stores a pending summary. **Writes no booking.** |
| `prepare_change` | Same checks for a new laptop or quantity in an existing booking; shows old and new side by side. **Writes nothing.** |
| `prepare_cancellation` | Finds the booking by ID + phone and shows what will be cancelled. **Writes nothing.** |
| `my_bookings` | Bookings made in this conversation, with current status. |
| `get_booking` | One booking by booking ID + phone. |
| `search_trade_terms` | Embeds the question (the LLM's Russian rewrite and the client's own words) and returns the closest clauses with document name and clause number. |

The LLM has no tool that writes a booking. Only `confirmation.py` writes bookings, and only after the client's yes.

## Chosen LLM and why

- **Chat: `gemma4:26b`** (Google Gemma 4, 26B parameters, open weights), served locally by Ollama.
  It is open-weight and well under the 200B limit. It supports tool calling through the OpenAI-compatible API,
  writes Russian and Uzbek well enough for this task, and runs on a single machine.
  It runs at `temperature 0`, so answers stay close to the tool results.
- **Embeddings: `bge-m3`** (open weights, 1024 dimensions). It is multilingual, so an Uzbek or English question
  finds Russian clauses without translation. In the eval, the expected clause ranked 1st for 14 of 15 questions and
  3rd for the last one (`evals/results/`).
- Both are set in `.env` (`LLM_BASE_URL`, `LLM_MODEL`, `EMBED_MODEL`), so any other OpenAI-compatible endpoint works.

## Known limitations

- **Speed:** a local 26B model takes about 25-50 seconds per answer on this laptop.
- **Fact check scope:** code checks offer numbers, UZS prices and clause numbers. It does not check specs written
  as text (CPU, RAM). For those, the prompt and the tool results are the only guard.
- **Citation check is per clause, not per sentence:** an answer with a valid citation could still contain an
  uncited sentence. Retrieval quality and the prompt make this rare, but code does not rule it out.
- **Strict refusal after a terms search:** if the LLM searched the trade terms and its answer cites no clause, the
  client gets "the terms do not answer this". That also happens to a clarifying question asked after a search.
- **Strict confirmation words:** only short clear replies count ("yes", "да", "ha", "confirm"...). "Yes, book it"
  is not accepted; the agent asks again and shows the summary again. This is on purpose: a false yes is a critical failure, a second question
  is not.
- **Restart:** a client continues by starting the CLI with the same session id. With a new session, they give the
  booking ID and phone.
- **Personal data in the chat log:** consent controls when the name and phone are stored in the client and booking
  records. The raw chat log (`messages`) keeps every message, including one that already contains the phone.
- **Re-import resets stock:** running the warehouse import again overwrites `stock_qty` with the Excel value,
  which undoes completed sales.
- **Expired offers:** offers past `offer_valid_until` can be found by search but cannot be booked.
- **One user at a time:** the CLI is a single process. Booking stays safe with many processes (row locks), but
  there is no connection pool and no web API.
- **Tests use the dev database:** they create rows with offer `SO999000001` and sessions starting with `test-`,
  and delete them afterwards.

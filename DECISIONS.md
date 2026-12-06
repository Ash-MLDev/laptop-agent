# Decisions

## Schema

The database is the last line of defence, so the important rules are constraints, not only code. `laptops` keeps
the Excel columns, plus three things. `ram_is_min`, `storage_is_min` and `screen_is_min` record values the seller
gave only as a minimum. `data_flags` holds data-quality warnings. `search_text` is a generated full-text column over
model, CPU, GPU and description. `bookings` has CHECK constraints: quantity 1-3 (rule P04), phone `^\+998[0-9]{9}$`,
`total_uzs = unit_price_uzs * quantity`, and status in `confirmed/cancelled/expired/completed`. A bug in Python
therefore cannot store a malformed booking. Available stock is not stored. It is the view `laptops_available`:
`stock_qty` minus confirmed bookings whose `expires_at` is still in the future. Nothing has to be kept in sync, and
a hold stops counting the second it ends, even before the expiry job flips its status. `booking_events` logs every
status change with time and actor (`client`, `system`, `staff`). `pending_actions` stores each summary the client
was shown: its exact text, the offer, quantity, unit price and total, and the time. That row is what a "yes" can
confirm. `sessions` and `messages` hold the conversation, so it survives a restart. Migrations are plain SQL files
that `ingest/migrate.py` applies once each, in name order.

## Data cleaning

No row is dropped: all 511 offers are imported (439 in stock). A doubtful value is either hidden or flagged, never
silently "fixed". `min 16` becomes `16` with `ram_is_min = true`, and the client sees "from 16 GB". RAM outside
4-64 GB (7 rows) and storage outside 64-8192 GB (6 rows) are impossible for a laptop. They become NULL with a flag,
so they never match a filter, and the client is told to check the description. Warranty over 60 months (19 rows,
probably days typed as months) and delivery over 60 days (7 rows) are kept but flagged, and the warning is shown to
the client. A premium model (ROG, MacBook Pro, Legion...) priced under 5 million UZS (1 row) gets
`price_suspicious`. It is hidden from search and cannot be booked, because selling at a typo price is worse than
not selling. Brand `Other` is replaced by a brand found in the model name (5 rows, flag `brand_inferred`); Cyrillic
look-alike letters are mapped first. OS names are normalised ("Windows 11 Pro", "No OS"...). Empty strings become
NULL and are shown as "not stated", never guessed. When a structured column is empty (162 rows have no CPU), the
seller's description is still used. It is in the full-text index, so `search_laptops(text=...)` finds it, and
`get_laptop` returns its first 500 characters. Not handled: one offer with `stock_qty = 100` looks unrealistic but
is not flagged; the 3-unit booking limit keeps it harmless.

## Stock never goes negative

When the client says yes, `confirmation.execute_create` locks the laptop row (`SELECT ... FOR UPDATE`). Then, in
the same transaction, it reads available stock from the view again and inserts the booking only if enough is left.
A second client confirming the last unit at the same moment waits on the lock. When it gets the lock, Postgres
(READ COMMITTED) takes a fresh snapshot for its next statement, so it sees the first booking and is refused.
`execute_change` locks the booking and then the new laptop row the same way. Completing a sale lowers `stock_qty`,
and `CHECK (stock_qty >= 0)` stops it going below zero. `test_stock_never_goes_negative_with_parallel_yes` fires
5 simultaneous yeses at 1 unit and expects exactly 1 booking.

## Chunking and retrieval

The PDF has 41 pages and 6 documents. Each document starts with a "Document N of 6" line, which sets the citation
name ("User Agreement", "Privacy Policy"...). One chunk is one numbered clause, so every chunk carries its own
citation. A line that starts with a clause number (`6.`, `6.5`, `6.5.1.`) starts a new chunk, and the following
lines are appended to it. Number parts are limited to 1-2 digits, so a wrapped tax ID like `309376127.` does not
start a clause. A space before the dot is allowed because pypdf reads one heading as `9 .`. The result is 318
clauses. For the embedding only, a clause is prefixed with its parent headings (`6` and `6.6` in front of
`6.6.1`), because headings carry the topic words a question uses. The stored and quoted text is the clause alone.
Embeddings come from `bge-m3`, which is multilingual, so Uzbek and English questions match Russian clauses. Search
is exact cosine distance (`<=>`) over all rows, without an ANN index; with 318 rows that is fast and never misses.
Each search embeds two texts: the LLM's Russian rewrite of the question and the client's own words. It takes the
top 5 for each and merges them. Two texts are used because the rewrite sometimes dropped the point of the question.
On the sample questions in three languages, the expected clause ranks 1st in 14 of 15 cases and 3rd in the last
(`evals/results/`).

## How the agent picks a tool

The LLM picks, through native function calling. Each of the 11 tools has a description that says when to use it,
and the system prompt gives routing rules. Product facts come from product tools, shop rules from `get_policies`
(the Excel sheet), and trade terms from `search_trade_terms` (the PDF). A pickup-point question, which could be
either, calls both. The client never picks a mode. Code takes the decision away from the LLM in three places.
First, a clear yes/no to the summary just shown never reaches the LLM. Second, the session id is injected by code,
so the LLM cannot read or change another conversation's bookings. Third, the client's raw message is added to
every terms search. Code also names the language of each message for the LLM: Cyrillic is Russian (or Uzbek with
ў, қ, ғ, ҳ), Latin with oʻ/gʻ or "q" next to a vowel is Uzbek, and anything else with three or more words is
English. A short reply such as a name and phone gets no note, so the conversation's language is kept. Without this,
the model sometimes kept answering in the language of earlier messages. The loop stops after 6 steps. A failing tool returns an error object the LLM can react to, and
a model timeout or database error during the turn gives the client a short apology instead of a crash.

## How the client's confirmation is enforced

The LLM has no tool that writes a booking. `prepare_booking`, `prepare_change` and `prepare_cancellation` validate
every field. They render the summary from a fixed template (`texts.py`), store it in `pending_actions`, and return
it. The agent shows that text word for word and ends the turn, so the LLM cannot change what the client sees. On
the next message, `confirmation.handle_reply` runs before the LLM. It accepts only a short clear reply from a fixed
list ("yes", "ha", "да", "confirm"...); "maybe" or "sounds good, but..." is not a yes. That reply goes to the LLM, and code then appends the same
summary under its answer, so the next yes still answers the exact summary on screen. It takes the latest pending
action of this session. That action counts only if its exact text is in the latest assistant message: a "yes" to
some later question cannot confirm an old summary. A summary older than 15 minutes is not executed. Inside the
transaction, price, available stock and offer date are checked again. If anything changed, the old yes no longer
counts: the action is closed and a fresh summary is shown. Only then is the booking written, with
`confirmation_message` set to the client's reply as proof and a `booking_events` row with actor `client`. The
"Booked, ID BK-..." message is rendered by code after the insert, so the agent cannot announce a booking that is
not stored. A "no" marks the action `declined`. A new summary supersedes any older pending one. Personal data
follows the same path: without a consent timestamp in `sessions`, `prepare_booking` first shows the P10 consent
text as its own pending action. Cancelling and changing need the booking ID and the phone number that made the
booking.

## How hallucination is prevented

Three layers. The **prompt** says to answer trade-terms questions only from returned clauses and to cite each as
"(Document, clause N)". **Retrieval** gives the LLM the right clauses to quote. The **code checks** in
`agent.py` run on every answer before the client sees it, and they are the layer that enforces the rule:
(1) every cited clause number (in English, Russian "пункт 6.6.1" or Uzbek "6.6.1-band" form, including lists like
"6.6.3, 6.6.4") must be a document and clause pair that `search_trade_terms` returned in this turn; (2) if the
terms were searched and the answer cites nothing, it is not shown: the client gets a fixed "the terms do not answer
this" in three languages; (3) every offer number and every UZS price must appear exactly in this turn's tool
results. "5 000 000" does not pass on "15 000 000". A failed check sends the answer back to the LLM once with the
reason. If it fails again, a safe fixed answer replaces it. Tool results from earlier turns are not in the history
the LLM sees, so it cannot reuse an old price. The trap question about the tax ID is covered twice. The prompt says
Uzum's company details are not our shop's. And an uncited answer that repeats the tax ID from the PDF is refused by
code (`test_terms_answer_without_citation_is_refused`). The limit, stated in the README: the check works per
citation, not per sentence. An answer with one valid citation could still carry an uncited sentence.

## LLM and runtime

`gemma4:26b` through Ollama's OpenAI-compatible API, at temperature 0. It is open-weight, far under the 200B limit,
supports tool calling, handles Russian and Uzbek, and runs locally, so no client data leaves the machine. Endpoint,
model and embedding model come from `.env`, and the code uses only the standard `chat.completions` and `embeddings`
calls, so switching to Qwen, Llama or Mistral on vLLM or another server changes no code. The CLI is the interface
because the task is about the agent, not a UI. Every piece of state (sessions, messages, pending summaries,
bookings) is in PostgreSQL. Restarting with the same session id continues the conversation, including a pending
summary.

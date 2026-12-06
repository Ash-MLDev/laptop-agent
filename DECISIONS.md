# Decisions

## Schema

I put the important rules into the database itself, so a bug in Python can't store a broken booking. `bookings` has
CHECK constraints for quantity (1-3, rule P04), the phone format, `total = unit price * quantity` and the four
allowed statuses. Available stock isn't stored anywhere. It's the view `laptops_available`: `stock_qty` minus
confirmed bookings that haven't expired yet. That means there is no counter to keep in sync, and a hold stops counting
the moment it ends. Every status change goes to `booking_events` with time and actor. `pending_actions` keeps each
summary the client was shown (text, laptop, quantity, price, time), and only such a row can be confirmed.
`sessions` and `messages` hold the conversation, so it survives a restart.

## Data cleaning

All 511 offers are imported. I didn't drop rows, but I also didn't "fix" values I couldn't trust. `min 16` is stored
as 16 with an `is_min` flag and shown as "from 16 GB". RAM and storage values that are impossible for a laptop
(13 rows) become NULL with a flag, so they never match a filter. A warranty over 60 months (19 rows, most likely
days) and delivery over 60 days (7 rows) are kept but flagged, and the client sees the warning. One premium model
priced under 5 million UZS is hidden and can't be booked, since selling at a typo price is worse than not selling.
Brand "Other" is replaced when the brand is in the model name (5 rows). Empty specs are shown as "not stated". When a
column is empty, the seller's description is still searchable through the full-text index. One offer with 100 units
looks odd, but I left it, because the 3-unit limit makes it harmless.

## Stock never goes negative

When the client says yes, the code locks the laptop row (`SELECT ... FOR UPDATE`), reads available stock again and
inserts the booking in the same transaction. If two clients confirm the last unit at once, the second one waits for
the lock, then sees the first booking and is refused. A test fires 5 parallel yeses at 1 unit and checks that
exactly one booking is created. Completing a sale lowers `stock_qty`, and `CHECK (stock_qty >= 0)` is the last guard.

## Chunking and retrieval

Every answer has to cite a clause, so I made one chunk per numbered clause instead of fixed-size chunks. The parser
reads "Document N of 6" to know the document name, and starts a new chunk on each line that begins with a clause
number like `6.5.1.`. That gives 318 clauses. For the embedding, I put the parent headings in front of a clause,
because the headings contain the words people actually ask with. The quoted text stays the clause alone. I use
`bge-m3` because it is multilingual: Uzbek and English questions find Russian clauses. Search is exact cosine
distance over all rows, which is fast enough for 318 rows. Each search uses the LLM's Russian rewrite and the client's
own words, because the rewrite sometimes lost the point of the question. In the eval, the right clause came first in
14 of 15 questions and third in the last one.

## How the agent picks a tool

The LLM chooses tools through function calling, guided by the tool descriptions and routing rules in the system
prompt: products from the database, shop rules from `get_policies`, trade terms from `search_trade_terms`. I took a
few decisions away from the model. A clear yes or no to a summary never reaches it. The session id is added by code,
so the model can't touch another conversation's bookings. Code also tells the model which language the current
message is in, because it sometimes kept answering in the language of earlier messages. The loop stops after 6
steps, and errors end in a short apology instead of a crash.

## How the client's confirmation is enforced

The LLM has no tool that writes a booking. The `prepare_*` tools check the input, build the summary from a fixed
template, store it as pending and show it word for word, so the model can't change what the client sees. In one demo run the model wrote its own copy of a summary instead
of calling the tool, so now any answer that looks like a summary but didn't come from a tool is never shown. On the next
message, code checks the reply before the LLM sees it. Only a short clear yes counts ("yes", "ha", "да", "confirm"),
and only if that exact summary was the agent's last message and is less than 15 minutes old. Price and stock are
checked again inside the transaction. If they changed, the client gets a new summary instead of a booking. The
client's reply is saved as proof, and the "Booked" message is created by code after the insert. A vague answer like
"maybe" goes to the LLM, and code repeats the summary under its reply, so the next yes still matches. Consent for
personal data (rule P10) works the same way, and cancelling or changing needs the booking ID and phone.

## How hallucination is prevented

The prompt asks the model to answer trade-terms questions only from the retrieved clauses, with citations. I don't
rely on that alone. Before an answer is shown, code checks that every clause it cites was actually returned by the
search in this turn, and that every offer number and UZS price appears in this turn's tool results. If the terms were
searched and the answer cites nothing, the client gets a fixed "the terms don't cover this". A failed check sends
the answer back to the model once, and after a second failure a safe fixed answer is shown. The tax-ID trap is
covered by the prompt (Uzum's details aren't ours) and by a test for the uncited answer. The limit is that the check
works per citation, not per sentence, which I note in the README.

## LLM and runtime

I use `gemma4:26b` through Ollama at temperature 0. It is open-weight and well under 200B parameters, supports tool
calling, writes Russian and Uzbek well enough, and runs on my laptop, so no client data leaves the machine. The model
and endpoint are set in `.env`, and the code only uses the standard OpenAI-compatible calls, so another model server
works without code changes. A CLI is enough for this task. All state is in PostgreSQL, so the conversation continues
after a restart with the same session id.

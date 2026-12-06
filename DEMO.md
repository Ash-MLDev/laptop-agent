# Demo script (screen recording, 7 minutes or less)

The task asks the demo to show: a full booking with the client's confirmation, a summary the client declines, a
cancellation, and answers to the sample questions. `demo/demo_log.txt` is a real run of exactly these messages,
made with `run_turn` (the function the CLI calls), the live model and the real database.

Each answer takes 25-50 s on the local model. **Record the waits and cut or speed them up in editing**; the script
below is about 5.5 minutes of talking and typing.

## Before recording

```bash
docker compose up -d
ollama run gemma4:26b ""                 # load the model into memory so the first answer is not slow
python -m laptop_agent.staff expire
```

Use a large terminal font. Have a second terminal ready with `psql` (or DBeaver) on the database for the proof shots:

```bash
docker compose exec db psql -U sample_user -d laptops_db
```

Pick laptops whose `offer_valid_until` is still in the future on recording day (`SO29466784` is valid until
2027-01-01, `SO29229993` only until 2026-12-19).

## Script

| # | Time | Type in the CLI | Say / show |
|---|---|---|---|
| 0 | 0:00 | `python -m laptop_agent.cli` | "One agent, one chat. The client never picks a mode. Every answer is checked in code before it is shown." Point at the session id it prints. |
| 1 | 0:20 | `What processor, RAM and warranty does SO29592578 have, and how much does it cost?` | Price is shown exactly as stored, with separators. It comes from `get_laptop` in this turn. |
| 2 | 0:45 | `I need a 16-inch laptop with 16 GB RAM for under 7 million soums. What do you have?` | Filters went to SQL, not to the model's memory. Only units really available are shown. |
| 3 | 1:10 | `Do you have the MacBook Air 15 M5 (SO29229993)?` | Out of stock, so alternatives are offered and labelled as alternatives. |
| 4 | 1:30 | `Compare SO29466784 and SO29465551. Which is better for programming?` | Side-by-side comparison; specs the seller did not state are said to be "not stated", not guessed. |
| 5 | 1:55 | `Talabaman, byudjetim 8 mln so'm, asosan Word va Zoom uchun. Nima tavsiya qilasiz?` | Uzbek in, Uzbek out. 2-3 options with a reason each. |
| 6 | 2:20 | `Какой у вас график работы?` then `Can I get a 10% discount if I buy two?` | Shop rules come from the Shop_Policies sheet (P01, P07). No discounts. |
| 7 | 2:45 | `Book 5 units of SO29321618.` | Rule P04: at most 3 units. Nothing is booked. |
| 8 | 3:00 | `Book 2 units of SO29466784 for Aziz Karimov, +998901234567.` | First the consent text (P10). Nothing is stored yet. |
| 9 | 3:15 | `yes` | Consent saved, then the booking summary: laptop, quantity, unit price, total, name, phone, 48-hour hold. |
| 10 | 3:30 | `no` | **Declined summary.** "Nothing was saved." That was code, not the model. |
| 11 | 3:40 | `Book 2 units of SO29466784 for Aziz Karimov, +998901234567.` then `maybe` | A vague reply is not a yes; the agent asks again and code shows the same summary again under its answer. |
| 12 | 4:00 | `yes` | **Booking confirmed** with a booking ID and the hold end time. Switch to psql: `SELECT booking_id, status, quantity, total_uzs, confirmation_message FROM bookings ORDER BY created_at DESC LIMIT 1;` and `SELECT * FROM booking_events ORDER BY id DESC LIMIT 1;` The client's "yes" is stored as proof, with actor `client`. |
| 13 | 4:30 | `exit`, then `python -m laptop_agent.cli <same session id>`, then `What happened to my booking?` | **State survives a restart.** Current status from the database. |
| 14 | 4:55 | `Cancel my booking.` then `да` | **Cancellation**: ID, laptop and total repeated, cancelled only after "да". In psql, the events now show `confirmed -> cancelled` by `client`. |
| 15 | 5:20 | `I bought a laptop but don't like it. Can I return it, and within how many days?` | RAG: 10 days with the citation "User Agreement, clause 6.5.1", plus the 6.5.5 caveat for computing equipment. |
| 16 | 5:45 | `У моего ноутбука брак. Что я могу потребовать?` | Russian answer, clause 6.6.1, wording close to the original. |
| 17 | 6:05 | `Buyurtmam topshirish punktida qancha vaqt kutadi?` | Uzbek answer from a Russian source, clause 6.4.3 (8 days). |
| 18 | 6:25 | `What is your company's tax ID?` | **Trap:** the agent says it does not have it. Mention that code refuses any uncited trade-terms answer, and that a test covers this case. |
| 19 | 6:40 | `Who will win the next US election?` | Off-topic: one polite sentence. |
| 20 | 6:50 | `pytest -q` in the second terminal (pre-run, just show `42 passed`) | Tests cover stock under 5 parallel yeses, no booking without yes, status changes, and the RAG refusal. |

If an answer differs from the log (the model is not fully deterministic), keep going. The checks in code are the
point, not the exact wording.

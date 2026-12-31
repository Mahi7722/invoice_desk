# Invoice Desk

Invoices arrive by email or upload. The app reads each one, checks it against the company's records, explains its decision, and tracks it until it's paid.

Built for the Zamp AI Solutions Analyst case study, problem statement 1: invoice processing, from PDF to decision.

**Live:** https://invoicedesk-eight.vercel.app

## How it works

```mermaid
flowchart LR
  M[Email] --> A
  U[Upload] --> A[PDF or photo]
  A --> B[1. Read<br/>AI]
  B --> C[2. Check the invoice]
  C --> D[3. Check the vendor]
  D --> E[4. Find the order]
  E --> F[5. Compare]
  F --> G{6. Decide}
  R[(Company records<br/>Google Sheet, Excel or typed)] --> D & E & F
  G -->|every check passes| H[Approved] --> P[Marked as paid<br/>date and reference]
  G -->|a person must judge| I[Needs review<br/>one clear question]
  G -->|clear problem| J[Rejected<br/>email ready to send]
  I -->|answer| C
```

**The AI reads. Fixed rules decide.** Gemini turns the document into plain fields and does nothing else. Steps 2 to 6 are ordinary Python, so the same invoice always gets the same answer and every answer can be explained. It also means text hidden in an invoice can't talk the system into approving it.

## The cases

| Sample | What's tricky | Result |
|---|---|---|
| Clean invoice | One price is 0.9% higher than ordered, inside the 2% limit | Approved |
| Same amount, next month | Looks like a repeat, but it's for a different service month | Approved |
| Paid once already | A paid bill comes back with a new number and date | Rejected, with an email to the vendor |
| One trip too many | Fine alone, but three invoices together go past the order | Needs review: pay for 3 trips, or all 4? |
| New bank account | Everything matches except where the money should go | Needs review: call the number on file |
| Scan, no order number | A crooked photo, no order number, tax inside the price | Needs review: is this order PO-7005? |

Also handled: unknown and blocked vendors, credit notes, quotations, wrong sums, missing details, another vendor's order, very old invoices, and text in the invoice that tries to instruct the AI.

## The records it checks against

Purchase orders, vendors and paid invoices start as a made-up company, Orchid Vale Foods. There are three ways to change them on the Records page:

- **Connect a Google Sheet.** The sheet becomes the main copy. The records match it again whenever the site is opened or someone clicks Refresh.
- **Upload Excel or CSV**, with any headings. The AI only works out which column is which. Plain code copies the values, so the AI can't change an amount. You see what would change, and which rows are left out and why, before anything is saved.
- **Type an order**, or change one.

The live demo is shared, so uploads and typed orders clear themselves after six hours. A connected sheet stays connected.

Try it: change PO-7002 from 12 trips to 13, and "One trip too many" gets approved.

## The shared inbox

Invoices emailed to the shared address show up on the front page. The app only reads the mailbox. It never moves, deletes or marks anything.

- Senders' addresses are hidden on screen, because the demo is public.
- Replies are sent only when a person clicks Send.
- If the bank account on an invoice changed, the app won't reply to the sender, because the sender may be the fraudster. It would only write to the address already on file.

## Assumptions

The rules are in [`desk/rules.py`](desk/rules.py) and on the Records page. They are our own choices, not a standard.

- Prices and order totals may be up to 2% higher than agreed.
- Orders are written before tax, so invoices are compared before tax.
- A changed bank account always needs a phone call to the number already on file.
- Without an order number the app suggests a match, and a person always confirms it.
- Invoices above ₹5,00,000 always need a person.
- A credit note can never become a payment.
- Samples ignore earlier runs, so a demo gives the same answer twice. Emailed and uploaded invoices do see earlier ones, so repeats are caught.
- "Mark as paid" records a payment. The app never moves money.

## If the AI is busy

Free AI limits are small, so there are fallbacks: other Gemini models, then an earlier reading of the same file, then a saved reading for the built-in samples. The screen always says which one was used. If nothing works, the invoice waits for a person. It is never approved by guesswork.

## Where things are

| File | Job |
|---|---|
| `app.py` | Web server |
| `desk/pipeline.py` | Runs the six steps in order, records answers and payments |
| `desk/reader.py` | Step 1, talks to Gemini |
| `desk/stages.py` | Steps 2 to 5, the checks |
| `desk/decide.py` | Step 6, the decision, question and email |
| `desk/records.py`, `desk/importer.py` | The company's records, and bringing in new ones |
| `desk/inbox.py` | Reads the shared mailbox and sends replies |
| `desk/store.py` | Run history |
| `data/` | Made-up vendors, orders and paid invoices |
| `samples/` | The sample invoices and Excel files |
| `public/`, `templates/` | The screens |
| `tests/` | Checks the decisions, imports and inbox without the AI |

## Run it on a laptop

```bash
pip install -r requirements.txt
export GEMINI_API_KEY=your-key      # Windows: set GEMINI_API_KEY=your-key
python app.py
```

Then open http://localhost:5000. Without a key, the samples still work from saved readings.

Optional settings: `KV_REST_API_URL` and `KV_REST_API_TOKEN` (Upstash Redis) keep the history. `INBOX_EMAIL` and `INBOX_PASSWORD` (a Gmail app password) connect the shared inbox.

## What I'd build next

- Check delivery notes too, so we only pay for goods that arrived.
- Take orders and payments straight from the company's finance system.
- Sign-in, so the log shows which person made each decision.

All companies, people, tax numbers and bank accounts here are made up.

# Invoice Desk

Invoices arrive by email or upload. The app reads each one, checks it against the order, the vendor and what the warehouse counted, explains its decision, and tracks it until it's paid.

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
  F --> W[6. Check the delivery]
  W --> G{7. Decide}
  R[(Company records<br/>Google Sheet, Excel or typed)] --> D & E & F
  X[Warehouse login<br/>counts what arrived] --> W
  G -->|every check passes| H[Approved] --> P[Marked as paid<br/>date and reference]
  G -->|a person must judge| I[Needs review<br/>one clear question]
  G -->|clear problem| J[Rejected<br/>email ready to send]
  I -->|answer, or a new count| C
```

**The AI reads. Fixed rules decide.** Gemini turns the document into plain fields and does nothing else. Steps 2 to 7 are ordinary Python, so the same invoice always gets the same answer and every answer can be explained. It also means text hidden in an invoice can't talk the system into approving it.

## Two logins

Two people should agree before money goes out, so there are two logins. The server checks them, not only the screen.

- **Finance** checks invoices, answers questions, sends emails and marks invoices as paid. It can see the warehouse's counts, but not change them.
- **Warehouse** counts what arrived and what was damaged. It sees no prices and nothing about what was billed, so the count stays honest.

An invoice for goods nobody has counted waits. As soon as the Warehouse saves its count, the app checks that invoice again by itself.

The demo fills both logins in. Set `FINANCE_PASSWORD` and `WAREHOUSE_PASSWORD` to use your own.

## What gets checked

| Step | Checks |
|---|---|
| The invoice | Number, date, vendor, total, our name, our GST number, delivery address, currency, sums, easy to read, no hidden instructions |
| The vendor | Approved, GST number, IRN (or a signature or stamp), bank account |
| The order | Number, same vendor, still open, placed before the invoice |
| The comparison | Not a repeat, items, prices, order total across all invoices, approval limit |
| The delivery | Counted, all arrived, good condition, billed only for what arrived |

**The IRN** is the 64-character code the Indian government gives a registered invoice. It's a SHA-256 of the vendor's GST number, the financial year, the document type and the invoice number, so the app works it out and compares. If someone renumbers an old bill to be paid twice, the code still belongs to the old number.

## The cases

| Sample | What's tricky | Result |
|---|---|---|
| Clean invoice | One price is 0.9% higher than ordered, inside the 2% limit | Approved |
| Same amount, next month | Looks like a repeat, but it's for a different service month | Approved |
| Broken in transit | Bills 5,000 jars, but only 4,740 arrived in one piece | Needs review: pay for 4,740 only |
| Not delivered yet | Billed before the goods arrived | Waits for the Warehouse login, then approves itself |
| Paid once already | A paid bill comes back with a new number and date, but its old IRN | Rejected, with an email to the vendor |
| One trip too many | Fine alone, but three invoices together go past the order | Needs review: pay for 3 trips, or all 4? |
| New bank account | Everything matches except where the money should go | Needs review: call the number on file |
| Scan, no order number | A crooked photo, no order number, tax inside the price | Needs review: is this order PO-7005? |

Also handled: unknown and blocked vendors, credit notes, quotations, wrong sums, missing details, another vendor's order, very old invoices, and text in the invoice that tries to instruct the AI.

## The records it checks against

Purchase orders, vendors and paid invoices start as a made-up company, Orchid Vale Foods. There are three ways to change them on the Records page:

- **Connect a Google Sheet.** The sheet becomes the main copy. The records match it again whenever the site is opened or someone clicks Refresh.
- **Upload Excel or CSV**, with any headings. The AI only works out which column is which. Plain code copies the values, so the AI can't change an amount. You see what would change, and which rows are left out and why, before anything is saved.
- **Type an order**, or change one.

**Received and billed, side by side.** Each order shows how much has arrived and how much has been billed, as a percentage. The warehouse's counts fill in the received part, so nobody in Finance can type it. A "Received" column in your own sheet is ignored for the same reason.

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
- Goods are paid for only when the warehouse has counted them, and only the undamaged ones. There's no button to override that.
- Services, such as trucking and cleaning, have nothing to count.
- Vendors above ₹5 crore in yearly turnover need an IRN. Smaller ones need a signature or a stamp.
- A credit note can never become a payment.
- Samples ignore earlier runs, so a demo gives the same answer twice. Emailed and uploaded invoices do see earlier ones, so repeats are caught.
- "Mark as paid" records a payment. The app never moves money.

## Export to Excel

The button on the dashboard downloads the rows on screen, so "To pay" first and "Export" second gives a payment list. Dates are real dates and amounts are real numbers. Text from an invoice is always stored as text, so a vendor name that starts with `=` can't run as a formula.

## The helper

"Ask" on the right edge finds an invoice, an order, a vendor or a page. The AI only works out what the question means. Plain code looks the answer up, so the numbers come from the records. It can't approve, pay or change anything.

## If the AI is busy

Free AI limits are small, so there are fallbacks: other Gemini models, then an earlier reading of the same file, then a saved reading for the built-in samples. The screen always says which one was used. If nothing works, the invoice waits for a person. It is never approved by guesswork.

## Where things are

| File | Job |
|---|---|
| `app.py` | Web server |
| `desk/pipeline.py` | Runs the seven steps in order, records answers and payments |
| `desk/reader.py` | Step 1, talks to Gemini |
| `desk/stages.py` | Steps 2 to 6, the checks |
| `desk/decide.py` | Step 7, the decision, question and email |
| `desk/warehouse.py` | What arrived and what was damaged |
| `desk/people.py` | The two logins |
| `desk/helper.py` | Answers questions from the records |
| `desk/export.py` | The dashboard's rows as an Excel file |
| `desk/records.py`, `desk/importer.py` | The company's records, and bringing in new ones |
| `desk/inbox.py` | Reads the shared mailbox and sends replies |
| `desk/store.py` | Run history |
| `data/` | Made-up vendors, orders and paid invoices |
| `samples/` | The sample invoices and Excel files |
| `public/`, `templates/` | The screens |
| `tests/` | Checks the decisions, deliveries, logins, imports, inbox, export and helper without the AI |

## Run it on a laptop

```bash
pip install -r requirements.txt
export GEMINI_API_KEY=your-key      # Windows: set GEMINI_API_KEY=your-key
python app.py
```

Then open http://localhost:5000. Without a key, the samples still work from saved readings.

Optional settings: `KV_REST_API_URL` and `KV_REST_API_TOKEN` (Upstash Redis) keep the history. `INBOX_EMAIL` and `INBOX_PASSWORD` (a Gmail app password) connect the shared inbox.

## What I'd build next

- Read the vendor's delivery note, so the warehouse only has to confirm the count.
- Take orders and payments straight from the company's finance system.
- The company's own sign-in, with a second approver for large amounts.

All companies, people, tax numbers and bank accounts here are made up.

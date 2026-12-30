# Invoice Desk

Reads a vendor invoice, checks it against the company's records, and explains the decision.

Built for the Zamp AI Solutions Analyst case study, problem statement 1: invoice processing, from PDF to decision.

## How it works

```mermaid
flowchart LR
  A[PDF or photo] --> B[1. Read<br/>AI]
  B --> C[2. Check the invoice]
  C --> D[3. Check the vendor]
  D --> E[4. Find the order]
  E --> F[5. Compare]
  F --> G{6. Decide}
  G -->|every check passes| H[Approved]
  G -->|a person must judge| I[Needs review<br/>one clear question]
  G -->|clear problem| J[Rejected<br/>email drafted]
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

You can also upload any PDF, JPG, PNG or WEBP. Upload the same invoice twice and the second one is caught.

## Assumptions

The rules are in [`desk/rules.py`](desk/rules.py) and on the Records page. They are our own choices, not a standard.

- Prices and order totals may be up to 2% higher than agreed.
- Orders are written before tax, so invoices are compared before tax.
- A changed bank account always needs a phone call to the number already on file.
- Without an order number the app suggests a match, and a person always confirms it.
- Invoices above ₹5,00,000 always need a person.
- Samples are judged against the same starting records every time, so a demo gives the same answer twice. Approved uploads are added to the records.

## If the AI is busy

Free AI limits are small, so there are fallbacks: other Gemini models, then an earlier reading of the same file, then a saved reading for the built-in samples. The screen always says which one was used. If nothing works, the invoice waits for a person. It is never approved by guesswork.

## Where things are

| File | Job |
|---|---|
| `app.py` | Web server |
| `desk/pipeline.py` | Runs the six steps in order |
| `desk/reader.py` | Step 1, talks to Gemini |
| `desk/stages.py` | Steps 2 to 5, the checks |
| `desk/decide.py` | Step 6, the decision, question and email |
| `desk/store.py` | Run history |
| `data/` | Made-up vendors, orders and paid invoices |
| `public/`, `templates/` | The screens |
| `tests/test_rules.py` | Checks the decisions without the AI |

## Run it on a laptop

```bash
pip install -r requirements.txt
export GEMINI_API_KEY=your-key      # Windows: set GEMINI_API_KEY=your-key
python app.py
```

Then open http://localhost:5000. Without a key, the samples still work from saved readings.

## What I'd build next

- Read invoices straight from the shared inbox, instead of an upload.
- Take orders and payments from the company's real system.
- Check delivery notes too, so we only pay for goods that arrived.
- Sign-in, so the log shows which person made each decision.

All companies, people, tax numbers and bank accounts here are made up.

# Trade-finance LC document extraction (proof of concept)

Pulls fields out of letter-of-credit presentations (LC / MT700, commercial
invoice, bill of lading) and flags discrepancies for a human checker.

## How each file is handled (cheapest first)

| File | Route | Cost |
|---|---|---|
| SWIFT MT700 text (or a PDF holding it) | Tag parser (`lc_extract/mt700.py`) | Free |
| Digital PDF with a text layer | PDF text, then Claude extraction | LLM tokens only |
| Scan / photo | PaddleOCR (local), then Claude extraction | LLM tokens only |
| Scan, PaddleOCR confidence below `--min-conf` | Sarvam (stub, see `lc_extract/ocr.py`), then Claude | Sarvam per page + LLM |
| Scan with `--vision` | Page goes to Claude directly, no OCR | Higher LLM tokens |

All results then go through cross-document checks (`lc_extract/validate.py`):
currency, amount within tolerance, LC number cited, beneficiary vs seller,
shipment date vs latest shipment and expiry, ports, and claused B/L.
These are flags for review, not final decisions.

## Setup

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
ant auth login        # or set ANTHROPIC_API_KEY
```

## Use

Put one presentation per folder, with files named `lc_*`, `invoice_*`, `bl_*`:

```
samples/set_001/lc_mt700.txt
samples/set_001/invoice_001.pdf
samples/set_001/bl_001.jpg
samples/set_001/expected.json     # optional, hand-checked answers for eval
```

```
python run.py samples --out out                          # Opus 5.5 extraction
python run.py samples --out out --model claude-haiku-5-5 # cheaper extraction
python run.py samples --out out --vision                 # no OCR, Claude reads scans
python eval.py samples out                               # field accuracy and cost
pytest                                                   # offline tests
```

## Web UI: document and extracted values side by side

```
python app.py        # then open http://127.0.0.1:8000
```

- Drop in an LC presentation (LC / MT700, invoice, B/L) and confirm each file's type.
- Pick the model, and whether Claude reads scans directly (no OCR).
- Left: the original document, or the text the pipeline read from it.
  Click a field on the right to highlight that value in the text (dates and amounts match common formats).
- Right: extracted values. Mark each one correct or wrong, or type the right value.
  "Save as expected.json" stores the checked values; `python eval.py uploads uploads` then scores them.
- Discrepancy flags appear above the documents. Earlier sets reopen from the header.

Runs on localhost only. Uploaded documents stay in `uploads/`, which git ignores.

## Comparing approaches

Run the same 50 or so real sets three ways (PaddleOCR + Haiku, PaddleOCR + Opus,
`--vision`) into different `--out` folders, then `eval.py` each one. Pick on
field accuracy per dollar, not accuracy alone.

## Not done yet

- Sarvam call is a stub: add it from Sarvam's current API docs if you need Indic-language pages.
- Document type comes from the file name; a classifier step would remove that rule.
- Packing list, certificate of origin and insurance schemas are not written yet.

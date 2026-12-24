# MT700 L/C field extractor (free, local-only POC)

Extracts SWIFT MT700 fields 45A, 46A and 47A (plus optional 71B, 48, 49, 78 and others)
verbatim from L/C PDFs and shows them beside the original pages. No paid APIs, no cloud
calls, no API key: documents never leave the machine.

## Install

```
cd C:\Users\ramba\tradefinance-lc-extract
python -m venv .venv                 # skip if .venv already exists
.venv\Scripts\activate
pip install -r streamlit_poc/requirements.txt
pip install -r streamlit_poc/requirements-ocr.txt   # only for scanned PDFs; large download
```

## Run

```
cd streamlit_poc
streamlit run app.py
```

It opens at http://localhost:8501.

## Control page (start / stop, share link)

```
cd streamlit_poc
python control_panel.py      # then open http://127.0.0.1:8600
```

Start / Stop run or end the local app. The page also stores the Streamlit Cloud link so you
can copy it for collaborators. It listens on 127.0.0.1, so only your PC can use the buttons.

## Share with collaborators: Streamlit Community Cloud (free)

1. Sign in at https://share.streamlit.io with GitHub.
2. Create app: repo `rambaskar2k/DocAI-extract`, branch `main`, main file `streamlit_poc/app.py`.
3. Private repo means a private app: invite collaborators by email under Settings > Sharing.
4. Start, stop (sleep), reboot or delete the Cloud app from that dashboard. Idle apps sleep on their own.

On Cloud, PDFs are processed on Streamlit's servers, not your PC, and there is no OCR
(`requirements-ocr.txt` is local only), so scanned pages show "PaddleOCR not installed".

## How extraction works

1. Each page is read with PyMuPDF (`get_text(sort=True)`), top to bottom.
   Pages with no text layer go to PaddleOCR, and only those pages.
2. Header/footer lines are removed: the regex list in the sidebar (Page n of m,
   SYNTHETIC EXPORT DOCUMENT SET, CONFIDENTIAL - FOR VALIDATION TESTING ONLY, Generated for)
   plus lines repeated at the top or bottom of most pages. Tag lines are never removed.
3. A field starts at a line beginning with its tag (`46A:` or `:46A:`) and runs until the
   next line beginning with any MT700 tag, across page breaks. Lines are copied verbatim.
4. "Validation details" at the bottom shows the cleaned text and every removed line per page.

## Limits

- Tag headers must start a line and be followed by a colon (`46A:` / `:46A:`).
- PyMuPDF reports spacing as the PDF stores it, so runs of spaces may come out as one.
- OCR text is only as good as the scan; check OCR pages against the image on the left.

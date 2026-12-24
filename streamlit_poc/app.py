"""MT700 Letter of Credit field extractor: 100% free and local.

Extracts SWIFT MT700 fields (45A, 46A, 47A and optional others) verbatim from
L/C PDFs, and shows them beside the original pages for validation.

- Digital PDFs: PyMuPDF text layer, sorted top-to-bottom.
- Scanned pages (no text layer): PaddleOCR on CPU, only for those pages.
- No paid APIs, no cloud calls: the document never leaves this machine.

Run:  streamlit run app.py
"""
import json
import math
import re
import statistics
from collections import Counter
from datetime import datetime

try:
    import pymupdf as fitz  # current name of the PyMuPDF package
except ImportError:  # older PyMuPDF releases
    import fitz

import streamlit as st

# ---------------------------------------------------------------------------
# SWIFT tags
# ---------------------------------------------------------------------------
TAG_NAMES = {
    "27": "Sequence of Total", "40A": "Form of Documentary Credit", "20": "Documentary Credit Number",
    "23": "Reference to Pre-Advice", "31C": "Date of Issue", "40E": "Applicable Rules",
    "31D": "Date and Place of Expiry", "51A": "Applicant Bank", "51D": "Applicant Bank",
    "50": "Applicant", "59": "Beneficiary", "32B": "Currency Code, Amount",
    "39A": "Percentage Credit Amount Tolerance", "39C": "Additional Amounts Covered",
    "41A": "Available With ... By ...", "41D": "Available With ... By ...",
    "42C": "Drafts at ...", "42A": "Drawee", "42D": "Drawee", "42M": "Mixed Payment Details",
    "42P": "Negotiation/Deferred Payment Details", "43P": "Partial Shipments", "43T": "Transhipment",
    "44A": "Place of Taking in Charge/Dispatch from .../Place of Receipt",
    "44E": "Port of Loading/Airport of Departure", "44F": "Port of Discharge/Airport of Destination",
    "44B": "Place of Final Destination/For Transportation to .../Place of Delivery",
    "44C": "Latest Date of Shipment", "44D": "Shipment Period",
    "45A": "Description of Goods and/or Services", "46A": "Documents Required",
    "47A": "Additional Conditions", "45B": "Description of Goods and/or Services (MT701)",
    "46B": "Documents Required (MT701)", "47B": "Additional Conditions (MT701)",
    "49G": "Special Payment Conditions for Beneficiary", "49H": "Special Payment Conditions for Bank Only",
    "71D": "Charges", "71B": "Charges", "48": "Period for Presentation in Days",
    "49": "Confirmation Instructions", "58A": "Requested Confirmation Party",
    "58D": "Requested Confirmation Party", "53A": "Reimbursing Bank", "53D": "Reimbursing Bank",
    "78": "Instructions to the Paying/Accepting/Negotiating Bank",
    "57A": "'Advise Through' Bank", "57B": "'Advise Through' Bank", "57D": "'Advise Through' Bank",
    "72Z": "Sender to Receiver Information", "72": "Sender to Receiver Information",
}
MAIN_TAGS = ["45A", "46A", "47A"]
OTHER_TAGS = ["71B", "48", "49", "78", "57A", "20", "31D", "32B", "39A", "43P", "43T",
              "44C", "44E", "44F", "50", "59"]

# Lines removed before parsing (case-insensitive regex, one per entry)
DEFAULT_NOISE = [
    r"^\W*page\s*\d+(\s*(of|/)\s*\d+)?\W*$",   # "Page 2", "- Page 2 of 5 -"
    r"\bpage\s+\d+\s*(of|/)\s*\d+",             # "... Page 2 of 5" inside a footer line
    r"SYNTHETIC EXPORT DOCUMENT SET",
    r"CONFIDENTIAL\s*[-–—]\s*FOR VALIDATION TESTING ONLY",
    r"\bGenerated for\b",
]


def tag_regex(tags):
    """Header line: optional leading colon, the tag, optional spaces, a colon. E.g. '46A:' or ':46A:'."""
    alts = "|".join(sorted(set(tags), key=len, reverse=True))
    return re.compile(rf"^\s*:?({alts})\s*:(.*)$")


# ---------------------------------------------------------------------------
# Text extraction
# ---------------------------------------------------------------------------
@st.cache_resource(show_spinner="Loading PaddleOCR (first time only)...")
def get_ocr():
    from paddleocr import PaddleOCR

    try:  # PaddleOCR 3.x
        return PaddleOCR(lang="en", use_doc_orientation_classify=False,
                         use_doc_unwarping=False, use_textline_orientation=False)
    except Exception:  # PaddleOCR 2.x
        return PaddleOCR(lang="en", use_angle_cls=False, show_log=False)


def _ocr_items(ocr, img):
    """Return OCR words/lines as (x0, y0, x1, y1, text) for PaddleOCR 3.x or 2.x."""
    items = []
    if hasattr(ocr, "predict"):
        for res in ocr.predict(img):
            texts = res["rec_texts"]
            try:
                boxes = res["rec_boxes"]
            except (KeyError, TypeError):
                boxes = None
            if boxes is None or len(boxes) != len(texts):
                boxes = [[min(p[0] for p in poly), min(p[1] for p in poly),
                          max(p[0] for p in poly), max(p[1] for p in poly)] for poly in res["rec_polys"]]
            for text, b in zip(texts, boxes):
                items.append((float(b[0]), float(b[1]), float(b[2]), float(b[3]), text))
    else:
        for line in (ocr.ocr(img, cls=False) or [[]])[0] or []:
            poly, (text, _score) = line
            xs, ys = [p[0] for p in poly], [p[1] for p in poly]
            items.append((min(xs), min(ys), max(xs), max(ys), text))
    return items


def _items_to_lines(items):
    """Group OCR boxes into text lines: top-to-bottom, then left-to-right."""
    if not items:
        return []
    height = statistics.median(max(i[3] - i[1], 1.0) for i in items)
    items = sorted(items, key=lambda i: (i[1] + i[3]) / 2)
    lines, current, current_y = [], [], None
    for it in items:
        yc = (it[1] + it[3]) / 2
        if current and abs(yc - current_y) > 0.5 * height:
            lines.append(" ".join(t[4] for t in sorted(current, key=lambda t: t[0])))
            current = []
        current.append(it)
        current_y = sum((t[1] + t[3]) / 2 for t in current) / len(current)
    lines.append(" ".join(t[4] for t in sorted(current, key=lambda t: t[0])))
    return lines


def ocr_page(page, dpi):
    import numpy as np

    pix = page.get_pixmap(dpi=dpi, alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    img = img[:, :, ::-1].copy()  # RGB -> BGR, as PaddleOCR expects
    return _items_to_lines(_ocr_items(get_ocr(), img))


@st.cache_data(show_spinner="Reading pages...")
def extract_pages(pdf_bytes, use_ocr=True, ocr_dpi=300, min_chars=20):
    """Return one dict per page: number, method, raw lines (verbatim, right-trimmed)."""
    pages = []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        for page in doc:
            text = page.get_text("text", sort=True)
            if len(text.strip()) >= min_chars:
                method, lines = "text layer", text.splitlines()
            elif not use_ocr:
                method, lines = "no text layer (OCR off)", []
            else:
                try:
                    method, lines = f"PaddleOCR @ {ocr_dpi} DPI", ocr_page(page, ocr_dpi)
                except ImportError:
                    method, lines = "no text layer (PaddleOCR not installed)", []
                except Exception as e:  # keep the other pages usable
                    method, lines = f"OCR failed: {e}", []
            pages.append({"number": page.number + 1, "method": method,
                          "lines": [ln.rstrip() for ln in lines]})
    return pages


@st.cache_data(show_spinner=False)
def render_page(pdf_bytes, index, dpi):
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        return doc[index].get_pixmap(dpi=dpi, alpha=False).tobytes("png")


# ---------------------------------------------------------------------------
# Header / footer removal
# ---------------------------------------------------------------------------
def _shape(line):
    return re.sub(r"\s+", " ", re.sub(r"\d+", "#", line.strip().lower()))


def recurring_lines(pages, tag_re, edge=3):
    """Lines repeated near the top/bottom of most pages (headers/footers), digits ignored."""
    if len(pages) < 2:
        return set()
    counts = Counter()
    for p in pages:
        nonblank = [ln for ln in p["lines"] if ln.strip()]
        edges = {_shape(ln) for ln in nonblank[:edge] + nonblank[-edge:] if not tag_re.match(ln)}
        counts.update(edges)
    # Real headers/footers repeat on (nearly) every page; content like "NOT ALLOWED" may repeat on a few
    need = max(2, math.ceil(0.8 * len(pages)))
    return {s for s, c in counts.items() if c >= need and len(s) > 2}


def clean_pages(pages, noise_patterns, auto_recurring, tag_re):
    noise = [re.compile(p, re.IGNORECASE) for p in noise_patterns]
    recurring = recurring_lines(pages, tag_re) if auto_recurring else set()
    cleaned = []
    for p in pages:
        kept, removed = [], []
        for ln in p["lines"]:
            is_tag = bool(tag_re.match(ln))
            if not is_tag and (any(n.search(ln) for n in noise) or (ln.strip() and _shape(ln) in recurring)):
                removed.append(ln)
            else:
                kept.append(ln)
        while kept and not kept[0].strip():  # blank lines left at the page edges
            kept.pop(0)
        while kept and not kept[-1].strip():
            kept.pop()
        cleaned.append({**p, "lines": kept, "removed": removed})
    return cleaned


# ---------------------------------------------------------------------------
# Field parsing
# ---------------------------------------------------------------------------
def parse_blocks(cleaned, tag_re):
    """Split the document into blocks, each from one tag header to the next, across pages."""
    blocks, current = [], None
    for p in cleaned:
        for ln in p["lines"]:
            m = tag_re.match(ln)
            if m:
                current = {"tag": m.group(1), "lines": [], "pages": []}
                blocks.append(current)
            if current is not None:
                current["lines"].append(ln)
                if p["number"] not in current["pages"]:
                    current["pages"].append(p["number"])
    for b in blocks:
        while b["lines"] and not b["lines"][-1].strip():
            b["lines"].pop()
        b["text"] = "\n".join(b["lines"])
        b["name"] = TAG_NAMES.get(b["tag"], "")
    return blocks


def extract_fields(pdf_bytes, selected, noise_patterns=DEFAULT_NOISE, auto_recurring=True,
                   use_ocr=True, ocr_dpi=300):
    """Full pipeline. Returns (pages, cleaned pages, found blocks in document order, missing tags)."""
    tag_re = tag_regex(list(TAG_NAMES) + list(selected))  # every known tag is a boundary
    pages = extract_pages(pdf_bytes, use_ocr, ocr_dpi)
    cleaned = clean_pages(pages, noise_patterns, auto_recurring, tag_re)
    found = [b for b in parse_blocks(cleaned, tag_re) if b["tag"] in selected]
    missing = [t for t in selected if t not in {b["tag"] for b in found}]
    return pages, cleaned, found, missing


def to_json(file_name, pages, found, missing):
    return json.dumps({
        "file": file_name,
        "extracted_at": datetime.now().isoformat(timespec="seconds"),
        "page_count": len(pages),
        "page_methods": {p["number"]: p["method"] for p in pages},
        "fields": [{"tag": b["tag"], "name": b["name"], "pages": b["pages"], "text": b["text"]} for b in found],
        "not_found": missing,
    }, indent=2, ensure_ascii=False)


def to_txt(file_name, found, missing):
    out = [f"File: {file_name}", ""]
    for b in found:
        out += [f"===== {b['tag']} {b['name']} | page(s) {', '.join(map(str, b['pages']))} =====", b["text"], ""]
    for t in missing:
        out += [f"===== {t} {TAG_NAMES.get(t, '')} =====", "Not found in document", ""]
    return "\n".join(out)


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------
def show_code(text):
    try:
        st.code(text, language=None, wrap_lines=True)
    except TypeError:  # older Streamlit without wrap_lines
        st.code(text, language=None)


def main():
    st.set_page_config(page_title="MT700 L/C field extractor (local)", layout="wide")
    st.title("MT700 L/C field extractor")
    st.caption("Runs entirely on this machine: PyMuPDF text layer, with PaddleOCR only for pages without one. "
               "No paid APIs and no cloud calls.")

    with st.sidebar:
        st.header("Fields")
        main_tags = st.multiselect("SWIFT tags to extract", MAIN_TAGS, default=MAIN_TAGS,
                                   format_func=lambda t: f"{t} {TAG_NAMES[t]}")
        detect_other = st.toggle("Also extract other tags", value=False)
        other_tags = st.multiselect("Other tags", OTHER_TAGS, default=["71B", "48", "49", "78"],
                                    disabled=not detect_other,
                                    format_func=lambda t: f"{t} {TAG_NAMES.get(t, '')}")
        extra = st.text_input("More tags (comma separated)", "", disabled=not detect_other,
                              help="Any tag not in the list, e.g. 42C, 72Z")

        st.header("Header / footer cleanup")
        auto_recurring = st.toggle("Auto-detect lines repeated at the top/bottom of pages", value=True)
        noise_text = st.text_area("Also strip lines matching (one regex per line, case-insensitive)",
                                  "\n".join(DEFAULT_NOISE), height=160)

        st.header("Scanned pages")
        use_ocr = st.toggle("Use PaddleOCR for pages without a text layer", value=True)
        ocr_dpi = st.select_slider("OCR resolution (DPI)", [200, 300, 400], value=300)
        view_dpi = st.select_slider("Preview resolution (DPI)", [100, 150, 200], value=150)

    selected = list(main_tags)
    if detect_other:
        selected += other_tags
        selected += [t.strip().upper() for t in extra.split(",") if re.fullmatch(r"\s*\d{2}[A-Za-z]?\s*", t)]
    selected = list(dict.fromkeys(selected))

    upload = st.file_uploader("Upload an L/C PDF", type=["pdf"])
    if not upload:
        st.info("Upload a PDF to start. Digital and scanned PDFs both work; multi-page is fine.")
        return
    if not selected:
        st.warning("Choose at least one tag in the sidebar.")
        return

    pdf_bytes = upload.getvalue()
    noise = [p for p in noise_text.splitlines() if p.strip()]
    try:
        for p in noise:
            re.compile(p)
    except re.error as e:
        st.error(f"Header/footer pattern is not a valid regex: {p!r} ({e})")
        return
    try:
        pages, cleaned, found, missing = extract_fields(pdf_bytes, selected, noise, auto_recurring, use_ocr, ocr_dpi)
    except Exception as e:
        st.error(f"Could not read this PDF: {e}")
        return

    methods = Counter(p["method"] for p in pages)
    st.caption(f"{len(pages)} page(s) · " + " · ".join(f"{m}: {c}" for m, c in methods.items()))
    for p in pages:
        if p["method"].startswith(("no text layer", "OCR failed")):
            st.warning(f"Page {p['number']}: {p['method']}. Fields on this page cannot be extracted.")

    left, right = st.columns(2)

    with left:
        st.subheader("Original document")
        mode = st.radio("View", ["One page", "All pages"], horizontal=True, label_visibility="collapsed")
        if mode == "One page":
            jump = {f"{b['tag']} (page {b['pages'][0]})": b["pages"][0] for b in found}
            target = st.selectbox("Jump to field", ["-"] + list(jump), index=0)
            default_page = jump.get(target, 1)
            page_no = st.number_input("Page", 1, len(pages), value=default_page, step=1)
            st.image(render_page(pdf_bytes, page_no - 1, view_dpi), caption=f"Page {page_no} of {len(pages)}")
        else:
            with st.container(height=1000):
                for i in range(len(pages)):
                    st.image(render_page(pdf_bytes, i, view_dpi), caption=f"Page {i + 1} of {len(pages)}")

    with right:
        st.subheader("Extracted fields")
        d1, d2 = st.columns(2)
        base = upload.name.rsplit(".", 1)[0]
        d1.download_button("Download JSON", to_json(upload.name, pages, found, missing),
                           file_name=f"{base}_fields.json", mime="application/json", use_container_width=True)
        d2.download_button("Download TXT", to_txt(upload.name, found, missing),
                           file_name=f"{base}_fields.txt", mime="text/plain", use_container_width=True)

        counts = Counter(b["tag"] for b in found)
        seen = Counter()
        for b in found:  # document order
            seen[b["tag"]] += 1
            label = f"**{b['tag']}** {b['name']}"
            if counts[b["tag"]] > 1:
                label += f" (occurrence {seen[b['tag']]} of {counts[b['tag']]})"
            st.markdown(label)
            pages_txt = ", ".join(map(str, b["pages"]))
            st.caption(f"Page{'s' if len(b['pages']) > 1 else ''} {pages_txt} · {len(b['lines'])} line(s)")
            show_code(b["text"])
        for t in missing:
            st.markdown(f"**{t}** {TAG_NAMES.get(t, '')}")
            st.warning("Not found in document")

    with st.expander("Validation details: cleaned text and removed header/footer lines"):
        for p in cleaned:
            st.markdown(f"**Page {p['number']}** · {p['method']} · {len(p['removed'])} line(s) removed")
            if p["removed"]:
                st.text("Removed:\n" + "\n".join(p["removed"]))
            st.text("\n".join(p["lines"]) or "(no text)")


if __name__ == "__main__":
    main()

"""Decide the cheapest route for each file: SWIFT text, PDF text layer, or OCR."""
from pathlib import Path

from .mt700 import looks_like_mt700

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
MIN_CHARS_PER_PAGE = 200  # below this a PDF page is treated as a scan


def doc_type_from_name(path: Path) -> str:
    """Guess the document type from the file name. Rename files to match."""
    n = path.stem.lower()
    if any(k in n for k in ("mt700", "lc", "credit")):
        return "lc"
    if any(k in n for k in ("invoice", "inv")):
        return "invoice"
    if any(k in n for k in ("bl", "lading", "bol")):
        return "bl"
    return "unknown"


def pdf_text(path: Path) -> tuple[str, int]:
    import pymupdf as fitz

    with fitz.open(path) as doc:
        return "\n".join(page.get_text() for page in doc), doc.page_count


def route(path: Path) -> tuple[str, str]:
    """Return (route, text). route is one of: mt700, text, ocr."""
    ext = path.suffix.lower()
    if ext in {".txt", ".fin", ".mt", ".swift"}:
        text = path.read_text(encoding="utf-8", errors="replace")
        return ("mt700" if looks_like_mt700(text) else "text"), text
    if ext == ".pdf":
        text, pages = pdf_text(path)
        if looks_like_mt700(text):
            return "mt700", text
        if len(text.strip()) >= MIN_CHARS_PER_PAGE * max(pages, 1):
            return "text", text
        return "ocr", ""
    if ext in IMAGE_EXT:
        return "ocr", ""
    raise ValueError(f"Unsupported file type: {path.name}")

"""OCR engines. PaddleOCR runs locally (free); Sarvam is a paid fallback."""
import os
from pathlib import Path
from typing import Optional

_paddle = None


def paddle_ocr(path: Path) -> tuple[str, float]:
    """Return (text, mean confidence 0-1). Needs: pip install paddleocr paddlepaddle"""
    global _paddle
    from paddleocr import PaddleOCR

    if _paddle is None:
        _paddle = PaddleOCR(lang="en", use_doc_orientation_classify=True, use_doc_unwarping=False)
    lines, scores = [], []
    for page in _paddle.predict(str(path)):
        lines.extend(page["rec_texts"])
        scores.extend(page["rec_scores"])
        lines.append("")  # page break
    conf = sum(scores) / len(scores) if scores else 0.0
    return "\n".join(lines), conf


def sarvam_ocr(path: Path) -> Optional[str]:
    """Placeholder for Sarvam Document Intelligence.

    Not implemented: fill this in from Sarvam's current API docs with your own
    key in SARVAM_API_KEY. Returns None until then, so the pipeline falls back
    to the PaddleOCR text or to sending the page to Claude directly (--vision).
    """
    if not os.environ.get("SARVAM_API_KEY"):
        return None
    raise NotImplementedError("Add the Sarvam Document Intelligence call here.")

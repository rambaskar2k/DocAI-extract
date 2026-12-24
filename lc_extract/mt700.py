"""Zero-cost path: parse SWIFT MT700 text by its field tags. No OCR, no LLM."""
import re
from datetime import datetime
from typing import Dict, Optional

from .schemas import LetterOfCredit

TAG_RE = re.compile(r"^:(\d{2}[A-Z]?):", re.MULTILINE)


def looks_like_mt700(text: str) -> bool:
    tags = set(TAG_RE.findall(text))
    return {"20", "32B", "59"}.issubset(tags) and ("46A" in tags or "45A" in tags)


def split_tags(text: str) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    matches = list(TAG_RE.finditer(text))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        fields[m.group(1)] = text[m.end():end].strip()
    return fields


def _yymmdd(value: str) -> Optional[str]:
    try:
        return datetime.strptime(value[:6], "%y%m%d").strftime("%Y-%m-%d")
    except ValueError:
        return None


def _amount(value: str) -> Optional[float]:
    # SWIFT uses a comma as the decimal mark: USD125000,50
    try:
        return float(value.replace(",", "."))
    except ValueError:
        return None


def _items(value: str) -> list:
    # 46A / 47A items usually start with "+" or a number like "1." on a new line
    parts = re.split(r"\n\s*(?:\+|\d+[.)])\s*", "\n" + value)
    return [" ".join(p.split()) for p in parts if p.strip()]


def parse_mt700(text: str) -> LetterOfCredit:
    f = split_tags(text)
    lc = LetterOfCredit()
    lc.lc_number = f.get("20")
    if "31C" in f:
        lc.issue_date = _yymmdd(f["31C"])
    if "31D" in f:
        lc.expiry_date = _yymmdd(f["31D"])
        lc.expiry_place = f["31D"][6:].strip() or None
    if "32B" in f:
        m = re.match(r"([A-Z]{3})\s*([\d.,]+)", f["32B"])
        if m:
            lc.currency, lc.amount = m.group(1), _amount(m.group(2))
    if "39A" in f:
        m = re.match(r"(\d+)\s*/\s*(\d+)", f["39A"])
        if m:
            lc.tolerance_plus_pct, lc.tolerance_minus_pct = float(m.group(1)), float(m.group(2))
    lc.applicant = " ".join(f["50"].split()) if "50" in f else None
    lc.beneficiary = " ".join(f["59"].split()) if "59" in f else None
    lc.issuing_bank = f.get("51A") or f.get("51D")
    lc.partial_shipments = f.get("43P")
    lc.transhipment = f.get("43T")
    lc.port_of_loading = f.get("44E")
    lc.port_of_discharge = f.get("44F")
    if "44C" in f:
        lc.latest_shipment_date = _yymmdd(f["44C"])
    lc.goods_description = " ".join(f["45A"].split()) if "45A" in f else None
    lc.documents_required = _items(f.get("46A", ""))
    lc.additional_conditions = _items(f.get("47A", ""))
    if "48" in f:
        m = re.search(r"\d+", f["48"])
        lc.presentation_period_days = int(m.group()) if m else None
    lc.unreadable_fields = [
        name for name in ("lc_number", "currency", "amount", "beneficiary", "expiry_date")
        if getattr(lc, name) is None
    ]
    return lc

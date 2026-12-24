"""Cross-document checks in the spirit of UCP 600. Flags for a human, not final decisions."""
import re
from typing import Optional


def _norm(s: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _first_line(s: Optional[str]) -> str:
    # Name is usually the first line / segment before the address
    return _norm(re.split(r"[\n,]", s or "")[0])


def check(lc: Optional[dict], invoice: Optional[dict], bl: Optional[dict]) -> list[dict]:
    issues = []

    def flag(rule, detail, severity="discrepancy"):
        issues.append({"rule": rule, "severity": severity, "detail": detail})

    if not lc:
        flag("lc_missing", "No letter of credit in this set", "error")
        return issues

    for doc_name, doc in (("lc", lc), ("invoice", invoice), ("bl", bl)):
        if doc and doc.get("unreadable_fields"):
            flag("unreadable", f"{doc_name}: {', '.join(doc['unreadable_fields'])}", "review")

    if invoice:
        if lc.get("currency") and invoice.get("currency") and lc["currency"] != invoice["currency"]:
            flag("currency", f"Invoice {invoice['currency']} vs LC {lc['currency']}")
        if lc.get("amount") is not None and invoice.get("total_amount") is not None:
            ceiling = lc["amount"] * (1 + (lc.get("tolerance_plus_pct") or 0) / 100)
            if invoice["total_amount"] > ceiling + 0.005:
                flag("amount", f"Invoice {invoice['total_amount']} exceeds LC limit {ceiling:.2f} (UCP 600 art. 18/30)")
        if lc.get("lc_number") and invoice.get("lc_number_referenced") and \
                _norm(lc["lc_number"]) != _norm(invoice["lc_number_referenced"]):
            flag("lc_reference", f"Invoice cites {invoice['lc_number_referenced']}, LC is {lc['lc_number']}")
        if lc.get("beneficiary") and invoice.get("seller"):
            if _first_line(invoice["seller"]) not in _norm(lc["beneficiary"]):
                flag("beneficiary", "Invoice seller does not match LC beneficiary (UCP 600 art. 18a)", "review")

    if bl:
        shipped, latest, expiry = bl.get("on_board_date"), lc.get("latest_shipment_date"), lc.get("expiry_date")
        if shipped and latest and shipped > latest:
            flag("late_shipment", f"On-board {shipped} after latest shipment {latest}")
        if shipped and expiry and shipped > expiry:
            flag("after_expiry", f"On-board {shipped} after LC expiry {expiry}")
        for field in ("port_of_loading", "port_of_discharge"):
            if lc.get(field) and bl.get(field) and _norm(lc[field]) not in _norm(bl[field]) \
                    and _norm(bl[field]) not in _norm(lc[field]):
                flag(field, f"B/L {bl[field]!r} vs LC {lc[field]!r}", "review")
        if bl.get("clean_on_board") is False:
            flag("claused_bl", "B/L carries a clause on goods or packaging (UCP 600 art. 27)")

    return issues

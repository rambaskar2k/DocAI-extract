"""Offline tests: no OCR engine, no API calls."""
from pathlib import Path

from lc_extract.mt700 import looks_like_mt700, parse_mt700
from lc_extract.validate import check

SAMPLE = Path(__file__).parent.parent / "samples" / "set_001" / "lc_mt700.txt"


def test_mt700_parse():
    text = SAMPLE.read_text()
    assert looks_like_mt700(text)
    lc = parse_mt700(text)
    assert lc.lc_number == "LC2026EXP00417"
    assert (lc.currency, lc.amount) == ("USD", 125000.0)
    assert (lc.tolerance_plus_pct, lc.tolerance_minus_pct) == (10.0, 10.0)
    assert lc.expiry_date == "2027-01-15" and lc.expiry_place == "SINGAPORE"
    assert lc.latest_shipment_date == "2026-12-20"
    assert len(lc.documents_required) == 4
    assert len(lc.additional_conditions) == 2
    assert lc.presentation_period_days == 21
    assert lc.unreadable_fields == []


def test_validation_flags():
    lc = parse_mt700(SAMPLE.read_text()).model_dump()
    invoice = {"currency": "USD", "total_amount": 140000.0, "lc_number_referenced": "LC2026EXP00417",
               "seller": "SAMPLE TEXTILES PVT LTD, TIRUPPUR", "unreadable_fields": []}
    bl = {"on_board_date": "2026-12-28", "port_of_loading": "Chennai Port",
          "port_of_discharge": "Singapore Port", "clean_on_board": True, "unreadable_fields": []}
    rules = {i["rule"] for i in check(lc, invoice, bl)}
    assert rules == {"amount", "late_shipment"}  # 140k > 137.5k ceiling; shipped after 20 Dec


def test_clean_set_has_no_flags():
    lc = parse_mt700(SAMPLE.read_text()).model_dump()
    invoice = {"currency": "USD", "total_amount": 125000.0, "lc_number_referenced": "LC2026EXP00417",
               "seller": "SAMPLE TEXTILES PVT LTD", "unreadable_fields": []}
    bl = {"on_board_date": "2026-12-10", "port_of_loading": "CHENNAI PORT, INDIA",
          "port_of_discharge": "SINGAPORE PORT", "clean_on_board": True, "unreadable_fields": []}
    assert check(lc, invoice, bl) == []

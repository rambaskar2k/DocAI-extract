"""Target schemas for each trade-finance document type.

Dates are ISO strings (YYYY-MM-DD). Anything the document does not show, or
that cannot be read, is null and its name goes in `unreadable_fields`:
the model must never guess.
"""
from typing import List, Optional

from pydantic import BaseModel, Field


class LetterOfCredit(BaseModel):
    lc_number: Optional[str] = Field(None, description="Field 20, documentary credit number")
    issue_date: Optional[str] = Field(None, description="Field 31C")
    expiry_date: Optional[str] = Field(None, description="Field 31D date part")
    expiry_place: Optional[str] = Field(None, description="Field 31D place part")
    issuing_bank: Optional[str] = None
    applicant: Optional[str] = Field(None, description="Field 50, name and address")
    beneficiary: Optional[str] = Field(None, description="Field 59, name and address")
    currency: Optional[str] = Field(None, description="Field 32B, ISO 4217 code")
    amount: Optional[float] = Field(None, description="Field 32B amount")
    tolerance_plus_pct: Optional[float] = Field(None, description="Field 39A first number")
    tolerance_minus_pct: Optional[float] = Field(None, description="Field 39A second number")
    partial_shipments: Optional[str] = Field(None, description="Field 43P")
    transhipment: Optional[str] = Field(None, description="Field 43T")
    port_of_loading: Optional[str] = Field(None, description="Field 44E")
    port_of_discharge: Optional[str] = Field(None, description="Field 44F")
    latest_shipment_date: Optional[str] = Field(None, description="Field 44C")
    goods_description: Optional[str] = Field(None, description="Field 45A")
    documents_required: List[str] = Field(default_factory=list, description="Field 46A, one item per document")
    additional_conditions: List[str] = Field(default_factory=list, description="Field 47A, one item per condition")
    presentation_period_days: Optional[int] = Field(None, description="Field 48")
    unreadable_fields: List[str] = Field(default_factory=list)


class CommercialInvoice(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    seller: Optional[str] = None
    buyer: Optional[str] = None
    lc_number_referenced: Optional[str] = None
    currency: Optional[str] = None
    total_amount: Optional[float] = None
    goods_description: Optional[str] = None
    unreadable_fields: List[str] = Field(default_factory=list)


class BillOfLading(BaseModel):
    bl_number: Optional[str] = None
    shipper: Optional[str] = None
    consignee: Optional[str] = None
    notify_party: Optional[str] = None
    vessel: Optional[str] = None
    port_of_loading: Optional[str] = None
    port_of_discharge: Optional[str] = None
    on_board_date: Optional[str] = None
    clean_on_board: Optional[bool] = Field(None, description="False if any clause declares defective goods or packaging")
    unreadable_fields: List[str] = Field(default_factory=list)


SCHEMAS = {
    "lc": LetterOfCredit,
    "invoice": CommercialInvoice,
    "bl": BillOfLading,
}

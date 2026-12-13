"""
Pydantic schema mirroring InvoiceApi.Services.OcrInvoiceData (C# DTO).

The .NET backend's IOcrService contract expects this exact shape (snake_case JSON
on the wire is fine — the C# side has snake_case naming policy on the OCR raw
response). Keep field names in lockstep with `Codes/InvoiceApi/Services/IOcrService.cs`.

Party split (2026-05-21)
------------------------
`OcrSellerData` and `OcrBuyerData` are distinct classes. Earlier versions
used one shared `OcrPartyData` for both, which leaked the buyer-only
`ten_nguoi_mua` field into seller JSON objects. The two classes diverge by
exactly that one field — the buyer carries the individual person's name,
the seller does not (TT78 invoices never record an "individual seller").

`OcrPartyData` is kept as an alias for `OcrBuyerData` so any straggler
code that imports the old name still works, but new code should target
the explicit Seller/Buyer types.
"""
from __future__ import annotations

from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field


class OcrSellerData(BaseModel):
    """Người bán (seller)."""
    ten:        Optional[str] = Field(None, description="Company name")
    ma_so_thue: Optional[str] = Field(None, description="Tax code (MST)")
    dia_chi:    Optional[str] = Field(None, description="Address")


class OcrBuyerData(BaseModel):
    """Người mua (buyer). Includes the individual buyer-name field that
    only appears on the buyer side of a Vietnamese e-invoice."""
    ten:           Optional[str] = Field(None, description="Buyer company name")
    ma_so_thue:    Optional[str] = Field(None, description="Tax code or CCCD/CMND for household-business buyers")
    dia_chi:       Optional[str] = Field(None, description="Address")
    ten_nguoi_mua: Optional[str] = Field(None, description="Individual buyer name (Họ tên người mua hàng)")


# Backward-compatibility alias. New code should use OcrBuyerData explicitly.
OcrPartyData = OcrBuyerData


class OcrLineItem(BaseModel):
    """One row in chi tiết hàng hóa, dịch vụ."""
    stt: int
    ten_hang_hoa: Optional[str] = None
    don_vi_tinh: Optional[str] = None
    so_luong: Optional[Decimal] = None
    don_gia: Optional[Decimal] = None
    thanh_tien: Optional[Decimal] = None


class OcrInvoiceData(BaseModel):
    ky_hieu_hoa_don: Optional[str] = None
    so_hoa_don: Optional[str] = None
    ngay_lap: Optional[str] = None  # raw string; .NET parses
    hinh_thuc_thanh_toan: Optional[str] = None

    nguoi_ban: Optional[OcrSellerData] = None
    nguoi_mua: Optional[OcrBuyerData] = None

    chi_tiet_hang_hoa: List[OcrLineItem] = Field(default_factory=list)

    tong_tien_chua_thue: Optional[Decimal] = None
    thue_suat: Optional[float] = None
    tien_thue_gtgt: Optional[Decimal] = None
    tong_tien_thanh_toan: Optional[Decimal] = None
    so_tien_bang_chu: Optional[str] = None


class OcrResult(BaseModel):
    """Top-level envelope returned by the FastAPI service."""
    success: bool
    confidence: float
    # Which extraction tier produced the data:
    #   "qr_xml"     — Tier 1: TT78 XML decoded from a QR code (canonical, 100%)
    #   "lookup_xml" — Tier 2: vendor tra-cứu API returned the XML
    #   "ocr_kie"    — Tier 3: full OCR + rule-based field extraction
    tier: Optional[str] = None
    error_message: Optional[str] = None
    raw_response: Optional[str] = None  # debug: structured stage outputs
    data: Optional[OcrInvoiceData] = None

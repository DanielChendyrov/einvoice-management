"""
DEPRECATED after the schema-anchored pivot. The label variants
documented below have been migrated into tt78_schema.yml. This module
forwards to extractors.schema_extractor.extract() and is retained only
so existing imports keep working.
Bkav eHoadon template extractor.

Distinctive features of Bkav TT78 PDFs (observed in real samples):

  * Fully bilingual: every Vietnamese label is followed by "(English)"
        "Đơn vị bán (Seller):"
        "Mã số thuế (Tax Code):"
        "Địa chỉ (Address):"
        "Người mua (Buyer):"
        "Đơn vị (Company name):"
        "Số tiền viết bằng chữ (Amount in words):"
        "Tổng cộng tiền thanh toán (Total payment):"
    Generic KIE strips bilingual parens before anchor matching, so the
    standard labels mostly resolve — but the individual buyer name is on
    a "Người mua (Buyer):" lead-in (NOT "Họ tên người mua hàng"), which
    means the generic extractor currently misses Bkav's buyer name.
    TODO: add Bkav-specific buyer-name anchor.
  * "Mã của Cơ quan thuế:" (full form, not "Mã CQT").
  * Date is "Ngày (day) 15 tháng (month) 01 năm (year) 2026" — generic
    handles this via _VN_DATE_PATTERN after parens-strip.
  * Totals are in a single right-aligned column; subtotals appear as
        "Cộng tiền hàng (Sub total):     24.190.960"
        "Thuế suất GTGT (Tax rate): 5%  Tiền thuế GTGT (VAT amount): 1.209.548"
        "Tổng cộng tiền thanh toán (Total payment): 25.400.508"
    Generic already extracts these; no override needed yet.
  * Footer URL "http://tracuu.ehoadon.vn" and "Mã tra cứu HĐĐT này: <CODE>".

Currently a thin wrapper around generic; overrides queued for after eval.
"""
from __future__ import annotations

from typing import List, Optional

from schema import OcrInvoiceData

from .schema_extractor import extract as _schema_extract


def extract(
    text_lines: list,
    cells: list,
    column_boundaries: Optional[List[int]] = None,
) -> OcrInvoiceData:
    return _schema_extract(text_lines, cells, column_boundaries=column_boundaries)

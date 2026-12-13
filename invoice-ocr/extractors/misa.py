"""
DEPRECATED after the schema-anchored pivot. The label variants
documented below have been migrated into tt78_schema.yml. This module
forwards to extractors.schema_extractor.extract() and is retained only
so existing imports keep working.
MISA meInvoice template extractor.

Distinctive features of MeInvoice TT78 PDFs (observed in real samples):

  * Seller block is unlabeled: company name is the top line, then plain
    "Mã số thuế: <digits>" and "Địa chỉ: …" without (English).
  * Buyer block uses TWO disambiguating fields:
        "Họ tên người mua hàng:"   ← individual buyer name (may be blank)
        "Tên đơn vị:"              ← buyer company / household name
        "MST/CCCD chủ hộ:"         ← buyer's tax code OR national-ID
        "CCCD người mua:"          ← rarely filled; ID of the individual buyer
    The generic extractor already maps "Họ tên người mua hàng" to
    `nguoi_mua.ten_nguoi_mua`, but treats "Tên đơn vị" as buyer-company in
    the wrong slot when both are present.  TODO: override.
  * "Mã CQT" (not "Mã của Cơ quan thuế") for the tax-authority hash.
  * Totals matrix: rows of "Thuế suất X%: <subtotal> <tax> <total>" with
    a final "Tổng cộng:" row carrying the grand totals. The generic
    extractor picks up "Tổng cộng" but currently misses the per-rate
    breakdown.  TODO: parse the matrix.
  * Line items table includes a final "Tiền thuế GTGT" column per row.
  * Footer URL "https://www.meinvoice.vn/tra-cuu" + "Mã tra cứu" code.

For now, this is a thin wrapper around generic; the overrides above are
queued as iterative improvements once the eval harness shows which fields
generic actually misses on MISA invoices.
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

"""
DEPRECATED after the schema-anchored pivot. The label variants
documented below have been migrated into tt78_schema.yml. This module
forwards to extractors.schema_extractor.extract() and is retained only
so existing imports keep working.
FAST eInvoice template extractor.

Distinctive features of FAST eInvoice TT78 PDFs (observed in real samples):

  * "Tên người bán:" leads the seller name (not "Đơn vị bán" like Bkav,
    not unlabeled like MISA). Generic KIE has no anchor for this and
    falls back to the unlabeled-line heuristic, which is brittle.
    TODO: add a Tên-người-bán anchor as a stronger seller-name signal.
  * "Tên người mua:" leads buyer company; "Họ tên người mua:" leads the
    individual buyer name. Generic handles "Họ tên người mua" but not
    "Tên người mua" — buyer.ten is currently dropped.
    TODO: override.
  * "Mã cơ quan thuế cấp:" for the tax-authority hash (yet another
    spelling variant after MISA's "Mã CQT" and Bkav's "Mã của Cơ quan
    thuế").
  * Line items have an extra "Chiết khấu" (discount) column and the
    amount header is "Thành tiền chưa có thuế GTGT" (subtotal before
    VAT) instead of "Thành tiền". Generic regex "thành\\s*tiền" still
    matches, but the column is conceptually the line subtotal, not the
    line total — relevant if we ever cross-check totals.
  * Totals layout is distinct:
        Tổng tiền chưa thuế        7.619.049
        Tổng tiền thuế             380.951
        Tổng tiền chiết khấu       0
        Tổng tiền thanh toán bằng số   8.000.000
        Tổng tiền thanh toán bằng chữ  Tám triệu đồng chẵn
    The generic anchors handle the first two but miss "bằng số" / "bằng
    chữ" as direct anchors.  TODO: add anchors.
  * Buyer fields also include "Mã ĐVCQHVNSNN:" and "Số hộ chiếu:"
    (passport) — uncommon but worth a placeholder.
  * Footer URL "https://einvoice.fast.com.vn" + spaced "Mã tra cứu hóa
    đơn: 59 A15 B17 266 121 4DD" (space-separated, mixed case).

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

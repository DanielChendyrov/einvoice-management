"""
DEPRECATED after the schema-anchored pivot. The label variants
documented below have been migrated into tt78_schema.yml. This module
forwards to extractors.schema_extractor.extract() and is retained only
so existing imports keep working.
EFY eInvoice template extractor.

No real samples collected yet. Stub left as a thin wrapper around generic
so the router has somewhere to dispatch to once EFY invoices arrive.

Known template signals (from public documentation):
  * Footer URL "https://einvoice.efy.com.vn".
  * EFY software MST: 0102134867.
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

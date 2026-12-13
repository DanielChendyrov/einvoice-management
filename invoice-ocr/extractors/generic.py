"""
DEPRECATED — kept as a backward-compatibility shim.

Forwards to `extractors.schema_extractor.extract`, which is the single
universal extractor that replaced the per-provider + generic split.

This module's name is retained only because the original architecture
positioned "generic" as the rule-based baseline against which provider-
specific extractors were measured. With the pivot to schema-anchored
extraction, that distinction no longer exists in code — the YAML
schema's per-field label lists subsume what `generic.extract` used to
do, and validators (validators.py) supply the precision contribution
the per-provider modules were meant to provide.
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

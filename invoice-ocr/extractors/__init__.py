"""
Extractors package.

After the architecture pivot to schema-anchored extraction, the per-provider
modules in this package (misa.py, bkav.py, fast.py, viettel.py, vnpt.py,
efy.py) are *deprecated*. They each forward to schema_extractor.extract()
unchanged. Their docstrings are preserved because they document the
provider-specific label variants that informed tt78_schema.yml — that
documentation is part of the thesis.

For new code, import directly:

    from extractors.schema_extractor import extract

The legacy `dispatch()` function below is kept as a thin shim so any
existing caller continues to work; it ignores the `provider` argument
(the schema extractor doesn't branch on provider) and just runs the
universal extraction.
"""
from __future__ import annotations

from typing import List, Optional

from schema import OcrInvoiceData

from . import schema_extractor


def dispatch(
    provider: str,
    text_lines: list,
    cells: list,
    column_boundaries: Optional[List[int]] = None,
) -> OcrInvoiceData:
    """Backward-compatible router.

    The `provider` argument is retained for callers that still pass it
    (provider classifier diagnostic output, older eval harness invocations)
    but the schema-anchored extractor is the only code path. Whatever
    provider was inferred, the extraction logic is the same — vocabulary
    differences are absorbed by tt78_schema.yml's label-variant lists.
    """
    del provider  # intentionally unused; kept for signature compatibility
    return schema_extractor.extract(
        text_lines, cells, column_boundaries=column_boundaries,
    )


def known_providers() -> list[str]:
    """Provider classifier still surfaces these in analytics. The extractor
    no longer branches on them."""
    return ["misa", "bkav", "fast", "viettel", "vnpt", "efy"]

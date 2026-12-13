# -*- coding: utf-8 -*-
"""Fixed development / test split for the 11 real invoices.

Why this exists
---------------
Once the labels were rebuilt from the PDF text layer, these 11 files became the
only evaluation set AND the obvious place to tune extraction rules. Tuning on
the set you report is how the old circularity came back, in a new shape.

Rules:
  - MISA (1 file) and Bkav (1 file) are the only multi-template evidence in the
    corpus, so they are pinned to TEST. Nothing is developed against them.
  - FAST (9 files) splits 6 dev / 3 test, keeping both seller identities and
    both buyer styles (household with a 12-digit MST, and company) on each side.
  - Membership is by filename, fixed here, and must not grow to fit a result.

Usage:
    from eval.dataset_split import split_of, DEV, TEST
"""
from __future__ import annotations

DEV = (
    "KH1166153 (31-07-2025).pdf",
    "KH1166225 (15-10-2025).pdf",
    "KH3902 (03-01-2026).pdf",
    "THU HIỀN (2).pdf",
    "THU HIỀN TB.pdf",
    "TÂN HIỀN.pdf",
)

TEST = (
    "KH1166229 (16-10-2025).pdf",
    "KH623197 (16-04-2026) (1).pdf",
    "THU HIỀN (7).pdf",
    "1C26TAD_00000032_034175023893.pdf",
    "C26TAA-00000055-MOZ1BASTXOD-DPH.pdf",
)


def split_of(name: str) -> str:
    """'dev', 'test', or 'unassigned' for a file not in the split."""
    if name in DEV:
        return "dev"
    if name in TEST:
        return "test"
    return "unassigned"


def filter_names(names, split):
    """Keep the names belonging to split ('dev' | 'test' | 'all')."""
    if split == "all":
        return list(names)
    return [n for n in names if split_of(n) == split]

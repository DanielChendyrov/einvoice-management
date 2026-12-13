# -*- coding: utf-8 -*-
"""Rebuild the ground-truth labels from each PDF's text layer.

Why
---
eval/textlayer_truth.py extracts the printed values from the PDF text layer and
self-checks them arithmetically (subtotal + VAT == declared total, 11/11 pass).
The .label.json files were seeded from the OCR pipeline's own output, so 8 of
the 11 reproduced the pipeline's answer - including crossed buyer/seller tax
codes - which made eval_harness score the pipeline against itself.

This script replaces label values with text-layer values under three rules that
protect work the text layer cannot reproduce:

1. Only keys already present in ground_truth are touched. No key is added or
   removed, so the scored field set is unchanged and results stay comparable.
2. Lists are never touched. chi_tiet_hang_hoa (line items) is hand-entered and
   is NOT mapped by the text layer, while eval_harness scores
   chi_tiet_hang_hoa.count - copying it across would destroy real ground truth.
3. A missing text-layer value never clears an existing label value. "The mapper
   did not find it" is not the same claim as "it is blank on the page".
4. The one exception is a label value that IS a TT78 caption ("Nguoi ban hang",
   "ten don vi", ...). validators.py already fails the pipeline for emitting such
   a value, so the ground truth must not assert one either: where the text layer
   found nothing for that field, a caption value is cleared to null.

Every label file is copied to an archive directory before anything is written,
and the run aborts if that archive already exists, so an earlier archive can
never be overwritten.

Usage:
    python -m eval.relabel_from_textlayer samples/real_invoices          # dry run
    python -m eval.relabel_from_textlayer samples/real_invoices --apply
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from validators import _CAPTION_VALUES, _normalise_vn

ARCHIVE = "_archive_handlabels_2026-12-13"


def merge(tl, lab, prefix="", changes=None, kept=None):
    """Copy text-layer values into lab in place. Returns (changes, kept)."""
    if changes is None:
        changes = []
    if kept is None:
        kept = []
    for key, lv in lab.items():
        if key not in tl:
            continue
        tv = tl[key]
        path = prefix + key
        if isinstance(lv, dict) and isinstance(tv, dict):
            merge(tv, lv, path + ".", changes, kept)
            continue
        if isinstance(lv, list) or isinstance(tv, list):
            continue
        if tv is None or (isinstance(tv, str) and not tv.strip()):
            if lv not in (None, "", []):
                if isinstance(lv, str) and _normalise_vn(lv) in _CAPTION_VALUES:
                    # A caption is not data: validators.py fails the pipeline for
                    # emitting one, so the ground truth must not assert one.
                    changes.append((path, lv, None))
                    lab[key] = None
                else:
                    kept.append((path, lv))
            continue
        if path == "thue_suat":
            try:
                tv = float(tv)
            except (TypeError, ValueError):
                pass
        if str(lv) == str(tv):
            continue
        changes.append((path, lv, tv))
        lab[key] = tv
    return changes, kept


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--apply", action="store_true",
                    help="actually write labels; default is a dry run")
    ap.add_argument("--archive", default=ARCHIVE,
                    help="archive directory name inside the target folder")
    args = ap.parse_args()

    root = Path(args.target)
    pdfs = sorted(root.glob("*.pdf"))
    if not pdfs:
        print("no PDFs at " + str(root))
        return 2

    pairs = []
    for p in pdfs:
        tj = p.with_suffix(p.suffix + ".textlayer.json")
        lj = p.with_suffix(p.suffix + ".label.json")
        if not tj.exists():
            print("missing text layer for " + p.name + " - run eval.textlayer_truth first")
            return 2
        if not lj.exists():
            print("missing label for " + p.name)
            return 2
        pairs.append((p, tj, lj))

    arch = root / args.archive
    if args.apply and arch.exists() and any(arch.iterdir()):
        print("refusing to run: archive already populated at " + str(arch))
        return 3

    plan = []
    total = 0
    for p, tj, lj in pairs:
        tl = json.loads(tj.read_text(encoding="utf-8"))
        full = json.loads(lj.read_text(encoding="utf-8"))
        changes, kept = merge(tl, full["ground_truth"])
        total += len(changes)
        plan.append((p, lj, full, changes, kept))
        print("%-44s %2d change(s)  tmpl=%s" % (
            p.name[:44], len(changes), tl.get("_meta", {}).get("template", "?")))
        for path, old, new in changes:
            print("   %-24s %r -> %r" % (path, str(old)[:32], str(new)[:32]))
        for path, val in kept:
            print("   kept %-19s %r  (text layer found nothing)" % (path, str(val)[:30]))

    print("\ntotal: %d change(s) across %d files" % (total, len(pairs)))
    if not args.apply:
        print("dry run - nothing written. Re-run with --apply to write.")
        return 0

    arch.mkdir(parents=True, exist_ok=True)
    for p, lj, full, changes, kept in plan:
        shutil.copy2(lj, arch / lj.name)

    for p, lj, full, changes, kept in plan:
        lj.write_text(json.dumps(full, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    print("archived %d original labels to %s" % (len(plan), arch.name))
    print("wrote %d labels" % len(plan))

    lines = ["# Label regeneration from the PDF text layer", "",
             "Source: each PDF's embedded text layer (eval/textlayer_truth.py).",
             "Originals archived beside this file.", "",
             "Rules: only existing ground_truth keys are touched; lists",
             "(chi_tiet_hang_hoa) are preserved verbatim; a missing text-layer",
             "value never clears an existing label value.", ""]
    for p, lj, full, changes, kept in plan:
        lines.append("## " + p.name)
        lines.append("")
        if not changes:
            lines.append("- no change (label already matched the text layer)")
        for path, old, new in changes:
            lines.append("- %s: %r -> %r" % (path, old, new))
        for path, val in kept:
            lines.append("- kept %s = %r (text layer found nothing)" % (path, val))
        lines.append("")
    (arch / "RELABEL_DIFF.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("wrote " + arch.name + "/RELABEL_DIFF.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())

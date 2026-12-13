# -*- coding: utf-8 -*-
"""Re-run the full pipeline over a folder and rewrite the .predicted.json files.

Why this exists
---------------
eval/eval_harness.py scores whatever is stored in .predicted.json. Those files
were produced by an earlier run of the pipeline, so changing the extractor
leaves them stale and the harness keeps reporting the old behaviour.

This script re-runs the real pipeline (OCR included) so the stored predictions
match the current code. It archives the previous files first and refuses to run
if that archive already exists.

    python -m eval.reextract samples/real_invoices --split dev
    python -m eval.reextract samples/real_invoices --split dev --apply

One file takes roughly 45 s on this machine, so 11 files is about 8 minutes.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ARCHIVE = "_archive_pred_2026-12-13"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--split", default="all", choices=("all", "dev", "test"))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--archive", default=ARCHIVE)
    ap.add_argument("--limit", type=int, default=0, help="only the first N files")
    ap.add_argument("--replay", action="store_true",
                    help="recompute data from the stored text_samples instead of "
                         "re-running OCR. Use when only the extractor changed: the "
                         "OCR text was verified identical across runs.")
    args = ap.parse_args()

    from eval.dataset_split import split_of

    root = Path(args.folder)
    pdfs = [p for p in sorted(root.glob("*.pdf")) if split_of(p.name) == args.split
            or args.split == "all"]
    pdfs = [p for p in pdfs if p.with_suffix(p.suffix + ".predicted.json").exists()]
    if args.limit:
        pdfs = pdfs[: args.limit]
    if not pdfs:
        print("nothing to do")
        return 2

    arch = root / args.archive
    if args.apply and not args.replay and arch.exists() and any(arch.iterdir()):
        print("refusing: archive already populated at " + str(arch))
        return 3

    print("split=%s  files=%d" % (args.split, len(pdfs)))
    if not args.apply:
        for p in pdfs:
            print("  would re-run: %s" % p.name)
        print("dry run - add --apply to write.")
        return 0

    FIELDS = ("thue_suat", "tien_thue_gtgt", "tong_tien_thanh_toan",
              "so_tien_bang_chu")

    if args.replay:
        from collections import namedtuple
        from extractors import schema_extractor as S
        from validators import validate
        Line = namedtuple("Line", "text bbox")
        for p in pdfs:
            out = p.with_suffix(p.suffix + ".predicted.json")
            payload = json.loads(out.read_text(encoding="utf-8"))
            raw = json.loads(payload.get("raw_response") or "{}")
            lines = [Line(t["text"], tuple(t["bbox"])) for t in raw["text_samples"]]
            data = S.extract(lines, [], raw.get("column_boundaries") or None)
            payload["data"] = data.model_dump(mode="json")
            raw["validation"] = validate(data).to_dict()
            payload["raw_response"] = json.dumps(raw, ensure_ascii=False)
            out.write_text(json.dumps(payload, indent=2, ensure_ascii=False),
                           encoding="utf-8")
            d = payload["data"]
            print("%-40s %s" % (p.name[:40], " ".join(
                "%s=%s" % (f[:6], d.get(f)) for f in FIELDS)))
        print("replayed %d files from stored text_samples" % len(pdfs))
        return 0

    from pipeline import InvoiceOcrPipeline

    arch.mkdir(parents=True, exist_ok=True)
    for p in pdfs:
        shutil.copy2(p.with_suffix(p.suffix + ".predicted.json"),
                     arch / (p.name + ".predicted.json"))

    pipe = InvoiceOcrPipeline()
    FIELDS = ("thue_suat", "tien_thue_gtgt", "tong_tien_thanh_toan",
              "so_tien_bang_chu")
    for p in pdfs:
        t0 = time.time()
        result = pipe.run(p)
        payload = result.model_dump(mode="json")
        out = p.with_suffix(p.suffix + ".predicted.json")
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False),
                       encoding="utf-8")
        data = payload.get("data") or {}
        raw = json.loads(payload.get("raw_response") or "{}")
        print("%-40s %5.1fs  ntab=%s  %s" % (
            p.name[:40], time.time() - t0, raw.get("n_tables"),
            " ".join("%s=%s" % (f[:6], data.get(f)) for f in FIELDS)))
    print("archived previous predictions to " + arch.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())

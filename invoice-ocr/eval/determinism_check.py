"""Reproducibility and region-gating check for the schema extractor.

Replays extractors.schema_extractor over the OCR text lines that each
samples/real_invoices/*.predicted.json already recorded in its raw_response,
under several input permutations, and reports:

  stability  - fields whose value changes when ONLY the order of the input
               lines changes. PaddleOCR returns detections in network order,
               so before the geometric-index fix the same invoice could
               resolve a field differently between two runs. A correct
               extractor reports zero unstable fields.
  agreement  - extracted values vs .label.json ground truth, in two views:
               lenient (accent-folded) and exact (diacritics preserved). The
               labels now come from the PDF text layer, not from the pipeline's
               own output, so this is a real accuracy number. Both comparators
               are imported from eval.eval_harness, so this script and the
               harness can never disagree about the same field again.

No OCR, no torch, no Paddle: this is JSON in, JSON out, so it is safe to run
on a laptop.

    python -m eval.determinism_check samples/real_invoices
    python -m eval.determinism_check samples/real_invoices --strict
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import sys
from collections import namedtuple

from eval.eval_harness import _exact_field, _normalise_field

Line = namedtuple("Line", "text bbox")

FIELDS = [
    "ky_hieu_hoa_don", "so_hoa_don", "ngay_lap", "hinh_thuc_thanh_toan",
    "nguoi_ban.ten", "nguoi_ban.ma_so_thue", "nguoi_ban.dia_chi",
    "nguoi_mua.ten", "nguoi_mua.ma_so_thue", "nguoi_mua.dia_chi",
    "nguoi_mua.ten_nguoi_mua",
    "tong_tien_chua_thue", "thue_suat", "tien_thue_gtgt",
    "tong_tien_thanh_toan", "so_tien_bang_chu",
]


def flatten(obj, prefix=""):
    out = {}
    if isinstance(obj, dict):
        for key, value in obj.items():
            out.update(flatten(value, prefix + "." + key if prefix else key))
    else:
        out[prefix] = obj
    return out


def run_extractor(lines, diagnostics=None):
    from extractors.schema_extractor import extract

    data = extract(lines, [], diagnostics=diagnostics)
    if hasattr(data, "model_dump"):
        return flatten(data.model_dump(mode="json"))
    return flatten(data.dict())


def permutations(lines, seeds=(0, 1, 2)):
    ordered = sorted(lines, key=lambda ln: (ln.bbox[1], ln.bbox[0]))
    out = {"geometric": ordered, "reversed": list(reversed(ordered))}
    for seed in seeds:
        shuffled = list(ordered)
        random.Random(seed).shuffle(shuffled)
        out["shuffle" + str(seed)] = shuffled
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--strict", action="store_true",
                    help="exit non-zero when any field is order-dependent")
    args = ap.parse_args(argv)

    pattern = os.path.join(args.folder, "*.predicted.json")
    files = sorted(glob.glob(pattern))
    if not files:
        print("no *.predicted.json under " + args.folder, file=sys.stderr)
        return 2

    unstable_total = 0
    unstable_any = False
    # per field: [lenient hits, exact hits, scored cases]
    agree = {f: [0, 0, 0] for f in FIELDS}
    fallback_total = 0

    print("Order-stability (input order must not change any field)")
    print("  " + "invoice".ljust(38) + "unstable".rjust(9) + "  fields")
    for path in files:
        name = os.path.basename(path).replace(".predicted.json", "")
        payload = json.load(open(path, encoding="utf-8"))
        raw = json.loads(payload.get("raw_response") or "{}")
        samples = raw.get("text_samples") or []
        if not samples:
            print("  " + name[:38].ljust(38) + "     (no text_samples, skipped)")
            continue
        lines = [Line(t["text"], tuple(t["bbox"])) for t in samples]

        diag = {}
        results = {}
        for order_name, ordered_lines in permutations(lines).items():
            run_diag = {}
            results[order_name] = run_extractor(ordered_lines, run_diag)
            if order_name == "geometric":
                diag = run_diag
        unstable = [
            f for f in FIELDS
            if len({json.dumps(results[o].get(f), ensure_ascii=False, sort_keys=True)
                    for o in results}) > 1
        ]
        unstable_total += len(unstable)
        if unstable:
            unstable_any = True
        fallback_total += len(diag.get("region_fallback_fields") or [])

        print("  " + name[:38].ljust(38) + str(len(unstable)).rjust(9)
              + "  " + (", ".join(unstable) if unstable else "-"))

        label_path = path.replace(".predicted.json", ".label.json")
        if os.path.exists(label_path):
            truth = flatten(json.load(open(label_path, encoding="utf-8")).get("ground_truth", {}))
            for field in FIELDS:
                expected = truth.get(field)
                if _normalise_field(field, expected) is None:
                    continue
                got = results["geometric"].get(field)
                agree[field][2] += 1
                if _normalise_field(field, got) == _normalise_field(field, expected):
                    agree[field][0] += 1
                if _exact_field(field, got) == _exact_field(field, expected):
                    agree[field][1] += 1

    print()
    print("Totals")
    print("  order-dependent fields : " + str(unstable_total))
    print("  region-gate fallbacks  : " + str(fallback_total))
    print()
    print("Agreement with label files (labels come from the PDF text layer now,")
    print("so this is a real accuracy number, not the circular one it used to be)")
    print("  " + "field".ljust(30) + "lenient".rjust(10) + "exact".rjust(10)
          + "   lenient  exact")
    hits = exact_hits = total = 0
    for field in FIELDS:
        got, ex, seen = agree[field]
        if not seen:
            continue
        hits += got
        exact_hits += ex
        total += seen
        print("  " + field.ljust(30)
              + (str(got) + "/" + str(seen)).rjust(10)
              + (str(ex) + "/" + str(seen)).rjust(10)
              + "   " + str(round(100.0 * got / seen, 1)).rjust(6) + "%"
              + " " + str(round(100.0 * ex / seen, 1)).rjust(6) + "%")
    if total:
        print("  " + "TOTAL".ljust(30)
              + (str(hits) + "/" + str(total)).rjust(10)
              + (str(exact_hits) + "/" + str(total)).rjust(10)
              + "   " + str(round(100.0 * hits / total, 1)).rjust(6) + "%"
              + " " + str(round(100.0 * exact_hits / total, 1)).rjust(6) + "%")

    if args.strict and unstable_total:
        print()
        print("FAIL: " + str(unstable_total) + " field(s) depend on input order")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

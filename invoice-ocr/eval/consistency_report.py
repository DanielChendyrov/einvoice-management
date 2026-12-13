# -*- coding: utf-8 -*-
"""Measure the validators as an error detector, next to label accuracy.

Why this exists
---------------
The 11 labelled invoices give one number: field accuracy against labels. That
number cannot say whether the pipeline KNOWS when it is wrong, which is what a
downstream accounting system needs before trusting a document.

The validators are a second, label-free opinion: MST checksums, totals
arithmetic, party distinctness, caption-in-field detection, amounts in words.
This script puts the two side by side and scores each check as a binary
detector:

    fired  and the fields it covers are wrong  -> true positive
    fired  and those fields match the label    -> false positive
    silent and those fields are wrong          -> false negative
    silent and those fields match              -> true negative

Ground truth is the label file, using the harness's own field-aware
comparators (imported, not re-implemented, so the two reports cannot disagree).

Four honest caveats this script is built to expose:

  1. A check only speaks about the fields it inspects. Scoring a header check
     against a totals error would be a category error, so every check carries
     an explicit field scope below.
  2. Checks that were SKIPPED (partial extraction) return passed=True with a
     parenthesised message. Counting those as true negatives would inflate
     precision, so they are counted in their own column and excluded from the
     TP/FP/FN/TN grid.
  3. Two checks are NOT judgeable by label agreement at all: party:distinct
     detects duplication (both parties identical), which label agreement does
     not measure, and line_items:qty_price inspects qty x price while the
     harness scores only chi_tiet_hang_hoa.count.
  4. Some firings are not extraction errors. totals:vat_rate can fire because
     the DOCUMENT's own numbers do not reconcile (KH1166229: subtotal and VAT
     both match the label, yet subtotal x 5% != VAT). Read the messages.

Validation is recomputed live from the stored extracted data, so the report
always reflects the current validators.py; divergence from the validation
stored in the prediction file is reported at the end.

Usage:
    python -m eval.consistency_report samples/real_invoices
    python -m eval.consistency_report samples/real_invoices --split dev
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eval.dataset_split import split_of                  # noqa: E402
from eval.eval_harness import (                          # noqa: E402
    ALL_FIELDS, _discover, _exact_field, _get, _normalise_field,
)
from schema import OcrInvoiceData                        # noqa: E402
from validators import validate                          # noqa: E402

# Field scope of each check: the ONLY fields whose label agreement can
# legitimately be used to mark that check right or wrong. None means the
# check's property is not measured by label agreement, so it is reported but
# never scored.
SCOPES = {
    "mst:seller": ["nguoi_ban.ma_so_thue"],
    "mst:buyer": ["nguoi_mua.ma_so_thue"],
    "totals:sum": [
        "tong_tien_chua_thue", "tien_thue_gtgt", "tong_tien_thanh_toan",
    ],
    "totals:vat_rate": [
        "thue_suat", "tien_thue_gtgt", "tong_tien_chua_thue",
    ],
    "header:so_hoa_don": ["so_hoa_don"],
    "party:distinct": None,
    "party:buyer_name": ["nguoi_mua.ten"],
    "field:not_caption": [
        "nguoi_ban.ten", "nguoi_ban.dia_chi", "nguoi_mua.ten",
        "nguoi_mua.dia_chi", "nguoi_mua.ten_nguoi_mua", "so_tien_bang_chu",
    ],
    "amount_in_words:match": ["so_tien_bang_chu", "tong_tien_thanh_toan"],
    "line_items:qty_price": None,
}

NOT_JUDGEABLE = {
    "party:distinct": "detects duplicated parties; label agreement cannot score it",
    "line_items:qty_price": "inspects qty x price; only chi_tiet_hang_hoa.count is scored",
}

CHECK_ORDER = [
    "mst:seller", "mst:buyer", "totals:sum", "totals:vat_rate",
    "header:so_hoa_don", "party:distinct", "party:buyer_name", "field:not_caption",
    "amount_in_words:match", "line_items:qty_price",
]


def _field_errors(pred: dict, truth: dict, *, exact: bool) -> set:
    """Paths whose value disagrees with the label (truth non-empty only)."""
    cmp_fn = _exact_field if exact else _normalise_field
    out = set()
    for path in ALL_FIELDS:
        t = cmp_fn(path, _get(truth, path))
        if t is None:
            continue
        if cmp_fn(path, _get(pred, path)) != t:
            out.add(path)
    return out


def _is_skipped(msg: str) -> bool:
    return (msg or "").strip().startswith("(")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--split", default="all", choices=("all", "dev", "test"))
    ap.add_argument("--max-errors-shown", type=int, default=3)
    args = ap.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    pairs = [
        p for p in _discover(Path(args.folder))
        if args.split == "all" or split_of(p.invoice.name) == args.split
    ]
    if not pairs:
        print("no labelled predictions found in " + str(args.folder))
        return 2

    print("Consistency scoreboard  [split=%s, files=%d]" % (args.split, len(pairs)))
    print("Validation recomputed live from stored data with the current validators.py.\n")

    rows = []
    fired_messages = []
    stored_mismatch = 0
    error_counts: dict[str, int] = {}
    stats = {}

    for pair in pairs:
        pred = pair.predicted_data or {}
        truth = pair.truth_data or {}
        err_len = _field_errors(pred, truth, exact=False)
        err_ex = _field_errors(pred, truth, exact=True)
        for f in err_len:
            error_counts[f] = error_counts.get(f, 0) + 1

        live = validate(OcrInvoiceData.model_validate(pred))

        try:
            stored = (json.loads(pair.predicted.get("raw_response") or "{}")
                      .get("validation") or {})
        except Exception:
            stored = {}
        stored_pairs = {(c.get("name"), bool(c.get("passed"))) for c in stored.get("checks") or []}
        if stored_pairs and stored_pairs != {(c.name, c.passed) for c in live.checks}:
            stored_mismatch += 1

        failed, skipped = [], []
        for chk in live.checks:
            st = stats.setdefault(
                chk.name, {"fired": 0, "tp": 0, "fp": 0, "fn": 0, "tn": 0,
                           "skipped": 0, "judgeable": SCOPES.get(chk.name) is not None}
            )
            if _is_skipped(chk.message):
                st["skipped"] += 1
                skipped.append(chk.name)
                continue
            if not chk.passed:
                st["fired"] += 1
                failed.append(chk.name)
                fired_messages.append((pair.invoice.name, chk.name, chk.message))
            scope = SCOPES.get(chk.name)
            if scope is None:
                continue
            in_scope = {f for f in scope if f in err_len}
            if chk.passed and not in_scope:
                st["tn"] += 1
            elif chk.passed and in_scope:
                st["fn"] += 1
            elif not chk.passed and in_scope:
                st["tp"] += 1
            else:
                st["fp"] += 1

        rows.append((pair.invoice.name, err_len, err_ex, failed, skipped,
                     live.confidence))

    # 1) Per-file dashboard.
    print("1) Per file: label agreement vs validator verdict")
    print("   %-40s %5s %5s %-30s %6s" % ("file", "len.e", "ex.e", "failed checks", "conf"))
    for name, err_len, err_ex, failed, skipped, conf in rows:
        print("   %-40s %5d %5d %-30s %6.3f" % (
            name[:40], len(err_len), len(err_ex),
            (",".join(failed) if failed else "-")[:30], conf))
        detail = []
        if err_len:
            shown = sorted(err_len)[: args.max_errors_shown]
            more = len(err_len) - len(shown)
            detail.append("wrong: " + ", ".join(shown) + (" (+%d)" % more if more else ""))
        if skipped:
            detail.append("skipped: " + ", ".join(skipped))
        if detail:
            print("   %-40s %5s %5s %s" % ("", "", "", " | ".join(detail)))

    # 2) Per-check detector table.
    print("\n2) Per check: is it a usable error detector?")
    print("   %-24s %6s %4s %4s %4s %4s %7s %9s %7s" % (
        "check", "fired", "TP", "FP", "FN", "TN", "skipped", "precis.", "recall"))
    for name in CHECK_ORDER:
        st = stats.get(name)
        if st is None:
            continue
        if not st["judgeable"]:
            print("   %-24s %6d %4s %4s %4s %4s %7d %9s %7s" % (
                name, st["fired"], "-", "-", "-", "-", st["skipped"], "n/a", "n/a"))
            continue
        tp, fp, fn, tn = st["tp"], st["fp"], st["fn"], st["tn"]
        prec = ("%.2f" % (tp / (tp + fp))) if (tp + fp) else "n/a"
        rec = ("%.2f" % (tp / (tp + fn))) if (tp + fn) else "n/a"
        print("   %-24s %6d %4d %4d %4d %4d %7d %9s %7s" % (
            name, st["fired"], tp, fp, fn, tn, st["skipped"], prec, rec))

    print("\n   Scored against each check's own field scope, lenient view.")
    print("   Recall is measured against EVERY in-scope label error, including")
    print("   ones the check is not designed to see (a merely misspelt buyer name")
    print("   is in field:not_caption's scope but only a caption value fires it),")
    print("   so precision is the number to read; recall is a floor.")
    for name, why in NOT_JUDGEABLE.items():
        print("   n/a: %s - %s" % (name, why))

    # 3) Errors no check can see.
    #
    # Being inside a check's scope is not the same as being detectable: a
    # misspelt buyer name is in field:not_caption's scope, but that check only
    # fires when the value IS a caption. So count, per field, how many of its
    # wrong instances sat in a file where some check fired at all.
    silent_files = {name for name, _l, _e, failed, _s, _c in rows if not failed}
    detected = {}
    unrun = {}
    for name, err_len, _e, failed, skipped, _c in rows:
        fired = set(failed)
        skipped_set = set(skipped)
        for f in err_len:
            # A field counts as caught ONLY if a check that actually inspects
            # it fired. Crediting a file because some unrelated check fired
            # would let an address error ride on a buyer-name firing.
            inspectors = [c for c, scope in SCOPES.items() if scope and f in scope]
            hit = any(c in fired for c in inspectors)
            detected.setdefault(f, [0, 0])
            detected[f][0] += 1
            if hit:
                detected[f][1] += 1
            elif inspectors and all(c in skipped_set for c in inspectors):
                # The check never ran (missing input), so it was silent by
                # construction rather than because it failed to detect.
                unrun.setdefault(f, 0)
                unrun[f] += 1

    print("\n3) Where the label errors are, and whether a check that covers")
    print("   the field actually fired")
    print("   %-30s %8s %10s" % ("field wrong", "files", "caught"))
    for field in sorted(error_counts, key=lambda f: -error_counts[f]):
        wrong, caught = detected.get(field, [error_counts[field], 0])
        if caught:
            note = ""
        elif unrun.get(field):
            note = "   <- check skipped (missing input), not a detection miss"
        else:
            note = "   <- nobody notices"
        print("   %-30s %8d %10d%s" % (field, wrong, caught, note))
    total_wrong = sum(v[0] for v in detected.values())
    total_caught = sum(v[1] for v in detected.values())
    print("   %-30s %8d %10d" % ("TOTAL wrong-field instances", total_wrong, total_caught))
    print("   (files with a wrong field: %d; of those, silent files: %d)"
          % (len(rows), len(silent_files)))
    print("   Files with any wrong field: %d/%d. Files where any check fired: %d/%d."
          % (len(rows), len(rows), len(rows) - len(silent_files), len(rows)))

    # 4) The evidence itself.
    if fired_messages:
        print("\n4) Every firing, with its message")
        for fname, check, msg in fired_messages:
            print("   %-36s %-22s %s" % (fname[:36], check, msg[:104]))
    else:
        print("\n4) No check fired on this selection.")

    if stored_mismatch:
        print("\n   NOTE: %d file(s) whose stored validation differs from a live"
              " re-run." % stored_mismatch)
    return 0


if __name__ == "__main__":
    sys.exit(main())

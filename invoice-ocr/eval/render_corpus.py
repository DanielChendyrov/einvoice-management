# -*- coding: utf-8 -*-
"""Synthetic render corpus built from the 295 company XMLs.

The company's HDDT detail view turns a stored TT78 XML into HTML with
Xslt/InvoiceND70/invoice.xslt. This tool reproduces the same transform and
exports each result to PDF, so every XML becomes a page image at the layout the
company's own system displays.

This is a SEPARATE evaluation arm. It is not part of the 11-file real corpus and
must never be merged into its numbers.

What the arm can support: 295 documents with genuine variety in field content
(line-item counts 1-20, mixed tax rates, note rows, 15 provider codes).

What it does NOT support: layout variety. All 295 renders come from one
template, the company's InvoiceND70 stylesheet, so per-provider LAYOUT claims
are impossible from this arm. Measured on a six-file sample, the pipeline scores
56.2% lenient / 50.0% exact here against 98.3% / 91.6% on the real corpus --
the renders carry larger text, so this is a structural generalisation gap, not
a legibility problem. See SESSION_STATE.md, "Validation sample".

What it cannot support: any claim about scans, photos, skew, shadows or
compression. Every page is a clean digital render of the very XML that supplies
the ground truth, so recognition difficulty is understated by construction.

Ground truth is attached by joining MANIFEST.json (its 'file' key, relative to
data/hddt_xml) with TRUTH.jsonl (_meta.file basename + _store). The 'plan'
command verifies the join: 295 matched, no duplicate basenames, no duplicate MD5.

Subcommands:

    python -m eval.render_corpus plan
    python -m eval.render_corpus labels
    python -m eval.render_corpus report
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

# Repo root on sys.path so eval.dataset_split imports when run as a module.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.dataset_split import split_of  # noqa: E402

CORPUS_ROOT = Path("data/hddt_xml")
OUT_ROOT = Path("data/hddt_render")
PLAN_NAME = "RENDER_PLAN.json"
REPORT_NAME = "RENDER_REPORT.json"

# Label used for every record in this arm. eval_harness groups per-provider
# tables by this string, so one label keeps the arm in a single bucket while
# _source.provider_mst keeps the real provider visible.
ARM_PROVIDER = "rendered"

_README = (
    "Synthetic render arm: each PDF is a digitised render of its source XML, so "
    "the ground truth is that XML and not an independently verified document. "
    "Never merge these scores with the real-PDF corpus."
)


def _load_manifest(corpus: Path) -> list[dict]:
    return json.loads((corpus / "MANIFEST.json").read_text(encoding="utf-8"))


def _load_truth(corpus: Path) -> list[dict]:
    raw = (corpus / "TRUTH.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def _store_of(rel: PurePosixPath) -> str:
    return rel.parts[0] if len(rel.parts) > 1 else ""


def build_plan(corpus: Path, out: Path) -> dict:
    """Join MANIFEST to TRUTH 1:1 and describe every render to be produced."""
    manifest = _load_manifest(corpus)
    truth = _load_truth(corpus)

    tkey: dict[tuple[str, str], int] = {}
    for idx, rec in enumerate(truth):
        key = (rec.get("_store") or "", (rec.get("_meta") or {}).get("file") or "")
        tkey[key] = idx

    entries: list[dict] = []
    problems: list[dict] = []
    md5_seen: dict[str, str] = {}
    keys_seen: Counter = Counter()

    for m in manifest:
        rel = PurePosixPath(m["file"])
        key = (_store_of(rel), rel.name)
        keys_seen[key] += 1

        idx = tkey.get(key)
        if idx is None:
            problems.append({"xml": str(rel), "reason": "no matching TRUTH record"})
            continue
        if not (corpus / rel).exists():
            problems.append({"xml": str(rel), "reason": "XML file missing on disk"})
            continue

        md5 = (m.get("md5") or "").lower()
        if md5 and md5 in md5_seen:
            problems.append({
                "xml": str(rel),
                "reason": "duplicate md5 of " + md5_seen[md5],
            })
        elif md5:
            md5_seen[md5] = str(rel)

        pdf_rel = rel.with_suffix(".pdf")
        entries.append({
            "xml": str(rel),
            "store": _store_of(rel),
            "pdf": str(pdf_rel),
            "truth_index": idx,
            "invoice_id": m.get("invoice_id"),
            "khhdon": m.get("khhdon"),
            "shdon": m.get("shdon"),
            "provider_mst": m.get("provider_mst"),
            "placeholder_seller": bool(m.get("placeholder_seller")),
            "md5": md5,
            "bytes": m.get("bytes"),
            # Every rendered filename is new, so split_of() returns
            # "unassigned" and the fixed dev/test split cannot leak into here.
            "split": split_of(pdf_rel.name),
        })

    entries.sort(key=lambda e: (e["store"], e["xml"]))

    dup_keys = [s + "/" + n for (s, n), c in keys_seen.items() if c > 1]
    audit = {
        "manifest_records": len(manifest),
        "truth_records": len(truth),
        "matched": len(entries),
        "problems": problems,
        "duplicate_manifest_keys": dup_keys,
        "duplicate_md5": sum(1 for p in problems if p["reason"].startswith("duplicate md5")),
        "unmatched_truth_keys": sum(1 for k in tkey if k not in keys_seen),
        "per_store": dict(Counter(e["store"] for e in entries)),
        "assigned_to_fixed_split": sum(1 for e in entries if e["split"] != "unassigned"),
    }

    return {
        "_README": _README,
        "arm": ARM_PROVIDER,
        "corpus_root": str(corpus),
        "out_root": str(out),
        "n_entries": len(entries),
        "audit": audit,
        "entries": entries,
    }


def _truth_payload(rec: dict, entry: dict) -> dict:
    """Label file in the shape eval_harness._discover() expects."""
    ground = {k: v for k, v in rec.items() if not k.startswith("_")}
    return {
        "_README": (
            "Ground truth is the source XML, not a human-verified scan. "
            "This arm's provider label is 'rendered'."
        ),
        "_source": {
            "arm": ARM_PROVIDER,
            "xml": entry["xml"],
            "store": entry["store"],
            "invoice_id": entry["invoice_id"],
            "provider_mst": entry["provider_mst"],
            "placeholder_seller": entry["placeholder_seller"],
            "md5": entry["md5"],
            "fixed_split": entry["split"],
            "qr_payload": rec.get("ma_tra_cuu"),
        },
        "ground_truth_provider": ARM_PROVIDER,
        "ground_truth": ground,
    }


def cmd_plan(args: argparse.Namespace) -> int:
    corpus, out = Path(args.corpus), Path(args.out)
    plan = build_plan(corpus, out)
    out.mkdir(parents=True, exist_ok=True)
    target = out / PLAN_NAME
    target.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")

    a = plan["audit"]
    print("manifest %d  truth %d  matched %d" % (
        a["manifest_records"], a["truth_records"], a["matched"]))
    print("unmatched truth keys : %d" % a["unmatched_truth_keys"])
    print("duplicate keys       : %s" % (a["duplicate_manifest_keys"] or "none"))
    print("problems             : %d" % len(a["problems"]))
    for p in a["problems"][:10]:
        print("  ! %s: %s" % (p["xml"], p["reason"]))
    print("per store            : %s" % a["per_store"])
    print("in fixed dev/test    : %d" % a["assigned_to_fixed_split"])
    print("-> %s" % target)
    return 0 if not a["problems"] else 1


def cmd_labels(args: argparse.Namespace) -> int:
    corpus, out = Path(args.corpus), Path(args.out)
    plan_path = out / PLAN_NAME
    if not plan_path.exists():
        print("missing %s; run 'plan' first" % plan_path, file=sys.stderr)
        return 2
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    truth = _load_truth(corpus)

    written = 0
    for entry in plan["entries"]:
        rec = truth[entry["truth_index"]]
        pdf = out / entry["pdf"]
        pdf.parent.mkdir(parents=True, exist_ok=True)
        label_path = pdf.with_suffix(pdf.suffix + ".label.json")
        label_path.write_text(
            json.dumps(_truth_payload(rec, entry), ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        written += 1

    print("wrote %d label files under %s" % (written, out))
    return 0


def _page_texts(pdf_path: Path) -> list[str]:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        return [doc[i].get_textpage().get_text_range() for i in range(len(doc))]
    finally:
        doc.close()


# Diacritic-sensitive probes. A correctly encoded render carries these; a
# mojibake render shows the two-byte Latin-1 reading of the same UTF-8.
_VN_CHARS = set(
    "ăâđêôơưàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ"
)
_MOJIBAKE = ("Ã", "áº", "á»", "Ä‘", "Æ°")


# Folded text of the last row label in the totals matrix. Present exactly once
# per page that carries the totals block.
TOTALS_MARKER = _fold_marker = "tong tien thanh toan bang chu"

TEXT_PROBES = (
    "ky_hieu_hoa_don", "ngay_lap", "hinh_thuc_thanh_toan", "so_tien_bang_chu",
    "nguoi_ban.ten", "nguoi_ban.dia_chi", "nguoi_mua.ten", "nguoi_mua.dia_chi",
)
# field -> minimum digits before the probe is trusted. Tax IDs need a high
# floor because a 3-digit fragment of one matches almost anything.
NUM_PROBES = (
    ("so_hoa_don", 3),
    ("tong_tien_chua_thue", 3),
    ("tien_thue_gtgt", 3),
    ("tong_tien_thanh_toan", 3),
    ("nguoi_ban.ma_so_thue", 8),
    ("nguoi_mua.ma_so_thue", 8),
)


def _fold(text: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFD", text)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " ".join(s.lower().split())


def _probe_values(rec: dict) -> list[tuple[str, str, str]]:
    """(field, kind, needle) for every scored field that carries a value."""

    def get(path: str):
        cur = rec
        for part in path.split("."):
            if not isinstance(cur, dict):
                return None
            cur = cur.get(part)
        return cur

    probes: list[tuple[str, str, str]] = []
    for field in TEXT_PROBES:
        value = get(field)
        if isinstance(value, str) and len(value.strip()) >= 5:
            probes.append((field, "text", _fold(value)))
    for field, min_digits in NUM_PROBES:
        value = get(field)
        if value is None:
            continue
        digits = "".join(ch for ch in str(value) if ch.isdigit())
        if len(digits) >= min_digits:
            probes.append((field, "num", digits))
    return probes


def _find_on(text: str, folded: str, probes) -> list[str]:
    digits = "".join(ch for ch in text if ch.isdigit())
    hits = []
    for field, kind, needle in probes:
        hay = folded if kind == "text" else digits
        if needle in hay:
            hits.append(field)
    return hits


def cmd_report(args: argparse.Namespace) -> int:
    out = Path(args.out)
    plan_path = out / PLAN_NAME
    if not plan_path.exists():
        print("missing %s; run 'plan' first" % plan_path, file=sys.stderr)
        return 2
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    truth = _load_truth(Path(args.corpus))

    present, missing, bad_encoding, with_nan = 0, [], [], []
    scored_on_later_page: list[dict] = []
    totals_on_page1: list[str] = []
    totals_on_page2: list[str] = []
    totals_marker_missing: list[str] = []
    pages: Counter = Counter()
    per_store_pages: dict[str, Counter] = defaultdict(Counter)
    per_provider_pages: dict[str, Counter] = defaultdict(Counter)
    errors: list[dict] = []
    one_page, multi_page = [], []

    for entry in plan["entries"]:
        pdf = out / entry["pdf"]
        if not pdf.exists() or pdf.stat().st_size == 0:
            missing.append(entry["pdf"])
            continue
        present += 1
        try:
            texts = _page_texts(pdf)
        except Exception as exc:  # noqa: BLE001 - report, never repair
            errors.append({"pdf": entry["pdf"], "error": type(exc).__name__ + ": " + str(exc)})
            continue

        n = len(texts)
        pages[n] += 1
        per_store_pages[entry["store"]][n] += 1
        per_provider_pages[str(entry["provider_mst"])][n] += 1
        (one_page if n == 1 else multi_page).append(entry["pdf"])

        joined = "".join(texts)
        # Pagination audit: the extraction pipeline reads page 1 only, so a
        # scored value that first appears on page 2 makes that invoice
        # unscoreable without extending the pipeline. Measure, do not assume.
        if n > 1:
            probes = _probe_values(truth[entry["truth_index"]])
            head_hits = _find_on("", _fold(texts[0]), probes)
            tail_and_head = _find_on("", _fold(joined), probes)
            late = [f for f in tail_and_head if f not in head_hits]
            if late:
                scored_on_later_page.append({
                    "pdf": entry["pdf"], "pages": n, "fields": late,
                })
            # Layout-level probe. The value probes above cannot see a totals
            # block that moved to page 2 when the same figures also appear in
            # the item table on page 1, so ask where the totals block itself
            # is: its last row label, folded, is a single unambiguous marker.
            if TOTALS_MARKER in _fold(texts[0]):
                totals_on_page1.append(entry["pdf"])
            elif any(TOTALS_MARKER in _fold(t) for t in texts[1:]):
                totals_on_page2.append(entry["pdf"])
            else:
                totals_marker_missing.append(entry["pdf"])
        if not any(ch in _VN_CHARS for ch in joined) or any(m in joined for m in _MOJIBAKE):
            bad_encoding.append({
                "pdf": entry["pdf"],
                "vn_chars": sum(1 for ch in joined if ch in _VN_CHARS),
                "mojibake_hits": sum(joined.count(m) for m in _MOJIBAKE),
            })
        if "NaN" in joined:
            with_nan.append(entry["pdf"])

    report = {
        "_README": _README,
        "entries_planned": plan["n_entries"],
        "rendered": present,
        "missing": len(missing),
        "unreadable": len(errors),
        "page_histogram": dict(sorted(pages.items())),
        "single_page": len(one_page),
        "multi_page": len(multi_page),
        "multi_page_without_scored_content": len(multi_page) - len(scored_on_later_page),
        "multi_page_with_scored_content": scored_on_later_page,
        "totals_block_on_page1": len(totals_on_page1),
        "scoreable_page1_list": totals_on_page1,
        "totals_block_on_page2": totals_on_page2,
        "totals_marker_missing": totals_marker_missing,
        "scoreable_page1": len(totals_on_page1),
        "late_field_counts": dict(
            Counter(f for s in scored_on_later_page for f in s["fields"]).most_common()
        ),
        "per_store_page_histogram": {k: dict(v) for k, v in per_store_pages.items()},
        "per_provider_page_histogram": {k: dict(v) for k, v in per_provider_pages.items()},
        "encoding_suspects": bad_encoding,
        "pdfs_with_NaN": with_nan,
        "errors": errors,
        "missing_list": missing[:50],
        "multi_page_list": multi_page[:50],
    }
    (out / REPORT_NAME).write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    print("rendered %d/%d  missing %d  unreadable %d" % (
        present, plan["n_entries"], len(missing), len(errors)))
    print("page histogram  : %s" % report["page_histogram"])
    print("single page     : %d" % len(one_page))
    print("multi page      : %d  (signature-only: %d, scored content: %d)" % (
        len(multi_page), len(multi_page) - len(scored_on_later_page),
        len(scored_on_later_page)))
    print("totals block    : page1 %d  page2 %d  marker-missing %d" % (
        len(totals_on_page1), len(totals_on_page2), len(totals_marker_missing)))
    print("scoreable as-is : %d of %d" % (len(totals_on_page1), plan["n_entries"]))
    print("late by field   : %s" % report["late_field_counts"])
    for s in scored_on_later_page[:5]:
        print("  > %s p%d late=%s" % (s["pdf"], s["pages"], ",".join(s["fields"])))
    print("encoding suspect: %d" % len(bad_encoding))
    for b in bad_encoding[:5]:
        print("  ! %s  vn=%d mojibake=%d" % (b["pdf"], b["vn_chars"], b["mojibake_hits"]))
    print("PDFs with 'NaN' : %d" % len(with_nan))
    for x in with_nan[:5]:
        print("  . %s" % x)
    print("-> %s" % (out / REPORT_NAME))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("plan", "labels", "report"))
    p.add_argument("--corpus", default=str(CORPUS_ROOT))
    p.add_argument("--out", default=str(OUT_ROOT))
    args = p.parse_args(argv)
    return {"plan": cmd_plan, "labels": cmd_labels, "report": cmd_report}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())

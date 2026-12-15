"""
Evaluation harness for the provider-aware KIE pipeline.

Reads paired <basename>.predicted.json and <basename>.label.json files from
a folder of real invoices, and computes:

  * Provider-classifier accuracy (predicted provider vs. ground_truth_provider).
  * Per-provider, per-field extraction accuracy in two views: lenient
    (accent-folded, case-insensitive) and exact (diacritics and case kept).
    Both are reported side by side; neither is quoted on its own.
  * Per-field accuracy aggregated across all providers (the topline number
    for the thesis's headline table).
  * A breakdown by extraction "mode": comparing predicted-provider-routed
    output to a baseline "generic-only" run (so the thesis can claim the
    router added X percentage points of accuracy).

Run:
    python -m eval.eval_harness samples/real_invoices

Optional:
    --include-misses       print each (field, file) mismatch for inspection.
    --by-provider          force per-provider tables even when a provider
                           has only 1-2 samples.
    --baseline             also compute scores treating EVERY invoice as if
                           it had been routed to `generic`. This is the
                           thesis's headline comparison. Requires
                           re-running the pipeline with PROVIDER_OVERRIDE=
                           generic — left as a TODO until eval_harness has
                           real ground truth to evaluate against.

This script is deliberately self-contained: it doesn't need torch/paddle
to run. It only reads JSON files on disk.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


# --------------------------------------------------------------------------
# Field list & normalisation
# --------------------------------------------------------------------------

# Scalar (header / footer) fields scored as exact match after normalisation.
SCALAR_FIELDS: tuple[str, ...] = (
    "ky_hieu_hoa_don",
    "so_hoa_don",
    "ngay_lap",
    "hinh_thuc_thanh_toan",
    "tong_tien_chua_thue",
    "thue_suat",
    "tien_thue_gtgt",
    "tong_tien_thanh_toan",
    "so_tien_bang_chu",
)

# Party fields (nested). Compared per sub-field, both for seller (nguoi_ban)
# and buyer (nguoi_mua).
PARTY_FIELDS: tuple[tuple[str, str], ...] = (
    ("nguoi_ban",  "ten"),
    ("nguoi_ban",  "ma_so_thue"),
    ("nguoi_ban",  "dia_chi"),
    ("nguoi_mua",  "ten"),
    ("nguoi_mua",  "ma_so_thue"),
    ("nguoi_mua",  "dia_chi"),
    ("nguoi_mua",  "ten_nguoi_mua"),
)

# All scored field paths, dotted.
ALL_FIELDS: tuple[str, ...] = tuple(SCALAR_FIELDS) + tuple(
    f"{a}.{b}" for a, b in PARTY_FIELDS
) + ("chi_tiet_hang_hoa.count",)  # number of line items as a coarse signal


def _fmt_number(x: float) -> str:
    return f"{float(x):.4f}".rstrip("0").rstrip(".")


def _as_number(s: str) -> Optional[str]:
    """Canonical form of a money/quantity string, or None if it is not one.

    Strips thousand separators and resolves the VN/EN decimal ambiguity, so
    "8.000.000" and "8000000" compare equal. Formatting is not a field error.

    A separator is read as thousands grouping only when the shape is that of
    "8.000.000": every group after it holds exactly three digits and the
    leading group holds at most three. Otherwise the last separator is a
    decimal point. The previous rule stripped every dot, so any XML decimal
    folded to a power of ten — "200.0" became 2000 and "100000.000000" became
    1e11. Qty/price fields are scored through this function, so the defect
    would have mis-scored every fractional value as well as every integral one
    written with a trailing ".0".
    """
    if not re.fullmatch(r"[-+]?\d{1,3}(?:[.,\s]?\d{3})*(?:[.,]\d+)?", s):
        return None
    cleaned = s.replace(" ", "")
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    else:
        sep = "," if "," in cleaned else ("." if "." in cleaned else None)
        if sep is not None:
            parts = cleaned.split(sep)
            grouped = (len(parts[0].lstrip("+-")) <= 3
                       and all(len(p) == 3 for p in parts[1:]))
            if grouped:
                cleaned = "".join(parts)
            else:
                cleaned = ".".join(parts[:-1]).replace(sep, "") + "." + parts[-1]
    try:
        return _fmt_number(float(cleaned))
    except ValueError:
        return None


def _normalise(v: Any) -> Optional[str]:
    """Lenient view: accent-folded, case-insensitive, whitespace-collapsed.

    This absorbs the diacritic noise PaddleOCR produces. It also forgives a
    real substitution, because "CỔ PHÂN" folds to the same key as "CỔ PHẦN".
    That is why the harness reports it next to _exact() and never alone.
    """
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return _fmt_number(v)
    s = str(v).strip()
    if not s:
        return None
    num = _as_number(s)
    if num is not None:
        return num
    folded = unicodedata.normalize("NFD", s)
    folded = "".join(c for c in folded if unicodedata.category(c) != "Mn")
    folded = re.sub(r"\s+", " ", folded).lower().strip(" :.,;-/")
    return folded or None


def _exact(v: Any) -> Optional[str]:
    """Strict view: diacritics and letter case are preserved.

    A diacritic substitution is a genuine error even though it is cheap to
    make, so both views are reported rather than choosing between them. Money
    formatting is still canonicalised: "8.000.000" equals "8000000".
    """
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return _fmt_number(v)
    s = str(v).strip()
    if not s:
        return None
    num = _as_number(s)
    if num is not None:
        return num
    return re.sub(r"\s+", " ", s).strip(" :.,;-/") or None


# Fields whose value is an IDENTIFIER, not an amount.
#
# _normalise()/_exact() run any all-digit string through _as_number(), which
# canonicalises money ("8.000.000" == "8000000"). Applied to a serial number
# that is wrong: _as_number("000000055") and _as_number("00000055") both fold
# to 55, so an OCR-glued extra digit scored as a hit on C26TAA while the
# validator caught it. Identifiers therefore compare as strings.
IDENTIFIER_FIELDS = frozenset({
    "so_hoa_don",
    "ky_hieu_hoa_don",
    "ngay_lap",
    "nguoi_ban.ma_so_thue",
    "nguoi_mua.ma_so_thue",
    "nguoi_mua.cccd",
    "ma_cqt",
})


def _identifier(v: Any, *, fold: bool) -> Optional[str]:
    """Compare an identifier: whitespace-insensitive, never numeric."""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    s = re.sub(r"\s+", "", s)
    if fold:
        nfd = unicodedata.normalize("NFD", s.lower())
        s = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    return s or None


def _normalise_field(path: str, v: Any) -> Optional[str]:
    """Lenient comparison, choosing the right rule for the field's shape."""
    if path in IDENTIFIER_FIELDS:
        return _identifier(v, fold=True)
    return _normalise(v)


def _exact_field(path: str, v: Any) -> Optional[str]:
    """Strict comparison, choosing the right rule for the field's shape."""
    if path in IDENTIFIER_FIELDS:
        return _identifier(v, fold=False)
    return _exact(v)


def _get(data: dict, path: str) -> Any:
    """Dotted-path getter that survives None segments and missing keys."""
    cur: Any = data
    for part in path.split("."):
        if part == "count" and isinstance(cur, list):
            return len(cur)
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


# --------------------------------------------------------------------------
# Pair discovery
# --------------------------------------------------------------------------

INVOICE_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}


@dataclass
class EvalPair:
    invoice: Path
    predicted: dict
    label: dict

    @property
    def _raw_obj(self) -> dict:
        raw = self.predicted.get("raw_response") or "{}"
        try:
            return json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            return {}

    @property
    def predicted_provider(self) -> str:
        return (self._raw_obj.get("provider") or {}).get("provider", "generic")

    @property
    def validation_confidence(self) -> Optional[float]:
        """TT78 validator confidence surfaced by the pipeline (None if the
        prediction predates the schema-anchored pipeline)."""
        v = self._raw_obj.get("validation")
        return v.get("confidence") if isinstance(v, dict) else None

    @property
    def validation_passed(self) -> Optional[bool]:
        v = self._raw_obj.get("validation")
        return v.get("all_passed") if isinstance(v, dict) else None

    @property
    def llm_invoked(self) -> Optional[bool]:
        l = self._raw_obj.get("llm")
        return l.get("invoked") if isinstance(l, dict) else None

    @property
    def predicted_data(self) -> dict:
        return self.predicted.get("data") or {}

    @property
    def truth_provider(self) -> str:
        return self.label.get("ground_truth_provider", "generic")

    @property
    def truth_data(self) -> dict:
        return self.label.get("ground_truth") or {}


def _discover(folder: Path, recursive: bool = False) -> list[EvalPair]:
    pairs: list[EvalPair] = []
    # A corpus may be stored as one flat folder (samples/real_invoices) or, like
    # data/hddt_render, split into incoming/ and outgoing/. Work and archive
    # directories (`_probe`, `_archive_pred_*`) are always skipped: they either
    # duplicate scored files or hold superseded predictions.
    walker = sorted(folder.rglob("*")) if recursive else sorted(folder.iterdir())
    for p in walker:
        if not p.is_file():
            continue
        if recursive and any(part.startswith(("_", ".")) for part in p.relative_to(folder).parts):
            continue
        if p.suffix.lower() not in INVOICE_EXTENSIONS:
            continue
        pred = p.with_suffix(p.suffix + ".predicted.json")
        lbl = p.with_suffix(p.suffix + ".label.json")
        if not pred.exists() or not lbl.exists():
            continue
        try:
            pred_obj = json.loads(pred.read_text(encoding="utf-8"))
            lbl_obj = json.loads(lbl.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"  ! could not load {p.name}: {e}", file=sys.stderr)
            continue
        pairs.append(EvalPair(invoice=p, predicted=pred_obj, label=lbl_obj))
    return pairs


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------

@dataclass
class FieldScore:
    hits: int = 0        # lenient (accent-folded) hits
    exact_hits: int = 0  # strict (diacritics and case preserved) hits
    total: int = 0       # only counts cases where truth is non-empty
    misses: list[tuple[str, Any, Any]] = field(default_factory=list)

    def add(self, path: str, file_name: str, predicted: Any, truth: Any) -> None:
        norm_truth = _normalise_field(path, truth)
        if norm_truth is None:
            return  # don't score fields without ground truth
        self.total += 1
        if _normalise_field(path, predicted) == norm_truth:
            self.hits += 1
        else:
            self.misses.append((file_name, predicted, truth))
        if _exact_field(path, predicted) == _exact_field(path, truth):
            self.exact_hits += 1

    @property
    def accuracy(self) -> float:
        return 0.0 if self.total == 0 else self.hits / self.total

    @property
    def exact_accuracy(self) -> float:
        return 0.0 if self.total == 0 else self.exact_hits / self.total


def _score(pairs: list[EvalPair]) -> dict:
    """Compute classifier and per-field accuracy aggregated and per-provider."""
    # Classifier:
    cls_hits = 0
    cls_total = 0
    cls_confusion: dict[tuple[str, str], int] = defaultdict(int)

    # Per-field (overall + per-provider):
    overall: dict[str, FieldScore] = {f: FieldScore() for f in ALL_FIELDS}
    per_provider: dict[str, dict[str, FieldScore]] = defaultdict(
        lambda: {f: FieldScore() for f in ALL_FIELDS}
    )

    for pair in pairs:
        cls_total += 1
        pp, tp = pair.predicted_provider, pair.truth_provider
        if pp == tp:
            cls_hits += 1
        cls_confusion[(tp, pp)] += 1

        for fpath in ALL_FIELDS:
            pred = _get(pair.predicted_data, fpath)
            truth = _get(pair.truth_data, fpath)
            overall[fpath].add(fpath, pair.invoice.name, pred, truth)
            per_provider[tp][fpath].add(fpath, pair.invoice.name, pred, truth)

    return {
        "n_invoices": cls_total,
        "classifier_accuracy": (cls_hits / cls_total) if cls_total else 0.0,
        "classifier_confusion": dict(cls_confusion),
        "overall": overall,
        "per_provider": dict(per_provider),
    }


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------

def _print_field_table(title: str, scores: dict[str, FieldScore]) -> None:
    print(f"  {title}")
    print(f"    {'field':<32s} {'lenient':>8s} {'exact':>7s}  {'hits/total':>12s}")
    print(f"    {'-' * 32} {'-' * 8} {'-' * 7}  {'-' * 12}")
    for field_path, s in scores.items():
        if s.total == 0:
            continue
        print(f"    {field_path:<32s} {s.accuracy * 100:>7.1f}% "
              f"{s.exact_accuracy * 100:>6.1f}%  {s.hits:>3d}/{s.total:<3d}")
    scored = [s for s in scores.values() if s.total]
    if scored:
        n = sum(s.total for s in scored)
        h = sum(s.hits for s in scored)
        e = sum(s.exact_hits for s in scored)
        print(f"    {'-' * 32} {'-' * 8} {'-' * 7}  {'-' * 12}")
        print(f"    {'TOTAL':<32s} {h / n * 100:>7.1f}% {e / n * 100:>6.1f}%  "
              f"{h:>3d}/{n:<3d}")


def _print_classifier(metrics: dict) -> None:
    print("Provider classifier (diagnostic only — does not route extraction)")
    print(f"  accuracy = {metrics['classifier_accuracy'] * 100:.1f}%  "
          f"(n = {metrics['n_invoices']})")
    if metrics["classifier_confusion"]:
        print("  confusion (truth → predicted)")
        confusion = metrics["classifier_confusion"]
        truths = sorted({k[0] for k in confusion})
        preds  = sorted({k[1] for k in confusion})
        header = "    {:<10s}".format("truth\\pred") + "".join(f"{p:>10s}" for p in preds)
        print(header)
        for t in truths:
            row = "    {:<10s}".format(t) + "".join(
                f"{confusion.get((t, p), 0):>10d}" for p in preds
            )
            print(row)
    print()


def _print_validation_summary(pairs: list) -> None:
    """Summarise the TT78 validator outcomes across the corpus.

    Pulls the validation report the pipeline embedded in raw_response.
    Useful for the thesis "+validators" tier of the comparison curve.
    """
    confs: List[float] = []
    passed = 0
    n_with_validation = 0
    llm_fired = 0
    for p in pairs:
        c = p.validation_confidence
        if c is None:
            continue
        n_with_validation += 1
        confs.append(c)
        if p.validation_passed:
            passed += 1
        if p.llm_invoked:
            llm_fired += 1
    if n_with_validation == 0:
        print("Validation summary: no validator data in predictions "
              "(re-run make_labels after upgrading to the schema-anchored pipeline)\n")
        return
    avg = sum(confs) / len(confs) if confs else 0.0
    print("Validation summary")
    print(f"  invoices with validation data : {n_with_validation}/{len(pairs)}")
    print(f"  fully-passed (all_passed=True): {passed}/{n_with_validation} "
          f"({passed / n_with_validation * 100:.1f}%)")
    print(f"  mean validator confidence     : {avg:.3f}")
    print(f"  LLM fallback invoked          : {llm_fired}/{n_with_validation}")
    print()


def _print_misses(scores: dict[str, FieldScore], limit: int = 10) -> None:
    print("Misses (predicted vs. truth)")
    for field_path, s in scores.items():
        if not s.misses:
            continue
        print(f"  {field_path}")
        for fname, pred, truth in s.misses[:limit]:
            print(f"    {fname}")
            print(f"      pred  : {pred!r}")
            print(f"      truth : {truth!r}")


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path, help="Folder of invoices with paired .predicted.json + .label.json")
    p.add_argument("--recursive", action="store_true",
                   help="also walk incoming/outgoing subfolders; skip _-prefixed work dirs")
    p.add_argument("--include-misses", action="store_true")
    p.add_argument("--by-provider", action="store_true")
    p.add_argument("--split", default="all", choices=("all", "dev", "test"),
                   help="score only the dev or test half of eval/dataset_split.py")
    args = p.parse_args(argv)

    folder: Path = args.folder
    if not folder.is_dir():
        print(f"ERROR: {folder} is not a directory", file=sys.stderr)
        return 2

    pairs = _discover(folder, recursive=args.recursive)
    if not pairs:
        print("No labelled invoices found. Run make_labels.py first and "
              "hand-correct the .label.json files.", file=sys.stderr)
        return 1
    if args.split != "all":
        from eval.dataset_split import split_of
        pairs = [pr for pr in pairs if split_of(pr.invoice.name) == args.split]
        if not pairs:
            print(f"No invoices in split {args.split!r}", file=sys.stderr)
            return 1
    print(f"Found {len(pairs)} labelled invoice(s)  [split={args.split}]\n")

    metrics = _score(pairs)
    _print_classifier(metrics)
    _print_validation_summary(pairs)

    print("Overall field accuracy")
    print("  lenient = accent-folded, case-insensitive: absorbs OCR diacritic noise,")
    print("            but also forgives a real substitution such as PHÂN vs PHẦN)")
    print("  exact   = diacritics and case preserved (money formatting still")
    print("            canonicalised, so 8.000.000 equals 8000000)")
    _print_field_table("(all providers combined)", metrics["overall"])
    print()

    if args.by_provider or len({p.truth_provider for p in pairs}) > 1:
        print("Per-provider field accuracy")
        for provider, scores in metrics["per_provider"].items():
            n_for_provider = sum(
                1 for pair in pairs if pair.truth_provider == provider
            )
            _print_field_table(f"{provider}  (n={n_for_provider})", scores)
            print()

    if args.include_misses:
        _print_misses(metrics["overall"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""
Bootstrap ground-truth label files from current pipeline output.

Workflow:

    python -m eval.make_labels samples/real_invoices

For each invoice (jpg/png/pdf) in the folder, runs the full pipeline and
writes two sibling JSON files:

    <basename>.predicted.json   — the OcrResult exactly as the pipeline
                                  produced it (provider, confidence, data,
                                  raw_response). Re-runnable; deleted and
                                  regenerated each time make_labels runs.
    <basename>.label.json       — a hand-correctable copy of the predicted
                                  fields, plus a "ground_truth_provider"
                                  slot the human fills in. Created only if
                                  it doesn't already exist; never
                                  overwritten — your edits are sacred.

After running make_labels, open each <basename>.label.json in your editor
and:
  1. Set `ground_truth_provider` to one of {misa, bkav, fast, viettel,
     vnpt, efy, generic} based on the actual issuer.
  2. Correct any field the OCR got wrong. Anything you leave as-is is
     accepted as ground truth.
  3. Save.

eval_harness.py reads <basename>.label.json and scores the pipeline's
predictions against it.

Why two files? Separating the prediction (machine-written, re-runnable)
from the label (human-edited, immutable) keeps "what the system thinks"
and "what the truth is" cleanly distinct in your evaluation chapter.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

# Make repo root importable when running `python -m eval.make_labels`.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


INVOICE_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}


def _list_invoices(folder: Path) -> list[Path]:
    return sorted(
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in INVOICE_EXTENSIONS
    )


def _run_one(path: Path) -> dict:
    """Run the pipeline on one invoice; return the OcrResult as a plain dict."""
    from pipeline import InvoiceOcrPipeline  # lazy: heavy imports

    pipeline = _get_pipeline()
    result = pipeline.run(path) # type: ignore
    # OcrResult is a pydantic model; .model_dump() (pydantic v2) gives a dict.
    if hasattr(result, "model_dump"):
        return result.model_dump(mode="json")
    return json.loads(result.json())


_PIPELINE: Optional[object] = None


def _get_pipeline():
    """Lazy-initialise a single pipeline (heavy model load) per process."""
    global _PIPELINE
    if _PIPELINE is None:
        from pipeline import InvoiceOcrPipeline
        _PIPELINE = InvoiceOcrPipeline()
    return _PIPELINE


def _seed_label(predicted: dict) -> dict:
    """Build a label-skeleton JSON from a prediction. Human fills the gaps."""
    data = predicted.get("data") or {}
    # provider lives inside raw_response (the pipeline's debug dump)
    raw = predicted.get("raw_response") or "{}"
    try:
        raw_obj = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        raw_obj = {}
    predicted_provider = (raw_obj.get("provider") or {}).get("provider", "generic")

    return {
        "_README": (
            "Hand-correct any field the pipeline got wrong. Set "
            "`ground_truth_provider` to the actual issuer. Anything left "
            "unchanged is treated as correct by eval_harness."
        ),
        "ground_truth_provider": predicted_provider,
        "ground_truth": data,
    }


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path, help="Folder containing invoice files.")
    p.add_argument(
        "--force-relabel", action="store_true",
        help="Overwrite existing .label.json files (default: never overwrite).",
    )
    args = p.parse_args(argv)

    folder: Path = args.folder
    if not folder.is_dir():
        print(f"ERROR: {folder} is not a directory", file=sys.stderr)
        return 2

    invoices = _list_invoices(folder)
    if not invoices:
        print(f"No invoices found in {folder}", file=sys.stderr)
        return 1

    print(f"Found {len(invoices)} invoice(s) in {folder}")
    for inv in invoices:
        print(f"  • {inv.name}")
        try:
            predicted = _run_one(inv)
        except Exception as e:
            print(f"      ! pipeline failed: {type(e).__name__}: {e}")
            continue

        predicted_path = inv.with_suffix(inv.suffix + ".predicted.json")
        with predicted_path.open("w", encoding="utf-8") as f:
            json.dump(predicted, f, ensure_ascii=False, indent=2, default=str)
        print(f"      → wrote {predicted_path.name}")

        label_path = inv.with_suffix(inv.suffix + ".label.json")
        if label_path.exists() and not args.force_relabel:
            print(f"      → {label_path.name} exists, leaving alone (use --force-relabel to redo)")
            continue
        seed = _seed_label(predicted)
        with label_path.open("w", encoding="utf-8") as f:
            json.dump(seed, f, ensure_ascii=False, indent=2)
        print(f"      → seeded {label_path.name}")

    print()
    print("Now hand-correct each *.label.json: set ground_truth_provider and")
    print("fix any field the pipeline got wrong. Then run eval_harness.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

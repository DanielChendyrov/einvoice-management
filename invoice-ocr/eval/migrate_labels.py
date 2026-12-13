"""
Migrate existing label JSONs after the OcrPartyData → OcrSellerData /
OcrBuyerData split.

Before the split, both `nguoi_ban` and `nguoi_mua` blocks carried a
`ten_nguoi_mua` field (the seller's was always null but pydantic emitted
it anyway). After the split, the seller object's schema doesn't have
that field at all. This script removes the stray `ten_nguoi_mua` key
from the seller block of every `*.label.json` (and `*.predicted.json`
too, for completeness) in a folder.

Run:
    python -m eval.migrate_labels samples/real_invoices

Idempotent: running twice is safe (the second pass finds nothing to do).
Only touches label JSONs that actually had the stale field. Prints a
summary of how many files were modified.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional


_LABEL_SUFFIXES = (".label.json", ".predicted.json")


def _strip_seller_ten_nguoi_mua(obj: dict) -> bool:
    """Remove ten_nguoi_mua from the seller block(s) of one parsed JSON.

    Walks the two locations where seller data may live:
      • `ground_truth.nguoi_ban`        (in *.label.json)
      • `data.nguoi_ban`                (in *.predicted.json)
    Returns True if anything was removed.
    """
    touched = False
    for container_key in ("ground_truth", "data"):
        container = obj.get(container_key)
        if not isinstance(container, dict):
            continue
        seller = container.get("nguoi_ban")
        if isinstance(seller, dict) and "ten_nguoi_mua" in seller:
            seller.pop("ten_nguoi_mua", None)
            touched = True
    return touched


def _process(path: Path) -> bool:
    """Migrate a single file. Returns True if it was modified."""
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"  ! could not parse {path.name}: {e}", file=sys.stderr)
        return False
    if not isinstance(obj, dict):
        return False
    if not _strip_seller_ten_nguoi_mua(obj):
        return False
    # Pretty-print to match make_labels.py output style.
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return True


def _walk(folder: Path) -> list[Path]:
    out: list[Path] = []
    for p in sorted(folder.iterdir()):
        if any(p.name.endswith(suf) for suf in _LABEL_SUFFIXES):
            out.append(p)
    return out


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "folder", type=Path,
        help="Folder containing *.label.json / *.predicted.json files.",
    )
    p.add_argument(
        "--dry-run", action="store_true",
        help="Report what would change without writing anything.",
    )
    args = p.parse_args(argv)

    folder: Path = args.folder
    if not folder.is_dir():
        print(f"ERROR: {folder} is not a directory", file=sys.stderr)
        return 2

    files = _walk(folder)
    if not files:
        print(f"No label or predicted JSONs found in {folder}")
        return 0

    print(f"Scanning {len(files)} file(s) in {folder}")
    touched = 0
    for f in files:
        try:
            obj = json.loads(f.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"  ! {f.name}: {e}")
            continue
        if _strip_seller_ten_nguoi_mua(obj):
            touched += 1
            if args.dry_run:
                print(f"  would migrate: {f.name}")
            else:
                f.write_text(
                    json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                print(f"  migrated: {f.name}")
    print()
    if args.dry_run:
        print(f"Dry run: {touched}/{len(files)} file(s) would be modified.")
    else:
        print(f"Done: {touched}/{len(files)} file(s) modified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

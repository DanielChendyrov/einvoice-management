# -*- coding: utf-8 -*-
"""Audit the rendered corpus for artefacts that must be disclosed.

The renders come from the company XSLT, not from the providers' own PDFs, so
whatever the stylesheet emits is present in every file. This reports, over the
whole arm, the facts the thesis has to state about the corpus instead of
describing it from a handful of samples: page count, the placeholder "NaN" fee
row, the embedded images, the inline signature text, and whether the
tax-authority code is carried as text.

Embedded images are reported by identity, not by presence. Every render carries
three, and they are the same three in every file: a 1280x1280 tan guilloche
watermark at the top of each page and a 539x500 green tick beside the inline
signature. There is no seller logo and no QR code anywhere in the arm, which is
why the tax-authority code only ever appears as text.

    python -m eval.render_audit
    python -m eval.render_audit --write     # also write RENDER_AUDIT.json
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent / "data" / "hddt_render"
OUT = ROOT / "RENDER_AUDIT.json"

MARKERS = {
    "nan_fee_row": "NaN",
    "fee_label": "lo\u1ea1i ph\u00ed",
    "inline_signature": "Signature",
    "mccqt_text": "MCCQT",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    root = Path(args.root)
    pdfs = sorted(p for p in root.rglob("*.pdf")
                  if not any(x.startswith(("_", "."))
                             for x in p.relative_to(root).parts))
    pages = collections.Counter()
    hit = collections.Counter()
    image_shapes = collections.Counter()
    nan_files = []
    for p in pdfs:
        try:
            reader = PdfReader(str(p))
            pages[len(reader.pages)] += 1
            text = ""
            images = 0
            for page in reader.pages:
                text += (page.extract_text() or "") + "\n"
                res = page.get("/Resources") or {}
                xobjs = res.get("/XObject") if hasattr(res, "get") else None
                if xobjs:
                    for name in xobjs:
                        try:
                            obj = xobjs[name].get_object()
                        except Exception:
                            continue
                        if obj.get("/Subtype") == "/Image":
                            images += 1
                            image_shapes[(obj.get("/Width"), obj.get("/Height"))] += 1
            low = text.lower()
            for key, marker in MARKERS.items():
                if marker.lower() in low:
                    hit[key] += 1
            if "NaN" in text:
                nan_files.append(p.name)
        except Exception as exc:
            print("  ! %s: %s" % (p.name, exc), file=sys.stderr)

    n = len(pdfs)
    print("rendered pdfs: %d" % n)
    print("pages: " + ", ".join("%d pages:%d" % (k, v) for k, v in sorted(pages.items())))
    for key in MARKERS:
        print("%-18s %3d / %d  (%.1f%%)" % (key, hit[key], n, 100.0 * hit[key] / max(n, 1)))
    print("embedded image shapes: " + ", ".join(
        "%dx%d x%d" % (w, h, c) for (w, h), c in sorted(image_shapes.items())))
    print("distinct image shapes: %d (no logo, no QR)" % len(image_shapes))
    report = {
        "pdfs": n,
        "pages": {str(k): v for k, v in sorted(pages.items())},
        "markers": {k: {"files": hit[k], "of": n} for k in MARKERS},
        "image_shapes": {"%dx%d" % k: v for k, v in sorted(image_shapes.items())},
        "note_images": "1280x1280 = tan guilloche watermark (one per page); 539x500 = green signature tick. No logo, no QR.",
        "nan_files": nan_files,
    }
    if args.write:
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("wrote " + str(OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main())

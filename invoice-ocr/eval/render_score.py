# -*- coding: utf-8 -*-
"""OCR the rendered invoices that have no stored prediction yet.

`eval/reextract.py` only revisits files that already carry a `.predicted.json`,
so it cannot start the rendered corpus. The 295 PDFs in `data/hddt_render/` were
generated from the company XMLs and have never been through OCR; this driver
creates the missing predictions and leaves the scoring to `eval.eval_harness`.

The run is resumable and idempotent: a file whose prediction exists is skipped,
so an interrupted run continues where it stopped. Nothing is archived and no
label is ever written.

    python -m eval.render_score                  # what is still pending
    python -m eval.render_score --apply          # OCR everything pending
    python -m eval.render_score --apply --limit 20
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

LOG = "_score_log.jsonl"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", default="data/hddt_render")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    root = Path(args.folder)
    if not root.is_dir():
        print("not a folder: " + str(root))
        return 2

    # data/hddt_render keeps its PDFs in incoming/ and outgoing/; work folders
    # (_probe, _archive_*) are skipped so no file is scored twice.
    pdfs = sorted(p for p in root.rglob("*.pdf")
                  if not any(part.startswith(("_", "."))
                             for part in p.relative_to(root).parts))
    labelled = [p for p in pdfs
                if p.with_suffix(p.suffix + ".label.json").exists()]
    pending = [p for p in labelled
               if args.force or not p.with_suffix(p.suffix + ".predicted.json").exists()]
    print("pdfs=%d  labelled=%d  pending=%d" % (len(pdfs), len(labelled), len(pending)))
    if len(labelled) != len(pdfs):
        print("refusing: %d pdf(s) have no label" % (len(pdfs) - len(labelled)))
        return 4
    if not pending:
        print("nothing pending")
        return 0
    if args.limit:
        pending = pending[: args.limit]
    if not args.apply:
        for p in pending[:10]:
            print("  would OCR: " + p.name)
        if len(pending) > 10:
            print("  ... %d more" % (len(pending) - 10))
        print("dry run - add --apply to run OCR.")
        return 0

    from pipeline import InvoiceOcrPipeline

    pipe = InvoiceOcrPipeline()
    logp = root / LOG
    fields = ("thue_suat", "tien_thue_gtgt", "tong_tien_thanh_toan")
    done = failed = 0
    t_run = time.time()
    with logp.open("a", encoding="utf-8", newline="\n") as log:
        for i, p in enumerate(pending, 1):
            t0 = time.time()
            rec = {"file": p.name, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
            try:
                payload = pipe.run(p).model_dump(mode="json")
                out = p.with_suffix(p.suffix + ".predicted.json")
                out.write_text(json.dumps(payload, indent=2, ensure_ascii=False),
                               encoding="utf-8")
                data = payload.get("data") or {}
                done += 1
                rec.update(ok=True, seconds=round(time.time() - t0, 1),
                           n_tables=json.loads(payload.get("raw_response") or "{}").get("n_tables"))
                msg = " ".join("%s=%s" % (f[:6], data.get(f)) for f in fields)
            except Exception as exc:  # keep going; one bad file must not stop 289
                failed += 1
                rec.update(ok=False, seconds=round(time.time() - t0, 1),
                           error="%s: %s" % (type(exc).__name__, exc))
                msg = "FAILED " + rec["error"]
            log.write(json.dumps(rec, ensure_ascii=False) + "\n")
            log.flush()
            per = (time.time() - t_run) / i
            print("[%d/%d] %-44s %5.1fs  left~%.0fmin  %s"
                  % (i, len(pending), p.name[:44], time.time() - t0,
                     per * (len(pending) - i) / 60.0, msg), flush=True)

    print("ocr done: %d ok, %d failed in %.1f min"
          % (done, failed, (time.time() - t_run) / 60.0))
    return 0 if failed == 0 else 5


if __name__ == "__main__":
    sys.exit(main())

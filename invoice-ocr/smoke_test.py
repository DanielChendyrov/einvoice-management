"""
Day-1 sanity check: load every model in the pipeline once and report which
ones came up. If this script runs to completion, the environment is good
and you can move on to wiring the orchestrator.

Usage:
    python smoke_test.py
    python smoke_test.py --image samples/test_invoice.jpg

What it verifies:
    1. PyTorch + transformers + Microsoft Table Transformer (TATR) — table detection
    2. PaddleOCR PP-Structure (SLANet) — table structure recognition
    3. PaddleOCR text detector (DBNet) — text region detection
    4. VietOCR — Vietnamese text recognition

Expect first run to download a few hundred MB of weights into ~/.cache.
"""
from __future__ import annotations

import argparse
import sys
import time
import traceback
from pathlib import Path

import numpy as np
from PIL import Image


def _banner(label: str) -> None:
    print()
    print("=" * 68)
    print(f"  {label}")
    print("=" * 68)


def _ok(msg: str, dt: float | None = None) -> None:
    suffix = f" ({dt:.2f}s)" if dt is not None else ""
    print(f"  [OK] {msg}{suffix}")


def _fail(msg: str, exc: BaseException) -> None:
    print(f"  [FAIL] {msg}: {type(exc).__name__}: {exc}")
    traceback.print_exc()


def check_tatr(image_path: Path | None) -> bool:
    _banner("1/4  Microsoft Table Transformer (TATR)")
    try:
        import torch
        from transformers import (
            DetrImageProcessor,
            TableTransformerForObjectDetection,
        )

        t0 = time.time()
        processor = DetrImageProcessor.from_pretrained(
            "microsoft/table-transformer-detection"
        )
        model = TableTransformerForObjectDetection.from_pretrained(
            "microsoft/table-transformer-detection"
        )
        model.eval()
        _ok(f"loaded weights, torch={torch.__version__}", time.time() - t0)

        if image_path and image_path.exists():
            img = Image.open(image_path).convert("RGB")
            t0 = time.time()
            inputs = processor(images=img, return_tensors="pt")
            with torch.no_grad():
                outputs = model(**inputs)
            results = processor.post_process_object_detection(
                outputs, threshold=0.7,
                target_sizes=[img.size[::-1]],
            )[0]
            n_tables = len(results["scores"])
            _ok(f"inference ran, found {n_tables} table region(s)", time.time() - t0)
        return True
    except Exception as e:
        _fail("TATR load/run", e)
        return False


def check_pp_structure(image_path: Path | None) -> bool:
    _banner("2/4  PaddleOCR PP-Structure / SLANet (table structure)")
    try:
        from paddleocr import PPStructure

        t0 = time.time()
        engine = PPStructure(
            layout=False, table=True, ocr=False,
            show_log=False, lang="en",
        )
        _ok("PPStructure instantiated", time.time() - t0)

        if image_path and image_path.exists():
            img = np.array(Image.open(image_path).convert("RGB"))
            t0 = time.time()
            result = engine(img)
            n_tables = len([r for r in result if r.get("type") == "table"])
            _ok(f"inference ran, returned {len(result)} region(s), {n_tables} table(s)",
                time.time() - t0)
        return True
    except Exception as e:
        _fail("PP-Structure load/run", e)
        return False


def check_paddleocr_text(image_path: Path | None) -> bool:
    _banner("3/4  PaddleOCR text detector (DBNet)")
    try:
        from paddleocr import PaddleOCR

        t0 = time.time()
        ocr = PaddleOCR(
            use_angle_cls=False, lang="en",
            show_log=False, det=True, rec=False,
        )
        _ok("PaddleOCR text detector instantiated", time.time() - t0)

        if image_path and image_path.exists():
            t0 = time.time()
            result = ocr.ocr(str(image_path), det=True, rec=False, cls=False)
            n_boxes = len(result[0]) if result and result[0] else 0
            _ok(f"detected {n_boxes} text region(s)", time.time() - t0)
        return True
    except Exception as e:
        _fail("PaddleOCR text detector load/run", e)
        return False


def check_vietocr() -> bool:
    _banner("4/4  VietOCR (Vietnamese text recognition)")
    try:
        from vietocr.tool.config import Cfg
        from vietocr.tool.predictor import Predictor

        config = Cfg.load_config_from_name("vgg_transformer")
        config["cnn"]["pretrained"] = False
        config["device"] = "cpu"
        config["predictor"]["beamsearch"] = False

        t0 = time.time()
        detector = Predictor(config)
        _ok("VietOCR Predictor instantiated", time.time() - t0)

        # quick dummy inference on a blank image — just to exercise forward pass
        dummy = Image.new("RGB", (200, 32), color="white")
        t0 = time.time()
        text = detector.predict(dummy)
        _ok(f"forward pass ran, blank-image output={text!r}", time.time() - t0)
        return True
    except Exception as e:
        _fail("VietOCR load/run", e)
        return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--image", type=Path, default=None,
        help="Optional sample invoice image. If provided, each stage runs inference.",
    )
    args = parser.parse_args()

    if args.image and not args.image.exists():
        print(f"WARN: --image {args.image} not found, will skip inference checks")
        args.image = None

    results = {
        "TATR":         check_tatr(args.image),
        "PP-Structure": check_pp_structure(args.image),
        "PaddleOCR":    check_paddleocr_text(args.image),
        "VietOCR":      check_vietocr(),
    }

    _banner("Summary")
    for name, ok in results.items():
        print(f"  {'OK  ' if ok else 'FAIL'}  {name}")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())

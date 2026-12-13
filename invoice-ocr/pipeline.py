"""
Pipeline orchestrator.

The contract is the same as `IOcrService.ExtractInvoiceAsync` in C#:
    image_path -> OcrResult (success, confidence, data, raw_response)

Stages (numbered to match the IGI paper, Bui/Nguyen/Pham 2025):
    1. preprocess       — deskew, denoise, line restoration (OpenCV)
    2. table_detect     — TATR returns table bbox(es)
    3. text_ocr         — PaddleOCR detect + VietOCR recognize -> List[(bbox, text)]
    4. table_structure  — SLANet returns HTML structure + cell bboxes
    5. assemble_table   — assign OCR text-lines to cells (IoU/area overlap)
    6. kie              — rule-based extraction into OcrInvoiceData

Stages 1-5 are domain-agnostic table extraction. Stage 6 is the
invoice-specific layer the published works don't cover — see kie.py.

This file deliberately keeps each stage thin and lazy-initializes models.
For a first-week run, only the methods you actively call need to work.
"""
from __future__ import annotations

import os

# IMPORTANT (Windows): torch and paddle both ship their own copies of Intel
# MKL / OpenMP runtimes. If paddle is imported first, its DLLs win the loader
# cache and torch's shm.dll fails to load with WinError 127. Force torch to
# come in first by importing it here at module-load time. Also set
# KMP_DUPLICATE_LIB_OK to silence Intel OMP's duplicate-runtime abort —
# harmless on Linux, essential on Windows when both libraries coexist.
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
import torch  # noqa: F401  # MUST precede any paddle import in this process

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

from schema import OcrInvoiceData, OcrResult


# --------------------------------------------------------------------------
# Stage outputs (intermediate, used between stages and for debug logging)
# --------------------------------------------------------------------------

BBox = Tuple[int, int, int, int]  # x0, y0, x1, y1


@dataclass
class TextLine:
    bbox: BBox
    text: str
    confidence: float = 0.0


@dataclass
class TableCell:
    row_start: int
    row_end: int
    col_start: int
    col_end: int
    bbox: BBox
    text: str = ""


@dataclass
class StageDebug:
    preprocessed_size: Tuple[int, int] = (0, 0)
    table_bboxes: List[BBox] = field(default_factory=list)
    text_lines: List[TextLine] = field(default_factory=list)
    cells: List[TableCell] = field(default_factory=list)


# --------------------------------------------------------------------------
# Input loader — image (jpg/png/...) or PDF (first or all pages)
# --------------------------------------------------------------------------

def _load_image_or_pdf(path: Path, pdf_scale: float = 3.5) -> List[np.ndarray]:
    """Return list of BGR ndarrays. PDFs render each page; images return [img].

    `pdf_scale` controls render DPI: 1.0 = 72 DPI, 3.5 ≈ 250 DPI.

    The 2.5 default we used before (180 DPI) was below VietOCR's
    recognition sweet spot for Vietnamese diacritics on body text. At
    180 DPI, typical invoice body text renders at ~20-22 px tall — right
    at VietOCR's lower threshold, where diacritics like ố / ậ / ờ start
    to merge with the base character. 250 DPI lands body text at ~28-30
    px tall, which materially improves diacritic recognition AND widens
    inter-column pixel gaps, reducing the center-x column-bucketing
    ambiguity that's been causing cell misassignment.

    The cost is ~2× memory and ~1.5× OCR runtime per page. For first-pass
    extraction on a few-dozen-invoice corpus the trade-off is correct;
    bump back down for batch reprocessing of thousands of pages if
    runtime becomes a bottleneck.
    """
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        try:
            import pypdfium2 as pdfium
        except ImportError as e:
            raise RuntimeError(
                "PDF input requires pypdfium2. Run: pip install pypdfium2"
            ) from e
        pdf = pdfium.PdfDocument(str(path))
        out: List[np.ndarray] = []
        for i in range(len(pdf)):
            page = pdf[i]
            pil = page.render(scale=pdf_scale).to_pil().convert("RGB")
            arr = np.array(pil)
            out.append(cv2.cvtColor(arr, cv2.COLOR_RGB2BGR))
        return out

    img = cv2.imread(str(path))
    if img is None:
        # cv2.imread silently returns None on unicode paths sometimes; fall back
        # via PIL which handles Vietnamese paths correctly.
        try:
            with Image.open(path) as pil:
                arr = np.array(pil.convert("RGB"))
                return [cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)]
        except Exception:
            return []
    return [img]


# --------------------------------------------------------------------------
# Stage 1: preprocessing — classical OpenCV (no ML)
# --------------------------------------------------------------------------

def _deskew_by_contour_voting(img_bgr: np.ndarray) -> float:
    """Estimate page rotation by voting across rectangular contours.

    Per Quân's KLTN §2.3: binarise, dilate to highlight table-like
    regions, extract every contour, fit minimum-area rectangles to each,
    and take the MEDIAN of those rectangles' angles. The median is robust
    to a small number of misfit rectangles (broken borders, decorative
    boxes, embedded logos), which a single-contour fit cannot tolerate.

    Returns the angle in degrees in (-5, 5] — callers should skip the
    rotation when |angle| ≤ 0.3 to avoid jitter.
    """
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(
        gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU,
    )
    # Dilate so table-like regions show up as connected blobs whose
    # min-area rectangle is meaningful. A wide 15×3 kernel works well for
    # horizontal text lines / table rows.
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 3))
    dilated = cv2.dilate(binary, kernel, iterations=2)
    contours, _ = cv2.findContours(
        dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE,
    )
    if not contours:
        return 0.0
    h, w = img_bgr.shape[:2]
    angles: List[float] = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        # Tighter filter than the original: tiny axis-aligned blobs (single
        # characters, dot noise) flood the median with 0° because their
        # minAreaRect happens to be axis-aligned, drowning out the signal
        # from the text-line / row contours that actually carry the
        # rotation. Require both a meaningful area AND an elongated shape
        # (a text-line-like rectangle, not a square).
        if area < 5000 or area > (h * w) * 0.6:
            continue
        (_, _), (rw, rh), angle = cv2.minAreaRect(cnt)
        if rw == 0 or rh == 0:
            continue
        aspect = max(rw, rh) / min(rw, rh)
        if aspect < 3.0:
            continue   # not a text-line-shaped rectangle
        # Normalise: convert minAreaRect's angle to (-45, 45].
        if rw < rh:
            angle += 90
        if angle > 45:
            angle -= 90
        if angle < -45:
            angle += 90
        angles.append(angle)
    if not angles:
        return 0.0
    angles.sort()
    median_angle = angles[len(angles) // 2]
    # Clamp: anything > 5° is almost certainly a sideways photo (needs 90°
    # handling, not 45°) or a bad signal.
    if abs(median_angle) > 5.0:
        return 0.0
    return median_angle


def _restore_table_lines(img_bgr: np.ndarray) -> np.ndarray:
    """Reinforce table grid lines before SLANet sees the image.

    Mirrors IGI paper §3.1 line-restoration: long directional kernels
    reconnect broken grid segments and a short dilation thickens thin
    lines. Applied as an overlay on the original BGR image: every pixel the
    mask claims is painted pure black, so whatever the mask wrongly
    includes is DESTROYED, not merely darkened. Both bugs in this
    function's history are cases of the mask claiming text or cells, and
    the 15% valve below only catches the page-scale version of that.

    Order matters and cost a broken pipeline once: the isolation step must
    be MORPH_OPEN, not MORPH_CLOSE. Closing the raw page binary bridges the
    gaps BETWEEN GLYPHS and BETWEEN TEXT ROWS as well as between broken
    borders, which turned ~37% of a real invoice into solid black and made
    text detection return almost nothing. OPEN keeps only runs long enough
    to be a grid line, so the subsequent CLOSE has nothing but lines to
    reconnect.

    Pure OpenCV; ~10 ms on a 2k×1.5k page.
    """
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(
        gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU,
    )
    h, w = binary.shape

    h_kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT, (max(15, w // 30), 1),
    )
    v_kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT, (1, max(15, h // 40)),
    )

    # 1) Isolate long horizontal / vertical runs. Text is dropped here
    #    because a glyph is far shorter than either kernel.
    horiz = cv2.morphologyEx(binary, cv2.MORPH_OPEN, h_kernel)
    vert = cv2.morphologyEx(binary, cv2.MORPH_OPEN, v_kernel)
    lines = cv2.bitwise_or(horiz, vert)

    # 2) Reconnect genuinely broken borders, PER ORIENTATION.
    #
    #    Closing the OR'd mask with the vertical kernel was the second
    #    version of the disaster above, and it survived several rounds of
    #    testing because it only shows up where rows are tightly packed.
    #    A vertical close bridges gaps up to kernel-height apart within the
    #    same column; on a 2947 px page v_kernel is 73 px tall while
    #    invoice table rows sit 59-60 px apart. So it welded consecutive
    #    horizontal rules into a solid slab over the totals block:
    #    mask fill in that cell went 0.036 -> 0.812, page coverage
    #    0.018 -> 0.094, and the slab painted out the declared total and
    #    the amount in words before OCR ever saw them. The labels to their
    #    left survived, which is why the fields looked like a binding bug.
    #
    #    Closing each orientation with its own kernel keeps the repair (a
    #    line can only be extended along itself) and cannot fill a cell,
    #    because the vertical mask holds no horizontal runs to weld.
    horiz = cv2.morphologyEx(horiz, cv2.MORPH_CLOSE, h_kernel)
    vert = cv2.morphologyEx(vert, cv2.MORPH_CLOSE, v_kernel)
    lines = cv2.bitwise_or(horiz, vert)

    # 3) Thicken by 1px so thin borders survive downsampling into SLANet.
    lines = cv2.dilate(
        lines,
        cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2)),
        iterations=1,
    )

    # 4) Safety valve. If the mask claims an implausible share of the page
    #    there is no usable grid (a photo of a receipt, heavy noise, a
    #    stamp). Painting it would destroy readable text, which is worse
    #    than handing SLANet a slightly broken grid, so return untouched.
    coverage = float(np.count_nonzero(lines)) / float(h * w)
    if coverage > 0.15:
        return img_bgr

    out = img_bgr.copy()
    out[lines > 0] = (0, 0, 0)
    return out


def preprocess(img_bgr: np.ndarray, *, do_deskew: bool = True) -> np.ndarray:
    """Three-stage preprocessing tuned for Vietnamese invoice OCR.

    Pipeline (informed by IGI paper §3.1, Quân KLTN §2.3, Cường KLTN §5):

      1. Salt-and-pepper denoise via 3×3 median blur. Light enough to
         preserve thin table-border edges (the heavy non-local means
         denoise we used to apply blurs borders into the background and
         cascades into SLANet errors).
      2. Deskew by contour-voting median. Robust to broken borders that
         defeat a single-contour fit.
      3. Morphological line restoration. Reconnects broken/thin grid
         borders so SLANet has clean cell boundaries to work with — the
         IGI paper attributes most of their TEDS gap to exactly this.

    Each stage is independently bypassable for ablation in the eval
    chapter: pass do_deskew=False to skip stage 2, and stages 1 and 3 can
    be toggled by editing the calls below.
    """
    # Stage 1: light denoising that preserves edges.
    img_bgr = cv2.medianBlur(img_bgr, 3)

    # Stage 2: contour-voting deskew.
    if do_deskew:
        angle = _deskew_by_contour_voting(img_bgr)
        if abs(angle) > 0.3:
            h, w = img_bgr.shape[:2]
            M = cv2.getRotationMatrix2D((w // 2, h // 2), angle, 1.0)
            img_bgr = cv2.warpAffine(
                img_bgr, M, (w, h),
                flags=cv2.INTER_CUBIC,
                borderMode=cv2.BORDER_REPLICATE,
            )

    # Stage 3: morphological line restoration.
    img_bgr = _restore_table_lines(img_bgr)
    return img_bgr


# --------------------------------------------------------------------------
# Stage 1b: classical grid-line detection (no ML)
# --------------------------------------------------------------------------

def _merge_nearby(positions: List[int], tol: int) -> List[int]:
    """Collapse sorted positions whose gap is < tol into a single midpoint."""
    if not positions:
        return []
    sorted_p = sorted(positions)
    out = [sorted_p[0]]
    for p in sorted_p[1:]:
        if p - out[-1] < tol:
            out[-1] = (out[-1] + p) // 2
        else:
            out.append(p)
    return out


def detect_grid_lines(
    img_bgr: np.ndarray,
    *,
    min_h_line_frac: float = 0.4,
    min_v_line_frac: float = 0.4,
    merge_tol: int = 8,
) -> Tuple[List[int], List[int]]:
    """Find horizontal/vertical grid lines via morphological line extraction.

    Returns (vertical_xs, horizontal_ys) in the image's own coordinate system,
    sorted ascending. Pure OpenCV — fast, deterministic, no ML, no checkpoint.

    Use case: a cropped table region with crisp grid borders (rendered-PDF
    invoices). For phone photos with broken/missing borders the result will
    be sparse — caller should fall back to text-cluster column detection.
    """
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    binary = cv2.adaptiveThreshold(
        gray, 255,
        cv2.ADAPTIVE_THRESH_MEAN_C,
        cv2.THRESH_BINARY_INV,
        15, 5,
    )
    h, w = binary.shape

    # Horizontal: open with a long-and-thin horizontal kernel. Only horizontal
    # strokes longer than min_h_line_frac × image width survive.
    h_k_w = max(20, int(w * min_h_line_frac))
    horiz = cv2.morphologyEx(
        binary, cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_RECT, (h_k_w, 1)),
    )
    # Vertical: same idea, kernel rotated.
    v_k_h = max(20, int(h * min_v_line_frac))
    vert = cv2.morphologyEx(
        binary, cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_k_h)),
    )

    # Each surviving connected component is a line; its bbox center gives us
    # the line's location.
    n_v, _, stats_v, _ = cv2.connectedComponentsWithStats(vert, connectivity=8)
    vert_xs: List[int] = []
    for i in range(1, n_v):
        x, _y, cw, ch, _area = stats_v[i]
        if ch < h * 0.25:
            continue  # too short to be a real grid line
        vert_xs.append(int(x + cw // 2))

    n_h, _, stats_h, _ = cv2.connectedComponentsWithStats(horiz, connectivity=8)
    horiz_ys: List[int] = []
    for i in range(1, n_h):
        _x, y, cw, ch, _area = stats_h[i]
        if cw < w * 0.25:
            continue
        horiz_ys.append(int(y + ch // 2))

    return _merge_nearby(vert_xs, merge_tol), _merge_nearby(horiz_ys, merge_tol)


# --------------------------------------------------------------------------
# Stage 2: table detection — Microsoft Table Transformer (TATR)
# --------------------------------------------------------------------------

class TableDetector:
    """Lazy-loaded TATR. Off-the-shelf, no fine-tune needed."""

    def __init__(self) -> None:
        self._processor = None
        self._model = None

    def _load(self) -> None:
        if self._model is not None:
            return
        import torch
        from transformers import (
            DetrImageProcessor,
            TableTransformerForObjectDetection,
        )
        self._torch = torch
        self._processor = DetrImageProcessor.from_pretrained(
            "microsoft/table-transformer-detection"
        )
        self._model = TableTransformerForObjectDetection.from_pretrained(
            "microsoft/table-transformer-detection"
        )
        self._model.eval()

    def detect(self, img_bgr: np.ndarray, threshold: float = 0.7) -> List[BBox]:
        self._load()
        rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        pil = Image.fromarray(rgb)
        inputs = self._processor(images=pil, return_tensors="pt")
        with self._torch.no_grad():
            outputs = self._model(**inputs)
        results = self._processor.post_process_object_detection(
            outputs, threshold=threshold,
            target_sizes=[pil.size[::-1]],
        )[0]
        bboxes: List[BBox] = []
        for box in results["boxes"].tolist():
            x0, y0, x1, y1 = (int(round(v)) for v in box)
            bboxes.append((x0, y0, x1, y1))
        return bboxes


# --------------------------------------------------------------------------
# Stage 3: text OCR — PaddleOCR detect + VietOCR recognize
# --------------------------------------------------------------------------

class VietnameseOCR:
    """PaddleOCR DBNet for boxes; VietOCR for Vietnamese-aware recognition.

    Cường's thesis confirms PaddleOCR's stock Vietnamese rec is weak,
    so we crop boxes from PaddleOCR det and re-recognize with VietOCR.
    """

    def __init__(self) -> None:
        self._det = None
        self._rec = None

    def _load(self) -> None:
        if self._det is None:
            from paddleocr import PaddleOCR
            self._det = PaddleOCR(
                use_angle_cls=False, lang="en",
                show_log=False, det=True, rec=False,
            )
        if self._rec is None:
            from vietocr.tool.config import Cfg
            from vietocr.tool.predictor import Predictor
            cfg = Cfg.load_config_from_name("vgg_transformer")
            cfg["cnn"]["pretrained"] = False
            cfg["device"] = "cpu"  # bump to "cuda:0" on GPU
            cfg["predictor"]["beamsearch"] = False
            self._rec = Predictor(cfg)

    def extract(self, img_bgr: np.ndarray) -> List[TextLine]:
        self._load()
        # 1. detect text regions
        det_result = self._det.ocr(img_bgr, det=True, rec=False, cls=False)
        if not det_result or not det_result[0]:
            return []
        polys = det_result[0]  # list of 4-point polygons

        lines: List[TextLine] = []
        rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        for poly in polys:
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            x0, x1 = int(min(xs)), int(max(xs))
            y0, y1 = int(min(ys)), int(max(ys))
            if x1 - x0 < 3 or y1 - y0 < 3:
                continue
            crop = rgb[y0:y1, x0:x1]
            text = self._rec.predict(Image.fromarray(crop))
            lines.append(TextLine(bbox=(x0, y0, x1, y1), text=text))
        return lines


# --------------------------------------------------------------------------
# Stage 4: table structure recognition — SLANet (PaddleOCR PP-Structure)
# --------------------------------------------------------------------------

class TableStructureRecognizer:
    """SLANet via PP-Structure. Pretrained on PubTabNet.

    For Vietnamese fine-tuning, swap to a checkpoint trained on Quân's
    dataset (or your own). See README §"Fine-tuning SLANet".
    """

    def __init__(self) -> None:
        self._engine = None

    def _load(self) -> None:
        if self._engine is not None:
            return
        from paddleocr import PPStructure
        self._engine = PPStructure(
            layout=False, table=True, ocr=False,
            show_log=False, lang="en",
        )

    def recognize(self, table_img_bgr: np.ndarray) -> List[TableCell]:
        self._load()
        result = self._engine(table_img_bgr)
        cells: List[TableCell] = []
        for r in result:
            if r.get("type") != "table":
                continue
            res = r.get("res", {})
            cell_bboxes = res.get("cell_bbox") or []
            html = res.get("html") or ""
            # NOTE: parsing HTML <table> back into (row_start, row_end, col_start,
            # col_end) is a small but fiddly job — defer until needed.
            # For the smoke pass we just return cell bboxes; structure
            # parsing lands in week-2 work.
            for i, box in enumerate(cell_bboxes):
                coords = list(box)
                if len(coords) == 4:
                    # PaddleOCR axis-aligned rect: [x0, y0, x1, y1]
                    x0, y0, x1, y1 = coords
                elif len(coords) >= 8:
                    # Polygon: [x0,y0, x1,y0, x1,y1, x0,y1] (or similar).
                    # Take the axis-aligned bounding box of all vertices.
                    xs = coords[0::2]
                    ys = coords[1::2]
                    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
                else:
                    continue
                x0, y0, x1, y1 = (int(v) for v in (x0, y0, x1, y1))
                cells.append(TableCell(
                    row_start=i, row_end=i, col_start=0, col_end=0,
                    bbox=(x0, y0, x1, y1),
                ))
            # only one table per call expected
            break
        return cells


# --------------------------------------------------------------------------
# Stage 5: assemble — assign each text line to the cell it overlaps most
# --------------------------------------------------------------------------

# --------------------------------------------------------------------------
# Text-line ↔ cell assignment
# --------------------------------------------------------------------------
#
# Symmetric IoU is the WRONG metric for "this text line falls inside that
# cell." A small text line inside a large cell yields tiny IoU even when
# the line sits dead-centre in the cell, because the union (and therefore
# the denominator) inflates with the cell's area. The result is that
# spatially large cells are systematically penalised in the assignment
# race — exactly the cell-misalignment failure mode the IJCAI'24 TFLOP
# paper (Khang & Hong) identifies as the dominant TSR error.
#
# The fix, mirroring Cường's KLTN §5.5: assign by the fraction of the
# TEXT LINE'S OWN AREA that falls inside the cell. A text line is
# assigned to a cell when that fraction exceeds CELL_OVERLAP_THRESHOLD;
# ties are broken by largest absolute intersection area.

CELL_OVERLAP_THRESHOLD = 0.20   # Cường §5.5: text lines with ≥20% of
                                # their area inside a cell are assigned.


def _intersection_area(a: BBox, b: BBox) -> int:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    iw = max(0, min(ax1, bx1) - max(ax0, bx0))
    ih = max(0, min(ay1, by1) - max(ay0, by0))
    return iw * ih


def _line_in_cell_fraction(line_bbox: BBox, cell_bbox: BBox) -> float:
    """Return |line ∩ cell| / |line|. Asymmetric: how much of the text
    line falls inside the cell. Always in [0, 1]."""
    lx0, ly0, lx1, ly1 = line_bbox
    line_area = (lx1 - lx0) * (ly1 - ly0)
    if line_area <= 0:
        return 0.0
    return _intersection_area(line_bbox, cell_bbox) / float(line_area)


# Backward-compat shim. Older callers (kie.py, eval harnesses) may still
# import _iou; keep the symmetric IoU available under that name for any
# usage where the symmetric metric is actually wanted.
def _iou(a: BBox, b: BBox) -> float:
    """Symmetric IoU. Use _line_in_cell_fraction for text-to-cell
    assignment; this is preserved for any genuine bbox-vs-bbox use."""
    inter = _intersection_area(a, b)
    if inter == 0:
        return 0.0
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    area_a = (ax1 - ax0) * (ay1 - ay0)
    area_b = (bx1 - bx0) * (by1 - by0)
    return inter / float(area_a + area_b - inter)


def assemble_cells(cells: List[TableCell], lines: List[TextLine]) -> List[TableCell]:
    """Assign each text line to the cell where it most overlaps.

    Metric: |line ∩ cell| / |line| (Cường's KLTN §5.5). A line is
    assigned only if this fraction exceeds CELL_OVERLAP_THRESHOLD. Ties
    are broken by largest absolute intersection area, so when two cells
    each contain ≥20% of the same line, the one containing the bigger
    raw overlap wins.
    """
    by_cell: dict[int, list[TextLine]] = {}
    for line in lines:
        best_idx = -1
        best_frac = 0.0
        best_inter = 0
        for i, cell in enumerate(cells):
            inter = _intersection_area(line.bbox, cell.bbox)
            if inter == 0:
                continue
            lx0, ly0, lx1, ly1 = line.bbox
            line_area = (lx1 - lx0) * (ly1 - ly0)
            frac = inter / float(line_area) if line_area > 0 else 0.0
            if frac < CELL_OVERLAP_THRESHOLD:
                continue
            # Prefer larger fraction; on ties prefer larger absolute overlap.
            if frac > best_frac or (frac == best_frac and inter > best_inter):
                best_frac = frac
                best_inter = inter
                best_idx = i
        if best_idx >= 0:
            by_cell.setdefault(best_idx, []).append(line)
    for i, cell in enumerate(cells):
        ls = sorted(by_cell.get(i, []), key=lambda l: (l.bbox[1], l.bbox[0]))
        cell.text = " ".join(l.text for l in ls).strip()
    return cells


# --------------------------------------------------------------------------
# Top-level orchestrator
# --------------------------------------------------------------------------

class InvoiceOcrPipeline:
    """One instance per process. Models lazy-load on first use."""

    def __init__(self) -> None:
        self.detector = TableDetector()
        self.structurer = TableStructureRecognizer()
        self.text = VietnameseOCR()
        # LLM fallback configuration. Off by default — the pipeline runs
        # deterministically without any LLM dependency. To enable, assign
        # a client implementing llm_extractor.LLMClient.complete().
        self.llm_client = None
        self.llm_threshold = 0.7  # validators.confidence below this triggers LLM

    def run(self, image_path: Path | str) -> OcrResult:
        # Schema-anchored extraction pipeline (replaces the per-provider
        # dispatcher). Two-stage:
        #   1. extractors.schema_extractor.extract() reads tt78_schema.yml
        #      and resolves canonical TT78 fields by label-variant matching.
        #      One extractor, many providers — vocabulary lives in YAML.
        #   2. validators.validate() runs the TT78-regulated cross-checks
        #      (MST checksum, subtotal+VAT=total, amount-in-words ↔ numeric).
        # If validators report low confidence, llm_extractor.extract_with_llm()
        # is called as a long-tail safety net (only when self.llm_client is
        # configured). Provider classifier still runs but only for analytics.
        from extractors.schema_extractor import extract as schema_extract
        from llm_extractor import extract_with_llm
        from provider_classifier import classify_lines
        from validators import validate

        img_path = Path(image_path)
        try:
            pages = _load_image_or_pdf(img_path)
        except Exception as e:
            return OcrResult(
                success=False, confidence=0.0,
                error_message=f"{type(e).__name__}: {e}",
            )
        if not pages:
            return OcrResult(
                success=False, confidence=0.0,
                error_message=f"no readable pages in: {img_path}",
            )
        # First-week scope: process page 1 only. Multi-page invoices are rare;
        # extending this to merge line items across pages is straightforward
        # but out of scope for the smoke pass.
        img_bgr = pages[0]

        # -------- Tier 1: QR code -> canonical TT78 XML --------
        # If the invoice's QR contains decodable XML, we bypass the OCR/KIE
        # path entirely and return the canonical data. Confidence is 1.0
        # because the XML is signed and regulator-defined.
        try:
            from qr_extractor import try_qr_extraction
            qr_data, qr_payloads = try_qr_extraction(img_bgr)
        except Exception as e:
            qr_data, qr_payloads = None, []
        if qr_data is not None:
            import json as _json
            return OcrResult(
                success=True,
                confidence=1.0,
                tier="qr_xml",
                data=qr_data,
                raw_response=_json.dumps({
                    "tier": "qr_xml",
                    "qr_payloads": qr_payloads,
                }, ensure_ascii=False),
            )

        # -------- Tier 3: full OCR + KIE (fallback) --------
        debug = StageDebug()
        try:
            img_bgr = preprocess(img_bgr)
            debug.preprocessed_size = (img_bgr.shape[1], img_bgr.shape[0])

            debug.text_lines = self.text.extract(img_bgr)
            # PaddleOCR emits detections in network order, not reading order.
            # Normalise once here so every downstream consumer (cell assembly,
            # candidate resolution, the debug dump) sees one stable
            # top-to-bottom, left-to-right sequence.
            debug.text_lines.sort(key=lambda tl: (tl.bbox[1], tl.bbox[0]))
            debug.table_bboxes = self.detector.detect(img_bgr)

            cells: List[TableCell] = []
            structurer_error: Optional[str] = None
            if debug.table_bboxes:
                x0, y0, x1, y1 = debug.table_bboxes[0]
                table_crop = img_bgr[y0:y1, x0:x1]
                try:
                    cells = self.structurer.recognize(table_crop)
                    # cell bboxes come back in crop coords — translate to page coords
                    for c in cells:
                        cx0, cy0, cx1, cy1 = c.bbox
                        c.bbox = (cx0 + x0, cy0 + y0, cx1 + x0, cy1 + y0)
                    cells = assemble_cells(cells, debug.text_lines)
                except Exception as se:
                    # Don't let a structurer failure throw away the text_lines
                    # work — KIE can still extract header/footer fields from
                    # text_lines alone.
                    structurer_error = f"{type(se).__name__}: {se}"
                    cells = []
            debug.cells = cells

            # Grid line detection: pick the largest detected table (most
            # likely the line-item table) and pull vertical line x-positions
            # out of it. KIE uses these as authoritative column boundaries
            # when they're available, falling back to header-text bucketing
            # when they aren't.
            column_boundaries: List[int] = []
            grid_table_bbox: Optional[BBox] = None
            if debug.table_bboxes:
                largest = max(
                    debug.table_bboxes,
                    key=lambda b: (b[2] - b[0]) * (b[3] - b[1]),
                )
                gx0, gy0, gx1, gy1 = largest
                grid_crop = img_bgr[gy0:gy1, gx0:gx1]
                v_xs, _h_ys = detect_grid_lines(grid_crop)
                # Translate crop coords -> whole-page coords AND include the
                # table's left/right edges as boundaries — otherwise the
                # leftmost column (typically STT) and rightmost column fall
                # outside every range and headers there can't be labelled.
                column_boundaries = _merge_nearby(
                    [gx0] + [x + gx0 for x in v_xs] + [gx1],
                    tol=8,
                )
                grid_table_bbox = largest

            # Provider classification remains as diagnostics only — the
            # extractor doesn't branch on it any more.
            classification = classify_lines(debug.text_lines)

            # Stage A: schema-anchored extraction.
            region_diagnostics: dict = {}
            data = schema_extract(
                debug.text_lines, debug.cells,
                column_boundaries=column_boundaries,
                diagnostics=region_diagnostics,
            )

            # Stage B: validators.
            validation_report = validate(data)

            # Stage C: LLM fallback when validators flag inconsistency
            # AND a client adapter has been wired in. Without a client,
            # we keep the rule-based output and surface the validation
            # failure for human review.
            llm_diagnostic: Optional[dict] = None
            if (
                validation_report.confidence < self.llm_threshold
                and self.llm_client is not None
            ):
                hint = data.model_dump(mode="json") if hasattr(data, "model_dump") else None
                llm_result = extract_with_llm(
                    debug.text_lines, client=self.llm_client, hint=hint,
                )
                llm_diagnostic = {
                    "invoked": True,
                    "error": llm_result.error,
                }
                if llm_result.data is not None:
                    llm_report = validate(llm_result.data)
                    llm_diagnostic["llm_validation"] = llm_report.to_dict()
                    if llm_report.confidence >= validation_report.confidence:
                        data = llm_result.data
                        validation_report = llm_report
            elif validation_report.confidence < self.llm_threshold:
                llm_diagnostic = {
                    "invoked": False,
                    "reason": "no LLM client configured",
                }

            # Dump all text lines + cells, sorted top-to-bottom by bbox y.
            sorted_lines = sorted(
                debug.text_lines, key=lambda tl: (tl.bbox[1], tl.bbox[0])
            )
            sorted_cells = sorted(
                debug.cells, key=lambda c: (c.bbox[1], c.bbox[0])
            )
            text_samples = [
                {"bbox": list(tl.bbox), "text": tl.text}
                for tl in sorted_lines
            ]
            cell_samples = [
                {"bbox": list(c.bbox), "text": c.text}
                for c in sorted_cells
            ]
            raw = json.dumps({
                "tier": "ocr_kie",
                "qr_payloads_unused": qr_payloads,
                "regions": region_diagnostics,
                "provider": classification.to_dict(),
                "validation": validation_report.to_dict(),
                "llm": llm_diagnostic,
                "preprocessed_size": debug.preprocessed_size,
                "n_text_lines": len(debug.text_lines),
                "n_tables": len(debug.table_bboxes),
                "table_bboxes": [list(b) for b in debug.table_bboxes],
                "n_cells": len(debug.cells),
                "structurer_error": structurer_error,
                "column_boundaries": column_boundaries,
                "grid_table_bbox": list(grid_table_bbox) if grid_table_bbox else None,
                "text_samples": text_samples,
                "cell_samples": cell_samples,
            }, ensure_ascii=False)

            # Final confidence = TT78 validation confidence × extractor-completeness.
            extractor_completeness = _heuristic_confidence(debug, data)
            confidence = round(extractor_completeness * validation_report.confidence, 3)
            return OcrResult(
                success=True,
                confidence=confidence,
                tier="ocr_kie",
                raw_response=raw,
                data=data,
            )
        except Exception as e:  # surface, don't crash the API
            return OcrResult(
                success=False,
                confidence=0.0,
                error_message=f"{type(e).__name__}: {e}",
                raw_response=json.dumps({"stage_debug": str(debug)}, default=str),
            )


def _heuristic_confidence(debug, data):
    """Heuristic until you have a calibrated score.

    Counts how many headline fields the schema-anchored extractor managed
    to fill. Multiplied with the TT78 validator's confidence in pipeline.run
    to produce the final OcrResult.confidence.
    """
    must_have = [
        data.so_hoa_don,
        data.ngay_lap,
        data.tong_tien_thanh_toan,
        (data.nguoi_ban.ma_so_thue if data.nguoi_ban else None),
    ]
    filled = sum(1 for f in must_have if f)
    return 0.4 + 0.15 * filled  # 0.4 -> 1.0

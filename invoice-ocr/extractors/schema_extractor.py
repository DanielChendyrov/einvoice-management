"""
Schema-anchored extractor.

ONE generic extractor for ALL Vietnamese e-invoice templates. The
per-provider modules (misa, bkav, fast, …) are superseded by this one
because their contributions were only ever *label-vocabulary* contributions,
not real algorithmic differences. Provider differences now live in
tt78_schema.yml's `labels:` lists, which any contributor can extend
without writing Python.

Algorithm
---------
For each canonical TT78 field declared in tt78_schema.yml:

  1. Compile its label patterns into a single regex.
  2. Scan text_lines in geometric reading order; for every line whose text
     matches a label, capture what follows the label on the same line as a
     candidate value. If the same-line tail is empty, look for a
     right-neighbor line at similar y-coordinate.
  3. Reject candidates whose value sits outside the field's declared
     `region`. The page is partitioned into header / seller block / buyer
     block / line-items table / totals / footer by the TT78 block captions
     themselves (see `segment_page`), so the seller and buyer blocks can no
     longer claim each other's values.
  4. Filter candidates by the field's `value_pattern` regex.
  5. If the field declares `occurrence: first|second`, pick the Nth
     candidate in geometric reading order; otherwise pick the first.
  6. Apply type-specific normalisation (decimals, dates, percentages).

Fields without explicit labels (e.g. MISA's unlabeled seller name) use an
`unlabeled_fallback` clause that anchors the value relative to another
already-extracted field — typically "the nearest non-label, non-footer
line directly above seller MST."

Line items (`chi_tiet_hang_hoa`) bypass the per-field loop because they
are inherently tabular; the existing kie.py table extractor handles them
unchanged.

Why this beats per-provider modules
-----------------------------------
- Adding a new provider = appending a label string to one field's list.
- The thesis claim is *schema-driven*, not *provider-driven*, so it
  generalises to providers we have never seen.
- Validation (validators.py) runs on the SAME canonical output regardless
  of which provider issued the invoice, because the constraints are
  regulated by TT78.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field as dc_field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import yaml

from schema import OcrInvoiceData, OcrLineItem, OcrBuyerData, OcrSellerData


# Path to the canonical schema. Resolved at import time.
SCHEMA_PATH = Path(__file__).resolve().parent.parent / "tt78_schema.yml"


# --------------------------------------------------------------------------
# Schema loader
# --------------------------------------------------------------------------

class SchemaLoadError(RuntimeError):
    pass


@dataclass(frozen=True)
class FieldSpec:
    """Compiled, immutable representation of one schema field entry."""
    name: str
    canonical_name: str
    field_path: str
    type: str
    region: str
    required: bool
    label_regex: Optional[re.Pattern]
    label_regex_folded: Optional[re.Pattern]
    value_pattern: Optional[re.Pattern]
    occurrence: str            # "first" | "second" | "any"
    wrapped_value: bool        # value may continue on the line(s) below
    unlabeled_fallback: Optional[dict]   # {relative_to, direction}
    raw: dict                  # the full YAML dict, for downstream needs


def _compile_labels(labels: Sequence[str]) -> Optional[re.Pattern]:
    if not labels:
        return None
    # Each label is a Vietnamese-language regex; OR them together.
    return re.compile("|".join(f"(?:{lab})" for lab in labels), re.IGNORECASE)


def _compile_labels_folded(labels: Sequence[str]) -> Optional[re.Pattern]:
    """Accent-insensitive twin of _compile_labels.

    Recognition drops or swaps diacritics on captions far more often than on
    values, because a caption box is usually short and sits in a tight cell:
    "Địa chi" for "Địa chỉ", "Tăng 4" for "Tầng 4". Matching the accented
    pattern alone throws the whole field away even though the value after the
    caption was read perfectly.

    Folding a PATTERN string is safe here because Vietnamese marks never sit
    next to a regex escape: '\s' and '\b' survive untouched, and every label
    in the schema folds to the same length, which is what keeps match offsets
    usable as slice indices into the original line.
    """
    if not labels:
        return None
    folded = [_normalize_accent_insensitive(lab) for lab in labels]
    return re.compile("|".join(f"(?:{lab})" for lab in folded), re.IGNORECASE)


def _compile_value(pattern: Optional[str]) -> Optional[re.Pattern]:
    if not pattern:
        return None
    return re.compile(pattern, re.IGNORECASE)


def load_schema(path: Path = SCHEMA_PATH) -> Dict[str, FieldSpec]:
    """Load and validate tt78_schema.yml. Returns {field_name: FieldSpec}."""
    if not path.exists():
        raise SchemaLoadError(f"schema file not found: {path}")
    with path.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    version = raw.get("schema_version")
    if version != 1:
        raise SchemaLoadError(
            f"unsupported schema_version {version!r} (expected 1)"
        )

    specs: Dict[str, FieldSpec] = {}
    for name, body in (raw.get("fields") or {}).items():
        if body.get("type") == "table":
            specs[name] = FieldSpec(
                name=name,
                canonical_name=body.get("canonical_name", name),
                field_path=body.get("field_path", name),
                type="table",
                region=body.get("region", ""),
                required=bool(body.get("required", False)),
                label_regex=None,
                label_regex_folded=None,
                value_pattern=None,
                occurrence="any",
                wrapped_value=False,
                unlabeled_fallback=None,
                raw=body,
            )
            continue
        specs[name] = FieldSpec(
            name=name,
            canonical_name=body.get("canonical_name", name),
            field_path=body.get("field_path", name),
            type=body.get("type", "str"),
            region=body.get("region", ""),
            required=bool(body.get("required", False)),
            label_regex=_compile_labels(body.get("labels") or []),
            label_regex_folded=_compile_labels_folded(body.get("labels") or []),
            value_pattern=_compile_value(body.get("value_pattern")),
            occurrence=str(body.get("occurrence", "any")),
            wrapped_value=bool(body.get("wrapped_value", False)),
            unlabeled_fallback=body.get("unlabeled_fallback"),
            raw=body,
        )
    return specs


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

_BILINGUAL_PARENS = re.compile(r"\([A-Za-z][A-Za-z .\-/]{2,}\)")


def _strip_bilingual(text: str) -> str:
    """Drop "(English label)" annotations so anchor regex matches uniformly
    across bilingual Bkav templates and Vietnamese-only MISA/FAST templates."""
    return _BILINGUAL_PARENS.sub("", text)


def _normalize_accent_insensitive(s: str) -> str:
    """Lowercase + accent-strip for case-insensitive matching."""
    nfd = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn")


def _search_label(spec: "FieldSpec", text: str) -> Optional[re.Match]:
    """Match a caption exactly first, then accent-insensitively.

    See _compile_labels_folded for why the fallback exists. The length guard
    keeps offsets from a folded string valid against the original; for
    Vietnamese it never trips, but a non-Vietnamese line could fold to a
    different length (e.g. a combining sequence that was already decomposed),
    and slicing with the wrong offsets would silently corrupt the value.
    """
    m = spec.label_regex.search(text)
    if m is not None or spec.label_regex_folded is None:
        return m
    folded = _normalize_accent_insensitive(text)
    if len(folded) != len(text):
        return None
    return spec.label_regex_folded.search(folded)


def _vn_to_decimal(s: Optional[str]) -> Optional[Decimal]:
    """Parse a Vietnamese-formatted number string into a Decimal.

    Conventions: "." is thousand separator, "," is decimal. We also accept
    pure "."-separated thousands like "13.714.560" (treated as integer).
    """
    if not s:
        return None
    m = re.search(r"[-+]?\d{1,3}(?:[.\s,]\d{3})*(?:[.,]\d+)?", s)
    if not m:
        return None
    raw = m.group(0).replace(" ", "")
    if "," in raw and "." in raw:
        # Whichever appears LAST is the decimal separator.
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        head, _, tail = raw.rpartition(",")
        raw = head.replace(",", "") + ("." + tail if len(tail) != 3 else tail)
    else:
        raw = raw.replace(".", "")
    try:
        return Decimal(raw)
    except InvalidOperation:
        return None


def _parse_percentage(s: Optional[str]) -> Optional[float]:
    if not s:
        return None
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%?", s)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", "."))
    except ValueError:
        return None


# --------------------------------------------------------------------------
# Region segmentation
# --------------------------------------------------------------------------
# tt78_schema.yml declares a `region` for every field ("header", "seller_block",
# "buyer_block", "line_items_table", "totals", "footer"). That declaration used
# to be documentation only: the extractor resolved "which occurrence of this
# label is the right one" with the `occurrence: first|second` counter alone,
# a positional guess that has no notion of *which block of the invoice* the
# candidate came from. Seller and buyer blocks both carry an "Mã số thuế" and
# an "Địa chỉ", so nothing except their order in the candidate list separated
# them — which is how a buyer's tax code could come out as the seller's.
#
# This section turns the region declaration into a real constraint. The page
# is partitioned by the TT78 block captions themselves, which stays
# provider-agnostic by construction: the anchors are the same vocabulary the
# schema already matches, not per-provider layout coordinates.

_REGION_ORDER = (
    "header",
    "seller_block",
    "buyer_block",
    "line_items_table",
    "totals",
    "footer",
)

# Each anchor marks the FIRST line of its block, searched top-to-bottom and
# required to lie below the previous block's anchor so the partition is
# monotonic (the "Người mua hàng" signature caption near the bottom cannot be
# mistaken for the buyer block, because the buyer block already started
# higher up).
_BLOCK_ANCHORS = (
        # A block caption is a LABEL, so it is followed by a colon. That is what
    # separates the seller/buyer block captions from the signature-area
    # captions printed at the bottom of the page ("Nguoi ban hang", "Nguoi mua
    # hang" with no colon), which would otherwise open a bogus block low on the
    # page and swallow every real block above it.
    ("seller_block", re.compile(
        r"(?:đơn\s*vị\s*bán|tên\s*đơn\s*vị\s*bán|tên\s*người\s*bán|người\s*bán(?:\s*hàng)?|seller)\s*[:(]",
        re.IGNORECASE)),
    ("buyer_block", re.compile(
        r"(?:người\s*mua(?:\s*hàng)?|họ\s*tên\s*người\s*mua(?:\s*hàng)?|đơn\s*vị\s*mua(?:\s*hàng)?|tên\s*đơn\s*vị|khách\s*hàng|buyer|company\s*name)\s*[:(]",
        re.IGNORECASE)),
    ("line_items_table", re.compile(
        r"(\bstt\b|số\s*tt|tên\s*hàng\s*h[oó]a|tên\s*sản\s*phẩm|diễn\s*giải|\bđvt\b|đơn\s*vị\s*tính)",
        re.IGNORECASE)),
    ("totals", re.compile(
        r"(cộng\s*tiền\s*hàng|tổng\s*tiền\s*hàng|tổng\s*cộng|tổng\s*tiền\s*thanh\s*toán"
        r"|tiền\s*thuế\s*gtgt|thuế\s*suất|số\s*tiền\s*viết\s*bằng\s*chữ|bằng\s*chữ"
        r"|amount\s*in\s*words)",
        re.IGNORECASE)),
    ("footer", re.compile(
        r"(người\s*bán\s*hàng|người\s*mua\s*hàng|ký\s*điện\s*tử|đã\s*được\s*ký"
        r"|tra\s*cứu|https?://|www\.|phần\s*mềm)",
        re.IGNORECASE)),
)


@dataclass
class PageRegions:
    """Vertical partition of page 1 into TT78 information blocks."""

    # Sorted ascending by y. The first entry is always the header at y=0.
    boundaries: List[tuple] = dc_field(default_factory=lambda: [(0.0, "header")])
    # Region name -> the y of the caption line that opened it (diagnostics).
    anchors: Dict[str, float] = dc_field(default_factory=dict)

    def region_of(self, bbox) -> str:
        """Region containing the vertical centre of `bbox`."""
        y = (bbox[1] + bbox[3]) / 2.0
        name = "header"
        for boundary_y, boundary_name in self.boundaries:
            if y >= boundary_y:
                name = boundary_name
            else:
                break
        return name

    def to_dict(self) -> dict:
        return {
            "boundaries": [[round(y, 1), n] for y, n in self.boundaries],
            "anchors": {k: round(v, 1) for k, v in self.anchors.items()},
        }


def segment_page(text_lines: Sequence) -> PageRegions:
    """Partition the page into TT78 blocks from the caption lines.

    Boundaries are shifted up by ~1.2 line heights because a block caption
    sits level with the first value of its block, and value lines legitimately
    start a few pixels above the caption (e.g. Bkav prints the seller name
    slightly higher than its "Đơn vị bán" label).
    """
    regions = PageRegions()
    lines = sorted(text_lines, key=lambda ln: (ln.bbox[1], ln.bbox[0]))
    if not lines:
        return regions

    heights = sorted(
        ln.bbox[3] - ln.bbox[1] for ln in lines if ln.bbox[3] - ln.bbox[1] > 2
    )
    median_h = heights[len(heights) // 2] if heights else 24.0
    margin = 1.2 * median_h

    previous_y = -1.0
    for region_name, pattern in _BLOCK_ANCHORS:
        anchor_y: Optional[float] = None
        for line in lines:
            if line.bbox[1] <= previous_y:
                continue
            if pattern.search(_strip_bilingual(line.text)):
                anchor_y = float(line.bbox[1])
                break
        if anchor_y is None:
            continue
        start = max(0.0, anchor_y - margin)
        if start <= regions.boundaries[-1][0]:
            continue
        regions.boundaries.append((start, region_name))
        regions.anchors[region_name] = anchor_y
        previous_y = anchor_y
    return regions


# --------------------------------------------------------------------------
# Candidate search
# --------------------------------------------------------------------------

@dataclass
class Candidate:
    text: str           # the captured value substring
    bbox: tuple         # bbox of the source line
    line_index: int     # reading-order position
    match_kind: str     # "label_same_line" | "label_right_neighbor" | "unlabeled_fallback"


# Free-standing Vietnamese verbose date phrase, used when an invoice prints
# only "Ngày X tháng Y năm Z" without an "Ngày lập:" label (Bkav, some FAST).
_VN_VERBOSE_DATE = re.compile(
    r"ngày\s+\d{1,2}\s+tháng\s+\d{1,2}\s+năm\s+\d{2,4}",
    re.IGNORECASE,
)


def _find_self_anchored_date(text_lines: Sequence) -> List[Candidate]:
    """Fallback for `type: date_phrase` fields: scan every line for the
    verbose Vietnamese date pattern. The pattern IS the value, so there is
    no preceding label to capture."""
    out: List[Candidate] = []
    for i, line in enumerate(text_lines):
        clean = _strip_bilingual(line.text)
        # Collapse runs of whitespace introduced by stripping "(day)" / "(month)".
        collapsed = re.sub(r"\s+", " ", clean).strip()
        m = _VN_VERBOSE_DATE.search(collapsed)
        if m:
            out.append(Candidate(
                text=m.group(0),
                bbox=line.bbox,
                line_index=i,
                match_kind="self_anchored",
            ))
    out.sort(key=lambda c: c.line_index)
    return out


def _median_line_height(text_lines: Sequence) -> float:
    heights = sorted(ln.bbox[3] - ln.bbox[1] for ln in text_lines if ln.bbox[3] > ln.bbox[1])
    if not heights:
        return 40.0
    return float(heights[len(heights) // 2])


def _x_overlap_ratio(a, b) -> float:
    """Share of the narrower box covered by the intersection, 0..1."""
    lo, hi = max(a[0], b[0]), min(a[2], b[2])
    if hi <= lo:
        return 0.0
    narrower = min(a[2] - a[0], b[2] - b[0])
    return (hi - lo) / narrower if narrower > 0 else 0.0


def _mid_y(box) -> float:
    return (box[1] + box[3]) / 2.0


def _stacked_below(line, text_lines: Sequence, line_h: float):
    """The line continuing this one on the next baseline, in the same column.

    Narrow table cells wrap a label over two lines ("Thuế" / "suất"), so the
    label regex cannot see it on either line alone.

    Distances are measured between line CENTRES. OCR boxes are often taller
    than their glyph row and overlap the next line by a few pixels, so an
    edge-to-edge test wrongly rejects a genuine continuation that sits 40px
    away on a 43px line grid.
    """
    best = None
    y = _mid_y(line.bbox)
    for other in text_lines:
        if other is line:
            continue
        d = _mid_y(other.bbox) - y
        if d <= line_h * 0.3 or d > line_h * 1.5:
            continue
        if _x_overlap_ratio(line.bbox, other.bbox) < 0.5:
            continue
        key = (abs(d), other.bbox[1], other.bbox[0])
        if best is None or key < best[0]:
            best = (key, other)
    return best[1] if best else None


def _value_below(line, text_lines: Sequence, line_h: float):
    """Nearest line under the label, inside the label column.

    A totals grid prints the figure UNDER the header cell, not beside it: on
    FAST the header row sits about 60px above the figure row, which the 14px
    right-neighbour rule can never reach. Centres again, for the reason above.
    """
    best = None
    y = _mid_y(line.bbox)
    for other in text_lines:
        if other is line:
            continue
        d = _mid_y(other.bbox) - y
        if d <= line_h * 0.5 or d > line_h * 3.2:
            continue
        if _x_overlap_ratio(line.bbox, other.bbox) < 0.5:
            continue
        key = (abs(d), other.bbox[1], other.bbox[0])
        if best is None or key < best[0]:
            best = (key, other)
    return best[1] if best else None


def _wrapped_below(value_bbox, value_line, text_lines, line_h, *, max_lines: int = 2):
    """Lines that continue a wrapped cell value BELOW its first line.

    A narrow totals cell prints the amount in words over two or three lines:

        Mot tram muoi bon trieu, hai tram muoi ba
        nghin, bay tram nam muoi dong chan

    Binding the right-neighbour box alone therefore returns a value cut
    mid-phrase ("... hai tram muoi ba"), which is what the field scored as a
    near-miss on 7 of 11 invoices.

    Two independent guards keep this from swallowing the next field. A
    continuation must (a) start within half a line height of the value's
    bottom edge, and (b) share at least half the x-band of the narrower of
    the two boxes. On these pages the following caption ("Nguoi mua hang")
    fails both: it is 30-37 px lower AND sits in a different x band. A line
    ending in ":" is refused as well, since that is a caption by shape.
    """
    x0, _y0, x1, y1 = value_bbox
    used = {id(value_line)}
    out = []
    for _ in range(max_lines):
        best = None
        for line in text_lines:
            if id(line) in used:
                continue
            lx0, ly0, lx1, ly1 = line.bbox
            gap = ly0 - y1
            if gap > 0.5 * line_h or ly1 <= y1:
                continue
            overlap = min(x1, lx1) - max(x0, lx0)
            narrower = min(x1 - x0, lx1 - lx0)
            if narrower <= 0 or overlap < 0.5 * narrower:
                continue
            if line.text.strip().endswith(":"):
                continue
            key = (abs(gap), ly0, lx0)
            if best is None or key < best[0]:
                best = (key, line)
        if best is None:
            break
        line = best[1]
        used.add(id(line))
        out.append(line)
        x0, _y0, x1, y1 = line.bbox
    return out


def _find_candidates(
    text_lines: Sequence,
    spec: FieldSpec,
    regions: Optional[PageRegions] = None,
    region_excluded: Optional[List[str]] = None,
) -> List[Candidate]:
    """Scan text_lines for occurrences of any of spec's labels; collect
    value candidates (same-line tail or right neighbor).

    Candidates are numbered by their position in GEOMETRIC reading order, not
    by their position in the incoming list. PaddleOCR returns detections in
    network order, so numbering by input index made `occurrence:
    first|second` depend on the OCR backend's internal ordering: the same
    invoice could resolve a field differently between two runs of the same
    file. Geometric numbering makes this function a pure function of the
    *set* of lines, so the result is reproducible by construction.

    When `regions` is supplied a candidate is accepted only if the value's
    own bbox falls inside the field's declared `region`. Rejected candidates
    are appended to `region_excluded` for diagnostics.
    """
    if spec.label_regex is None:
        return []

    candidates: List[Candidate] = []
    ordered = sorted(enumerate(text_lines), key=lambda t: (t[1].bbox[1], t[1].bbox[0]))
    position = {id(line): pos for pos, (_, line) in enumerate(ordered)}
    cleaned_lines = [(position[id(ln)], ln, _strip_bilingual(ln.text)) for _, ln in ordered]

    line_h = _median_line_height(text_lines)
    for pos, line, clean in cleaned_lines:
        m = _search_label(spec, clean)
        label_line = line
        label_text = clean
        merged = False
        if m is None and spec.type in ("decimal", "percentage"):
            # A wrapped cell header ("Thuế" / "suất") is one label across two
            # lines. Retry against the vertical join before giving up.
            under = _stacked_below(line, text_lines, line_h)
            if under is not None:
                joined = clean + " " + _strip_bilingual(under.text).strip()
                m2 = _search_label(spec, joined)
                if m2 is not None and m2.end() > len(clean):
                    m = m2
                    label_line = under
                    label_text = joined
                    merged = True
        if m is None:
            continue
        # "Mau so: 1" prints the FORM/template number in the same header
        # band as "So: 123". A label preceded by "mau" is describing the
        # template, never a value, so it must not open a candidate.
        if label_text[:m.start()].rstrip().lower().endswith("mẫu"):
            continue
        # 1) same-line tail after the label
        tail = label_text[m.end():].strip(" :|.-")
        candidate: Optional[Candidate] = None
        if tail:
            candidate = Candidate(
                text=tail, bbox=label_line.bbox,
                line_index=position[id(label_line)],
                match_kind="label_same_line",
            )
        else:
            # 2a) A label that needed two stacked lines to match is a wrapped
            # table-cell header, so its value sits in the column BELOW it. The
            # right-neighbour rule would otherwise steal the next header cell,
            # which is what "Thuế suất" did before this branch existed.
            if merged and spec.type in ("decimal", "percentage"):
                under = _value_below(label_line, text_lines, line_h)
                if under is not None:
                    candidate = Candidate(
                        text=_strip_bilingual(under.text).strip(),
                        bbox=under.bbox,
                        line_index=position[id(under)],
                        match_kind="label_below",
                    )
        if candidate is None:
            # 2) right-neighbor: another line at similar y, to the right
            y_mid = (label_line.bbox[1] + label_line.bbox[3]) / 2
            best: Optional[tuple] = None  # (distance, y, x)
            best_line = None
            for other in text_lines:
                if other is label_line:
                    continue
                oy_mid = (other.bbox[1] + other.bbox[3]) / 2
                if other.bbox[0] > label_line.bbox[2] and abs(oy_mid - y_mid) < 14:
                    key = (other.bbox[0] - label_line.bbox[2], other.bbox[1], other.bbox[0])
                    if best is None or key < best:
                        best = key
                        best_line = other
            if best_line is not None:
                neighbor = best_line
                value_text = _strip_bilingual(neighbor.text).strip()
                if spec.wrapped_value:
                    # The cell wraps: append the continuation line(s) below so
                    # the field is not returned cut mid-phrase.
                    for cont in _wrapped_below(
                        neighbor.bbox, neighbor, text_lines, line_h,
                    ):
                        value_text += " " + _strip_bilingual(cont.text).strip()
                candidate = Candidate(
                    text=value_text,
                    bbox=neighbor.bbox,
                    # The value position decides reading order, not the label one.
                    line_index=position[id(neighbor)],
                    match_kind="label_right_neighbor",
                )
            elif spec.type in ("decimal", "percentage"):
                # 3) below-neighbor: grid cells print the figure UNDER the
                # header. Restricted to numeric fields so a label can never
                # bind the next row caption as if it were a value.
                under = _value_below(label_line, text_lines, line_h)
                if under is not None:
                    candidate = Candidate(
                        text=_strip_bilingual(under.text).strip(),
                        bbox=under.bbox,
                        line_index=position[id(under)],
                        match_kind="label_below",
                    )
        if candidate is None:
            continue
        # 3) region gate: the value must live in the declared block.
        if regions is not None and spec.region:
            if regions.region_of(candidate.bbox) != spec.region:
                if region_excluded is not None:
                    region_excluded.append(candidate.text[:60])
                continue
        candidates.append(candidate)
    # Sort by reading order so occurrence:first/second works deterministically.
    candidates.sort(key=lambda c: c.line_index)
    return candidates


def _filter_by_value_pattern(
    candidates: List[Candidate], spec: FieldSpec,
) -> List[Candidate]:
    pool = candidates
    if spec.type in ("decimal", "percentage"):
        # A number field must bind a number. Without this, a label line such as
        # "Tổng tiền thanh toán bằng chữ" hands its own caption to the decimal
        # parser, which returns None and hides the real cause.
        pool = [c for c in pool if any(ch.isdigit() for ch in c.text)]
    if spec.value_pattern is None:
        return pool
    out: List[Candidate] = []
    for c in pool:
        # The value_pattern often expects a "clean" extracted value, but
        # OCR'd same-line tails may carry trailing labels for adjacent fields
        # ("5% Tiền thuế GTGT (VAT amount): 1.209.548"). Extract the first
        # token that matches.
        m = spec.value_pattern.search(c.text)
        if m:
            out.append(Candidate(
                text=m.group(0),
                bbox=c.bbox,
                line_index=c.line_index,
                match_kind=c.match_kind,
            ))
    return out


def _pick_best(
    candidates: List[Candidate],
    spec: FieldSpec,
    region_scoped: bool = False,
) -> Optional[str]:
    if not candidates:
        return None
    # occurrence: first|second exists to tell the seller block from the
    # buyer block when both live in one flat candidate list (both print
    # a "Ma so thue" and a "Dia chi"). Once the region gate has already
    # restricted the list to the field own block, the first in-region
    # match is the right one and the counter must not be applied again.
    if region_scoped:
        # The shortcut above holds only while the gate is unambiguous. It is
        # not: segment_page places a block boundary a margin ABOVE the block
        # caption, so a line from the previous block can end up inside this
        # one (1C26TAD: the seller address line spans 414-455 across the
        # buyer boundary at 427). That leak once hid behind diacritics --
        # only one of the two identical "Dia chi" captions matched -- and
        # surfaced as soon as captions were matched accent-insensitively.
        # So when the scoped list still holds more than one candidate, honour
        # the declared occurrence rather than silently taking the first.
        if spec.occurrence == "second" and len(candidates) >= 2:
            return candidates[1].text
        return candidates[0].text
    if spec.occurrence == "first":
        return candidates[0].text
    if spec.occurrence == "second":
        return candidates[1].text if len(candidates) >= 2 else None
    # default: first acceptable candidate
    return candidates[0].text


def _coerce_value(text: Optional[str], spec: FieldSpec) -> Any:
    if text is None:
        return None
    if spec.type == "decimal":
        return _vn_to_decimal(text)
    if spec.type == "percentage":
        return _parse_percentage(text)
    if spec.type == "date_phrase":
        return _normalize_date_phrase(text)
    # str / hash / etc.: return cleaned text
    return text.strip()


def _normalize_date_phrase(s: str) -> str:
    """Coerce verbose Vietnamese dates "Ngày 12 tháng 01 năm 2026" to
    "12/01/2026" while leaving already-numeric dates alone. Keeps the
    string in the schema's `ngay_lap: str` slot — downstream consumers
    parse to a real datetime."""
    m = re.search(
        r"ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{2,4})",
        s, re.IGNORECASE,
    )
    if m:
        d, mo, y = m.group(1), m.group(2), m.group(3)
        return f"{int(d):02d}/{int(mo):02d}/{y}"
    return s.strip()


# --------------------------------------------------------------------------
# Unlabeled fallback (seller name)
# --------------------------------------------------------------------------

_HEADER_METADATA_KEYWORDS = (
    "hóa đơn", "vat invoice", "mẫu số", "ký hiệu",
    "ngày", "số:", "mã cqt", "mã cọt",
    "contractionalization",
)

_FOOTER_KEYWORDS = (
    "phần mềm", "phan mem",
    "misa", "meinvoice", "vnpt", "viettel-ca",
    "tra cứu", "tra cuu", "website",
    "https://", "http://", "www.",
)


def _is_footer(text: str) -> bool:
    low = text.lower()
    return any(kw in low for kw in _FOOTER_KEYWORDS)


def _is_header_metadata(text: str) -> bool:
    low = text.lower()
    return any(kw in low for kw in _HEADER_METADATA_KEYWORDS)


def _apply_unlabeled_fallback(
    spec: FieldSpec,
    text_lines: Sequence,
    extracted_so_far: Dict[str, Any],
) -> Optional[str]:
    fb = spec.unlabeled_fallback or {}
    rel_to = fb.get("relative_to")
    direction = fb.get("direction", "above")
    if not rel_to:
        return None
    anchor_value = extracted_so_far.get(rel_to)
    if not anchor_value:
        return None
    # Find the line that contains the anchor value (e.g. the seller MST).
    # Several lines can contain the anchor value (e.g. a seller MST that
    # OCR also picked up inside the buyer block). Take the topmost match
    # in geometric order so the anchor cannot depend on detection order.
    anchor_matches = [ln for ln in text_lines if str(anchor_value) in ln.text]
    if not anchor_matches:
        return None
    anchor_matches.sort(key=lambda ln: (ln.bbox[1], ln.bbox[0]))
    anchor_y: int = anchor_matches[0].bbox[1]

    def acceptable(line) -> bool:
        text = line.text.strip()
        if len(text) < 4:
            return False
        # Lines with label-like prefixes (anything ending in ':' near the
        # start) aren't candidate names — they're labels for values elsewhere.
        if ":" in text[:30]:
            return False
        if _is_header_metadata(text):
            return False
        if _is_footer(text):
            return False
        return True

    if direction == "above":
        above = [l for l in text_lines if l.bbox[1] < anchor_y - 5 and acceptable(l)]
        if not above:
            return None
        above.sort(key=lambda l: anchor_y - l.bbox[1])  # closest above
        return above[0].text.strip()
    if direction == "below":
        below = [l for l in text_lines if l.bbox[1] > anchor_y + 5 and acceptable(l)]
        if not below:
            return None
        below.sort(key=lambda l: l.bbox[1] - anchor_y)
        return below[0].text.strip()
    return None


# --------------------------------------------------------------------------
# Public entry point
# --------------------------------------------------------------------------

# Module-level cache so we don't reload yaml on every call.
_SCHEMA_CACHE: Optional[Dict[str, FieldSpec]] = None


def _schema() -> Dict[str, FieldSpec]:
    global _SCHEMA_CACHE
    if _SCHEMA_CACHE is None:
        _SCHEMA_CACHE = load_schema()
    return _SCHEMA_CACHE


def extract(
    text_lines: list,
    cells: list,
    column_boundaries: Optional[List[int]] = None,
    diagnostics: Optional[dict] = None,
) -> OcrInvoiceData:
    """Schema-driven extraction. Reads tt78_schema.yml and returns
    OcrInvoiceData.

    When diagnostics is provided it is populated with the page partition, the
    fields whose region gate found no candidate, and the candidates the gate
    rejected. The pipeline copies it into raw_response so region behaviour is
    auditable per invoice.
    """
    specs = _schema()
    regions = segment_page(text_lines)
    flat: Dict[str, Any] = {}
    region_fallback: List[str] = []
    region_excluded: Dict[str, List[str]] = {}

    # First pass: simple labelled fields with unique labels.
    for name, spec in specs.items():
        if spec.type == "table":
            continue
        excluded: List[str] = []
        gate_applied = regions is not None and bool(spec.region)
        cands = _find_candidates(text_lines, spec, regions, excluded)
        cands = _filter_by_value_pattern(cands, spec)
        if not cands and excluded:
            # The label occurred, but only outside the declared region.
            # Fall back to the whole page rather than lose the field, and
            # record that the gate could not apply here.
            region_fallback.append(name)
            gate_applied = False
            cands = _filter_by_value_pattern(
                _find_candidates(text_lines, spec), spec,
            )
        elif excluded:
            region_excluded[name] = excluded[:4]
        # date_phrase fields can self-anchor on a free-standing "Ngày X
        # tháng Y năm Z" — useful when the invoice omits the "Ngày lập:" label.
        if not cands and spec.type == "date_phrase":
            cands = _find_self_anchored_date(text_lines)
        picked = _pick_best(cands, spec, region_scoped=gate_applied)
        flat[name] = _coerce_value(picked, spec)

    if diagnostics is not None:
        diagnostics["regions"] = regions.to_dict()
        diagnostics["region_fallback_fields"] = region_fallback
        diagnostics["region_excluded_candidates"] = region_excluded

    # Second pass: unlabeled fallbacks (e.g. seller name from MST line).
    for name, spec in specs.items():
        if flat.get(name) is not None or not spec.unlabeled_fallback:
            continue
        fallback = _apply_unlabeled_fallback(spec, text_lines, flat)
        if fallback is not None:
            flat[name] = _coerce_value(fallback, spec)

    # Line items use the existing kie machinery for now.
    from kie import _extract_line_items  # type: ignore
    chi_tiet = _extract_line_items(text_lines, cells, column_boundaries)

    return _build_invoice_data(flat, chi_tiet)


def _build_invoice_data(
    flat: Dict[str, Any],
    line_items: List[OcrLineItem],
) -> OcrInvoiceData:
    """Map flat {field_name: value} into the nested OcrInvoiceData shape."""

    def take(name: str) -> Any:
        return flat.get(name)

    nguoi_ban = None
    if any(take(k) for k in ("nguoi_ban.ten", "nguoi_ban.ma_so_thue", "nguoi_ban.dia_chi")):
        nguoi_ban = OcrSellerData(
            ten=take("nguoi_ban.ten"),
            ma_so_thue=take("nguoi_ban.ma_so_thue"),
            dia_chi=take("nguoi_ban.dia_chi"),
        )

    nguoi_mua = None
    if any(take(k) for k in (
        "nguoi_mua.ten", "nguoi_mua.ten_nguoi_mua",
        "nguoi_mua.ma_so_thue", "nguoi_mua.dia_chi",
    )):
        nguoi_mua = OcrBuyerData(
            ten=take("nguoi_mua.ten"),
            ten_nguoi_mua=take("nguoi_mua.ten_nguoi_mua"),
            ma_so_thue=take("nguoi_mua.ma_so_thue"),
            dia_chi=take("nguoi_mua.dia_chi"),
        )

    return OcrInvoiceData(
        ky_hieu_hoa_don=take("ky_hieu_hoa_don"),
        so_hoa_don=take("so_hoa_don"),
        ngay_lap=take("ngay_lap"),
        hinh_thuc_thanh_toan=take("hinh_thuc_thanh_toan"),
        nguoi_ban=nguoi_ban,
        nguoi_mua=nguoi_mua,
        chi_tiet_hang_hoa=line_items,
        tong_tien_chua_thue=take("tong_tien_chua_thue"),
        thue_suat=take("thue_suat"),
        tien_thue_gtgt=take("tien_thue_gtgt"),
        tong_tien_thanh_toan=take("tong_tien_thanh_toan"),
        so_tien_bang_chu=take("so_tien_bang_chu"),
    )

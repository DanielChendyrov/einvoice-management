"""
Key Information Extraction (KIE) — invoice-specific layer.

The published works (TATR + SLANet + Surya/PaddleOCR) stop at "table of cells
with text in them." This module is the gap filler: it turns those cells +
loose text lines into a structured `OcrInvoiceData` matching the .NET DTO.

Strategy (rule-based, week-2 work):
    - Header / footer fields (seller, buyer, MST, ngày lập, totals) live OUTSIDE
      the table. Find them via keyword anchoring on `text_lines`.
    - Line items live INSIDE the table. Find the header row of the table by
      matching column headers like "STT", "Tên hàng hóa", "Đơn giá",
      "Thành tiền", then read each subsequent row.

This file is deliberately a SKELETON. Each function has a clear contract and
a TODO showing the simplest reasonable implementation. Fill in incrementally
as you accumulate sample invoices to test against.
"""
from __future__ import annotations

import re
from typing import Iterable, List, Optional

from pipeline import TableCell, TextLine
from schema import OcrInvoiceData, OcrLineItem, OcrBuyerData, OcrSellerData


# --------------------------------------------------------------------------
# Vietnamese tax-invoice anchor terms
# --------------------------------------------------------------------------

ANCHORS_MST = [
    r"mã\s*số\s*thuế", r"\bmst\b",
]
# "Ngày lập" on TT78 GTGT invoices; "Ngày bán" / "Ngày xuất" on retail receipts.
ANCHORS_DATE = [
    r"ngày\s*lập", r"ngày\s*bán", r"ngày\s*xuất",
    r"ngày,?\s*tháng,?\s*năm",
]
# Full Vietnamese date phrase as a self-contained match. Returned verbatim
# rather than via _find_anchor_value because the value IS the match.
_VN_DATE_PATTERN = re.compile(
    r"ngày\s+\d{1,2}\s+tháng\s+\d{1,2}\s+năm\s+\d{2,4}",
    re.IGNORECASE,
)
ANCHORS_INVOICE_NUMBER = [
    r"số\s*hóa\s*đơn", r"số\s*hđ", r"\bso\s*hd\b", r"số\s*:",
]
ANCHORS_INVOICE_SYMBOL = [
    r"ký\s*hiệu",
]
# Order matters: most specific first, fallback is plain "tổng cộng".
ANCHORS_TOTAL = [
    r"tổng\s*cộng\s*tiền\s*thanh\s*toán",
    r"tổng\s*tiền\s*thanh\s*toán",
    r"tổng\s*cộng",
]
# Subtotal: TT78 says "Cộng tiền hàng"; receipts say "Tổng tiền hàng".
ANCHORS_SUBTOTAL = [
    r"cộng\s*tiền\s*hàng",
    r"tổng\s*tiền\s*hàng",
]
ANCHORS_VAT_RATE = [
    r"thuế\s*suất\s*gtgt", r"thuế\s*suất",
]
ANCHORS_VAT_AMOUNT = [
    r"tiền\s*thuế\s*gtgt", r"tiền\s*thuế",
]
ANCHORS_AMOUNT_IN_WORDS = [
    r"số\s*tiền\s*viết\s*bằng\s*chữ", r"bằng\s*chữ",
]
# Buyer name (individual) appears on both formats.
# IMPORTANT: include the trailing "hàng" in the TT78 phrase, otherwise the
# regex matches only up to "người mua" and leaves "hàng:" as the value.
ANCHORS_BUYER_NAME = [
    r"khách\s*hàng",
    r"họ\s*tên\s*người\s*mua\s*hàng",
    r"họ\s*tên\s*người\s*mua",
]
ANCHORS_BUYER_COMPANY = [
    r"tên\s*đơn\s*vị", r"đơn\s*vị\s*mua",
]
ANCHORS_PAYMENT_METHOD = [
    r"hình\s*thức\s*thanh\s*toán",
]
# "Địa chỉ" appears twice on TT78 invoices (seller, then buyer) and at most
# once on retail receipts (seller). Disambiguate by reading order.
ANCHORS_ADDRESS = [r"địa\s*chỉ"]

# Lines that look like header metadata (title strip, invoice ID block) —
# should NOT be considered as candidate seller names even when they're
# unlabeled near the top of the invoice.
_HEADER_METADATA_KEYWORDS = (
    "hóa đơn", "vat invoice", "mẫu số", "ký hiệu",
    "ngày", "số:", "mã cqt", "mã cọt",
    "contractionalization",  # OCR fuzz on the top banner
)

# Bare invoice-number patterns (when there's no "Số hóa đơn:" label).
# Vietnamese receipt formats commonly use "HD<digits>" or similar prefixes.
# Also accept OCR-confused 'O' instead of '0' inside the digit run.
_BARE_INVOICE_PATTERNS = [
    re.compile(r"\bHD[O0][O0\d]{3,}\b"),
    # Dropped the bare \d{7,} fallback — it was matching phone numbers
    # and account numbers as "invoice numbers". TT78 invoices always have
    # a labelled "Số:" so the anchor path catches them; retail receipts
    # use HD-prefix.
]

LINE_ITEM_HEADERS = {
    "stt":           [r"\bstt\b", r"số\s*tt"],
    "ten_hang_hoa":  [r"tên\s*hàng\s*hóa", r"tên\s*hàng\s*hoá", r"tên\s*sản\s*phẩm"],
    "don_vi_tinh":   [r"đơn\s*vị\s*tính", r"đvt"],
    "so_luong":      [r"số\s*lượng"],
    "don_gia":       [r"đơn\s*giá"],
    "thanh_tien":    [r"thành\s*tiền"],
}


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _norm(s: str) -> str:
    return s.lower().strip()


def _matches_any(text: str, patterns: Iterable[str]) -> bool:
    n = _norm(text)
    return any(re.search(p, n) for p in patterns)


# Bilingual e-invoices (Bkav, MeInvoice, etc.) annotate every Vietnamese
# label with an English translation in parentheses, e.g.:
#   "Ký hiệu (Serial No): 1C26TAA"
#   "Đơn vị bán (Seller):"
#   "Địa chỉ (Address): Số 93 Hồ Bá Kiện..."
# Strip those before running anchor regex so "Ký hiệu" / "Số :" / "Địa chỉ:"
# match the way they would on a Vietnamese-only invoice.
_BILINGUAL_PARENS = re.compile(r"\([A-Za-z][^)]*\)")


def _strip_bilingual(text: str) -> str:
    return _BILINGUAL_PARENS.sub("", text)


def _find_anchor_value(
    lines: List[TextLine],
    anchors: Iterable[str],
    *,
    same_line_after: bool = True,
    right_neighbor: bool = True,
) -> Optional[str]:
    """Find a line matching `anchors`, then return what's to the right of /
    after the anchor on the same line.

    Strips bilingual `(English label)` annotations BEFORE matching so the
    anchor patterns work consistently across Vietnamese-only and bilingual
    invoice templates (Bkav, MeInvoice, etc.).
    """
    pat = re.compile("|".join(anchors), re.IGNORECASE)
    for line in lines:
        clean = _strip_bilingual(line.text)
        m = pat.search(clean)
        if not m:
            continue
        # value on same line, after the anchor
        if same_line_after:
            tail = clean[m.end():].strip(" :|. ")
            if tail:
                return tail
        # value to the right (different line, similar y)
        if right_neighbor:
            y_mid = (line.bbox[1] + line.bbox[3]) / 2
            for other in lines:
                if other is line:
                    continue
                ox0 = other.bbox[0]
                oy_mid = (other.bbox[1] + other.bbox[3]) / 2
                if ox0 > line.bbox[2] and abs(oy_mid - y_mid) < 12:
                    return _strip_bilingual(other.text).strip()
    return None


_VN_NUMBER_RE = re.compile(r"[-+]?\d{1,3}(?:[.\s,]\d{3})*(?:[.,]\d+)?")


# Decimal-convention evidence, used by _number_convention below.
# 138.888,889 - both separators, comma last: only possible when "," IS the
# decimal separator, so this is decisive regardless of how many digits the
# decimal part has.
_COMMA_DECIMAL_EVIDENCE = re.compile(r"\d{1,3}(?:\.\d{3})+,\d{1,3}(?!\d)")
# A comma followed by 1-2 digits cannot be a thousands group (those are
# always 3 digits), so it is decisive the other way.
_SHORT_COMMA_TAIL = re.compile(r"\d,\d{1,2}(?!\d)")
# Same argument for a dot. A VND amount never ends in 1-2 digits after a
# dot, and "138.888" does not match because 3 digits follow.
_SHORT_DOT_TAIL = re.compile(r"\d\.\d{1,2}(?!\d)")


def _number_convention(*cells: Optional[str]) -> Optional[str]:
    """Read the decimal convention off a line-item ROW, not off one cell.

    1C26TAD prints the row 28,600 | 138.888,889 | 3.972.222. The positional
    heuristic in _to_decimal treats a 3-digit comma tail as thousands, so
    "28,600" became 28600 and quantity x price missed the printed amount by
    a factor of 1000 - a validator FALSE POSITIVE, not a document error.

    The row itself settles the ambiguity: "138.888,889" carries both
    separators with the comma last, which only makes sense if "," is the
    decimal separator. A printer does not switch notation between two
    columns of the same table, so the convention detected here is applied
    to every cell of the row. Returns None when the row carries no
    evidence, in which case the legacy positional heuristic still runs -
    that keeps "1,500" (a plain VND quantity) reading as 1500.
    """
    texts = [c for c in cells if c]
    if not texts:
        return None
    joined = " ".join(texts)
    if _COMMA_DECIMAL_EVIDENCE.search(joined) or _SHORT_COMMA_TAIL.search(joined):
        return "comma_decimal"
    if _SHORT_DOT_TAIL.search(joined):
        return "dot_decimal"
    return None


def _to_decimal(s: Optional[str], convention: Optional[str] = None):
    """Parse one numeric cell of the line-item table.

    `convention` is what _number_convention detected for the row:
    "comma_decimal" ("." groups thousands, "," is decimal - the TT78
    convention), "dot_decimal" (en-US), or None for the legacy positional
    heuristic. The totals anchor path (ANCHORS_TOTAL / SUBTOTAL /
    VAT_AMOUNT) calls this with no convention and is unchanged.
    """
    if not s:
        return None
    m = _VN_NUMBER_RE.search(s)
    if not m:
        return None
    raw = m.group(0).strip()
    if convention == "comma_decimal":
        # Two or more comma groups cannot be a decimal: they are thousands.
        if re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3}){2,}", raw):
            raw = raw.replace(",", "")
        else:
            raw = raw.replace(".", "").replace(",", ".")
    elif convention == "dot_decimal":
        # A purely dot-grouped token is thousands formatting even inside an
        # otherwise en-US row (a Vietnamese-formatted amount cell can sit in
        # the same row); "2.50" does not match, so cents still parse.
        if re.fullmatch(r"[-+]?\d{1,3}(?:\.\d{3})+", raw):
            raw = raw.replace(".", "")
        else:
            raw = raw.replace(",", "")
    elif "," in raw and "." in raw:
        # Vietnamese convention: "." thousands separator, "," decimal.
        # If both appear, last separator is decimal.
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        # could be decimal OR thousands. Heuristic: 3 digits after = thousands.
        head, _, tail = raw.rpartition(",")
        raw = head.replace(",", "") + ("." if len(tail) != 3 else "") + tail
        if len(tail) == 3:
            raw = head.replace(",", "") + tail
    else:
        raw = raw.replace(".", "")  # thousand separator
    try:
        from decimal import Decimal
        return Decimal(raw)
    except Exception:
        return None


# --------------------------------------------------------------------------
# Public entry point
# --------------------------------------------------------------------------

def extract_invoice_fields(
    text_lines: List[TextLine],
    cells: List[TableCell],
    column_boundaries: Optional[List[int]] = None,
) -> OcrInvoiceData:
    """Top-level KIE. Returns a partially-filled DTO; missing fields stay None
    so the dashboard's correction UI can prompt the user."""
    # Invoice number: try labelled first, then bare patterns like "HD001374".
    so_hoa_don = _find_anchor_value(text_lines, ANCHORS_INVOICE_NUMBER) \
                 or _find_bare_invoice_number(text_lines)
    if so_hoa_don:
        so_hoa_don = _fix_ocr_digits(so_hoa_don)

    ky_hieu    = _find_anchor_value(text_lines, ANCHORS_INVOICE_SYMBOL)
    ngay_lap   = _find_anchor_value(text_lines, ANCHORS_DATE) \
                 or _find_full_date(text_lines)
    payment    = _find_anchor_value(text_lines, ANCHORS_PAYMENT_METHOD)

    # MST appears twice on TT78 invoices (seller, then buyer). Retail
    # receipts have no MST — both will be None and that's fine.
    # Footer disclaimers ("phần mềm MISA — MST 0101243150 …") add spurious
    # MSTs; we filter those out by ignoring any line whose text contains
    # known footer-vendor keywords or the word "phần mềm".
    msts = _find_all_msts(text_lines, exclude_footer=True)
    seller_mst = msts[0] if len(msts) >= 1 else None
    buyer_mst  = msts[1] if len(msts) >= 2 else None

    buyer_name    = _find_anchor_value(text_lines, ANCHORS_BUYER_NAME)
    buyer_company = _find_anchor_value(text_lines, ANCHORS_BUYER_COMPANY)

    # Addresses appear in reading order: seller (top), then buyer (below).
    # Receipts only have one (seller); the second slot stays None.
    addresses = _find_all_anchor_values(text_lines, ANCHORS_ADDRESS, exclude_footer=True)
    seller_addr = addresses[0] if len(addresses) >= 1 else None
    buyer_addr  = addresses[1] if len(addresses) >= 2 else None

    # Seller name is unlabeled — anchor-free heuristic.
    seller_name = _find_seller_name(text_lines, seller_mst)

    nguoi_ban = None
    if seller_mst or seller_name or seller_addr:
        nguoi_ban = OcrSellerData(
            ten=seller_name,
            ma_so_thue=seller_mst,
            dia_chi=seller_addr,
        )

    nguoi_mua = None
    if buyer_mst or buyer_name or buyer_company or buyer_addr:
        nguoi_mua = OcrBuyerData(
            ma_so_thue=buyer_mst,
            ten=buyer_company,
            ten_nguoi_mua=buyer_name,
            dia_chi=buyer_addr,
        )

    tong_thanh_toan = _to_decimal(_find_anchor_value(text_lines, ANCHORS_TOTAL))
    tong_chua_thue  = _to_decimal(_find_anchor_value(text_lines, ANCHORS_SUBTOTAL))
    tien_thue       = _to_decimal(_find_anchor_value(text_lines, ANCHORS_VAT_AMOUNT))
    thue_suat_raw   = _find_anchor_value(text_lines, ANCHORS_VAT_RATE)
    thue_suat       = _parse_vat_rate(thue_suat_raw)
    bang_chu        = _find_anchor_value(text_lines, ANCHORS_AMOUNT_IN_WORDS)

    chi_tiet = _extract_line_items(text_lines, cells, column_boundaries)

    return OcrInvoiceData(
        ky_hieu_hoa_don=ky_hieu,
        so_hoa_don=so_hoa_don,
        ngay_lap=ngay_lap,
        hinh_thuc_thanh_toan=payment,
        nguoi_ban=nguoi_ban,
        nguoi_mua=nguoi_mua,
        chi_tiet_hang_hoa=chi_tiet,
        tong_tien_chua_thue=tong_chua_thue,
        thue_suat=thue_suat,
        tien_thue_gtgt=tien_thue,
        tong_tien_thanh_toan=tong_thanh_toan,
        so_tien_bang_chu=bang_chu,
    )


def _find_bare_invoice_number(lines: List[TextLine]) -> Optional[str]:
    """Match standalone invoice number patterns like 'HD001374' or '0000123'.

    Only return if the line is *primarily* the number (not embedded in a
    long sentence) — that avoids false hits on MST digits or addresses.
    """
    for line in lines:
        text = line.text.strip()
        for pat in _BARE_INVOICE_PATTERNS:
            m = pat.search(text)
            if not m:
                continue
            matched = m.group(0)
            # Heuristic: the matched substring should be most of the line.
            if len(matched) >= len(text) * 0.6:
                return matched
    return None


_INVOICE_PREFIXES = ("HD", "HDDT", "HĐ")  # Common Vietnamese invoice number prefixes


def _fix_ocr_digits(s: str) -> str:
    """VietOCR frequently confuses 'O' / 'D' with '0', especially in
    invoice number runs like "HD001374" -> "HDO01374".

    Use an explicit allow-list of known prefixes so the regex isn't
    greedy about which letters to swallow into the prefix.
    """
    upper = s.upper()
    for prefix in _INVOICE_PREFIXES:
        if upper.startswith(prefix):
            body = upper[len(prefix):]
            if body and re.fullmatch(r"[O0D\d]+", body):
                fixed = body.replace("O", "0").replace("D", "0")
                return f"{prefix}{fixed}"
    return s


def _parse_vat_rate(s: Optional[str]) -> Optional[float]:
    """Parse '10%' / '8%' / '10' into a float."""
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
# Subroutines (TODO: refine with real samples)
# --------------------------------------------------------------------------

_MST_RE = re.compile(r"\b\d{10}(?:-\d{3})?\b")  # Vietnamese MST format

# Lines that contain any of these keywords are e-invoice software disclaimers
# / footers (typically MISA, VNPT, Viettel meInvoice etc.) — the MSTs they
# mention belong to the software vendor, not the parties on the invoice.
_FOOTER_KEYWORDS = (
    "phần mềm", "phan mem",
    "misa", "meinvoice", "vnpt", "viettel-ca",
    "tra cứu", "tra cuu",
    "website", "https://", "http://",
    "www.",
)


def _is_footer_line(text: str) -> bool:
    low = text.lower()
    return any(kw in low for kw in _FOOTER_KEYWORDS)


# Labels that mean an adjacent 10-digit number is NOT an MST. Used to skip
# phone numbers, account numbers, etc. that would otherwise look like MSTs.
_NON_MST_LABELS = (
    "điện thoại", "tel:", "tel.", "phone",
    "số tài khoản", "account no",
    "số hóa đơn", "invoice no",
    "ký hiệu",
)


def _find_all_msts(lines: List[TextLine], *, exclude_footer: bool = False) -> List[str]:
    """Return MSTs in reading order. Tax codes are 10 digits, sometimes -3.

    Skips lines that are on the same horizontal row as a known non-MST
    label (phone, account number, etc.) — those 10-digit values are
    something else and shouldn't fold into the seller/buyer MST list.
    """
    out: List[str] = []

    # Cluster lines into horizontal rows so a label on the left and a
    # 10-digit number on the right can be detected together.
    sorted_lines = sorted(lines, key=lambda l: ((l.bbox[1] + l.bbox[3]) / 2, l.bbox[0]))
    rows: List[List[TextLine]] = []
    for line in sorted_lines:
        y = (line.bbox[1] + line.bbox[3]) / 2
        if rows and abs(y - sum((l.bbox[1] + l.bbox[3]) / 2 for l in rows[-1]) / len(rows[-1])) < 15:
            rows[-1].append(line)
        else:
            rows.append([line])

    for row in rows:
        # Bilingual-aware row text for keyword matching.
        row_text = " ".join(_strip_bilingual(l.text) for l in row).lower()
        if exclude_footer and any(_is_footer_line(l.text) for l in row):
            continue
        # Skip rows that label a non-MST value (phone, account, etc.).
        # BUT: don't skip rows labelled "mã số thuế" — those are the real MSTs.
        has_mst_label = "mã số thuế" in row_text or "\bmst\b" in row_text
        if not has_mst_label and any(kw in row_text for kw in _NON_MST_LABELS):
            continue
        for line in row:
            for m in _MST_RE.finditer(line.text):
                if m.group(0) not in out:
                    out.append(m.group(0))
    return out


def _find_full_date(lines: List[TextLine]) -> Optional[str]:
    """Match full Vietnamese date phrase 'Ngày 12 tháng 01 năm 2026'.

    Bkav-style bilingual phrasing "Ngày (day) 15 tháng (month) 01 năm
    (year) 2026" is handled by stripping the English annotations first.
    """
    for line in lines:
        clean = _strip_bilingual(line.text)
        m = _VN_DATE_PATTERN.search(clean)
        if m:
            return re.sub(r"\s+", " ", m.group(0)).strip()
    return None


def _find_all_anchor_values(
    lines: List[TextLine],
    anchors: Iterable[str],
    *,
    exclude_footer: bool = False,
) -> List[str]:
    """All values matched by `anchors` in reading order (top-to-bottom).

    Returns the text AFTER each anchor on the same line. Used for fields
    that appear twice (e.g. seller + buyer addresses) where the order
    disambiguates which is which.
    """
    pat = re.compile("|".join(anchors), re.IGNORECASE)
    results: List[str] = []
    for line in sorted(lines, key=lambda l: (l.bbox[1], l.bbox[0])):
        if exclude_footer and _is_footer_line(line.text):
            continue
        clean = _strip_bilingual(line.text)
        m = pat.search(clean)
        if not m:
            continue
        tail = clean[m.end():].strip(" :|. ")
        if tail:
            results.append(tail)
    return results


def _looks_like_header_metadata(text: str) -> bool:
    """True if the line is page-header metadata (title strip, invoice ID,
    etc.) that should NOT be treated as the seller name."""
    low = text.lower()
    return any(kw in low for kw in _HEADER_METADATA_KEYWORDS)


def _find_seller_name(
    lines: List[TextLine],
    seller_mst: Optional[str],
) -> Optional[str]:
    """Seller name is unlabeled (no 'Tên đơn vị:' prefix) and sits directly
    above the seller's MST line on TT78 invoices, or at the very top of a
    retail receipt.

    Heuristic: find the closest unlabeled, non-metadata, non-trivial line
    above the seller MST. If there is no MST, fall back to the topmost
    such line on the page.
    """
    def candidate(line: TextLine) -> bool:
        text = line.text.strip()
        if len(text) < 4:
            return False
        # Skip lines that have a label prefix (anything ending in ':' near
        # the start) — labels mean the value is to the right, not the line
        # text itself.
        if ":" in text[:30]:
            return False
        if _looks_like_header_metadata(text):
            return False
        if _is_footer_line(text):
            return False
        return True

    if seller_mst:
        mst_y: Optional[int] = None
        for line in lines:
            if seller_mst in line.text:
                mst_y = line.bbox[1]
                break
        if mst_y is not None:
            above = [l for l in lines if l.bbox[1] < mst_y - 5 and candidate(l)]
            if above:
                # Closest one above the MST is the most likely seller name.
                above.sort(key=lambda l: mst_y - l.bbox[1])
                return above[0].text.strip()

    # No MST or MST line not found — use the topmost candidate on the page.
    fallback = sorted([l for l in lines if candidate(l)], key=lambda l: l.bbox[1])
    return fallback[0].text.strip() if fallback else None




def _is_meaningful_item(item) -> bool:
    """Filter out junk rows that survive bucketing.

    Real line items have BOTH a name with non-trivial non-digit content AND
    at least one numeric value. This rules out:
      - English translation rows like "(Description) (No.) (Unit)"
      - Column-index rows like "1  2  3  5  6"
      - Stray label fragments like "Communicate" without any values
    """
    if not item.ten_hang_hoa:
        return False
    non_digit = re.sub(r"\d", "", item.ten_hang_hoa).strip()
    if len(non_digit) < 3:
        return False
    if (
        item.so_luong is None
        and item.don_gia is None
        and item.thanh_tien is None
    ):
        return False
    return True

def _extract_line_items(
    text_lines: List[TextLine],
    cells: List[TableCell],
    column_boundaries: Optional[List[int]] = None,
) -> List[OcrLineItem]:
    """Three-stage fallback.

    1. Grid-based: morphology found ≥3 vertical lines → use them as
       authoritative column boundaries. Most accurate when borders are crisp
       (rendered-PDF invoices).
    2. Text-cluster: bucket lines under header-text x-ranges. Works when
       there are no grid borders (retail receipts).
    3. Cell-based (TODO): use SLANet's structured cells. Not implemented yet.
    """
    if column_boundaries and len(column_boundaries) >= 3:
        items = _extract_line_items_with_grid(text_lines, column_boundaries)
        if items:
            return items
    return _extract_line_items_from_text(text_lines)


# Column header keywords. Each entry maps schema field -> regex matching the
# header label. The first match (top-down by y) wins.
_LINE_ITEM_COLS: dict[str, str] = {
    "stt":          r"\bstt\b|số\s*tt",
    "ten_hang_hoa": r"tên\s*hàng|tên\s*sản\s*phẩm|diễn\s*giải",
    # OCR sometimes splits "Đơn vị tính" into "Đơn vị" + "tính" on separate
    # detected rows. Accept "Đơn vị" alone — it's only matched against header-
    # row text, so false positives from other "Đơn vị X" phrases are rare.
    "don_vi_tinh":  r"\bđvt\b|đơn\s*vị\s*tính|đơn\s*vị(?!\s*bán)",
    "so_luong":     r"số\s*lượng|^sl$|^s\.?l\.?$",
    "don_gia":      r"đơn\s*giá",
    "thanh_tien":   r"thành\s*tiền",
}

# Stop reading body rows as soon as a line at the start contains any of these.
_BODY_END_MARKERS = (
    "cộng tiền hàng",
    "tổng cộng",
    "tổng tiền hàng",
    "thuế suất",
    "tiền thuế",
    "bằng chữ",
    "chiết khấu",
)


def _cluster_by_y(text_lines: List[TextLine], *, tol: int = 18) -> List[List[TextLine]]:
    """Group text lines into rows by vertical proximity.

    Two lines belong to the same row when the y-center of the candidate is
    within ``tol`` pixels of the running mean of the current row. Robust to
    small OCR jitter on adjacent characters in the same logical row.
    """
    if not text_lines:
        return []
    ordered = sorted(text_lines, key=lambda l: (l.bbox[1], l.bbox[0]))
    rows: List[List[TextLine]] = [[ordered[0]]]
    for line in ordered[1:]:
        y_center = (line.bbox[1] + line.bbox[3]) / 2
        row_centers = [(l.bbox[1] + l.bbox[3]) / 2 for l in rows[-1]]
        if abs(y_center - sum(row_centers) / len(row_centers)) < tol:
            rows[-1].append(line)
        else:
            rows.append([line])
    return rows


def _identify_columns(
    rows: List[List[TextLine]],
) -> tuple[Optional[int], dict[str, tuple[int, int]]]:
    """Find the header row and the x-range of each labelled column.

    Returns (header_row_index, {schema_field: (x_min, x_max)}). Index is
    None if no header was detected with at least 2 matching columns.
    """
    for idx, row in enumerate(rows):
        matched: dict[str, tuple[int, int]] = {}
        for line in row:
            for field, pattern in _LINE_ITEM_COLS.items():
                if field in matched:
                    continue
                if re.search(pattern, line.text, re.IGNORECASE):
                    matched[field] = (line.bbox[0], line.bbox[2])
                    break
        if len(matched) >= 2:
            return idx, matched
    return None, {}


def _column_for(
    line: TextLine,
    column_x: dict[str, tuple[int, int]],
    slack: int = 60,
) -> Optional[str]:
    """Match a line to the closest column whose x-range (plus slack) contains
    the line's center. Closest-by-distance, not first-match — invoices often
    have narrow columns sitting close together and a "first match" picks the
    wrong column when slack ranges overlap.
    """
    center = (line.bbox[0] + line.bbox[2]) / 2
    best_field: Optional[str] = None
    best_dist = float("inf")
    for field, (x_min, x_max) in column_x.items():
        if not (x_min - slack <= center <= x_max + slack):
            continue
        col_center = (x_min + x_max) / 2
        dist = abs(center - col_center)
        if dist < best_dist:
            best_dist = dist
            best_field = field
    return best_field


def _spans_multiple_columns(
    line: TextLine,
    column_x: dict[str, tuple[int, int]],
) -> bool:
    """True if this line's bbox overlaps the x-range of 2+ column headers.

    Used to detect receipt-style "product name" rows that visually sit above
    the value row and span across the whole table.
    """
    hits = 0
    for x_min, x_max in column_x.values():
        if line.bbox[0] < x_max and line.bbox[2] > x_min:
            hits += 1
            if hits >= 2:
                return True
    return False


def _extract_line_items_from_text(text_lines: List[TextLine]) -> List[OcrLineItem]:
    """Cluster text lines into rows; treat the first row matching ≥2 column
    header keywords as the header; build line items from rows below it.

    Handles two layouts:
      (a) GTGT-style: every item is one row with STT/Tên/ĐVT/SL/Đơn giá/Thành tiền.
      (b) Receipt-style: product name on a wide row above a values row.
    """
    rows = _cluster_by_y(text_lines)
    header_idx, column_x = _identify_columns(rows)
    if header_idx is None:
        return []

    items: List[OcrLineItem] = []
    pending_name: Optional[str] = None  # carryover from a receipt-style name row
    stt_counter = 1

    for row in rows[header_idx + 1:]:
        joined = " ".join(l.text.lower() for l in row)
        if any(marker in joined for marker in _BODY_END_MARKERS):
            break

        # Receipt-style detection: a single line that visually spans across
        # multiple columns is the product-name row above a values row.
        # Check this BEFORE bucketing, because such a line's center can
        # accidentally fall inside one of the inner columns.
        if len(row) == 1 and _spans_multiple_columns(row[0], column_x):
            pending_name = row[0].text
            continue

        # Bucket line texts into columns by x overlap.
        buckets: dict[str, List[str]] = {}
        for line in sorted(row, key=lambda l: l.bbox[0]):
            col = _column_for(line, column_x)
            if col is not None:
                buckets.setdefault(col, []).append(line.text)

        bucket_text = {k: " ".join(v).strip() for k, v in buckets.items()}

        # Skip rows with no useful bucketed content.
        if not bucket_text:
            continue

        # GTGT-style split-row detection: a row that ONLY has ten_hang_hoa
        # (no stt, no values) is a product-name-above-values pattern. Carry
        # the name forward and let the next values-only row pick it up,
        # rather than emitting it as a standalone item.
        if set(bucket_text.keys()) == {"ten_hang_hoa"}:
            new_name = bucket_text["ten_hang_hoa"]
            # If a wide/main name row already set pending_name, this is a
            # multi-line continuation — append rather than replace.
            pending_name = f"{pending_name} {new_name}" if pending_name else new_name
            continue

        # Build the item.
        stt_raw = bucket_text.get("stt", "").strip()
        parsed_stt = int(stt_raw) if stt_raw.isdigit() else None
        # Validate parsed STT: real invoice STT values are sequential small
        # integers (1, 2, 3, …). If a multi-line product name fragment lands
        # in the STT column with a value like 41, we'd rather fall back to
        # the running counter than emit a wildly wrong row number.
        if (
            parsed_stt is None
            or parsed_stt > 99
            or parsed_stt > stt_counter + 9
        ):
            stt = stt_counter
            # Optionally fold the rejected fragment into the product name if
            # we have one — most often the fragment IS a continuation of the
            # name (e.g. a model-number suffix on a second line).
            ten_extra: Optional[str] = stt_raw if stt_raw and not stt_raw.isdigit() else None
        else:
            stt = parsed_stt
            ten_extra = None

        # Merge a carried-over name with a fragment bucketed in this row
        # (multi-line names: main name on prev row, "-41" continuation here).
        ten_bucketed = bucket_text.get("ten_hang_hoa")
        if pending_name and ten_bucketed:
            ten = f"{pending_name} {ten_bucketed}"
        else:
            ten = ten_bucketed or pending_name
        if ten_extra:
            ten = f"{ten} {ten_extra}".strip() if ten else ten_extra

        # The row's own cells declare the decimal convention; one
        # convention then applies to all three numeric columns.
        row_convention = _number_convention(
            bucket_text.get("so_luong"),
            bucket_text.get("don_gia"),
            bucket_text.get("thanh_tien"),
        )
        item = OcrLineItem(
            stt=stt,
            ten_hang_hoa=ten,
            don_vi_tinh=bucket_text.get("don_vi_tinh"),
            so_luong=_to_decimal(bucket_text.get("so_luong"), row_convention),
            don_gia=_to_decimal(bucket_text.get("don_gia"), row_convention),
            thanh_tien=_to_decimal(bucket_text.get("thanh_tien"), row_convention),
        )
        # Only emit rows that look like real items: must have at least a
        # name OR a price, otherwise it's probably noise.
        if _is_meaningful_item(item):
            items.append(item)
            stt_counter += 1
            pending_name = None

    return items


# --------------------------------------------------------------------------
# Grid-based line item extraction (uses morphology-detected column boundaries)
# --------------------------------------------------------------------------

def _line_spans_grid_columns(
    line: TextLine,
    col_ranges: List[tuple],
) -> int:
    """Count how many grid columns this line's bbox overlaps with."""
    count = 0
    for col_min, col_max in col_ranges:
        if line.bbox[0] < col_max and line.bbox[2] > col_min:
            count += 1
    return count


def _identify_columns_with_grid(
    rows: List[List[TextLine]],
    col_ranges: List[tuple],
) -> tuple:
    """Find the header row, then map each labelled grid column to its schema
    field. Returns (header_row_index, {schema_field: (col_min, col_max)}).
    """
    for idx, row in enumerate(rows):
        labeled: dict = {}
        for line in row:
            cx = (line.bbox[0] + line.bbox[2]) / 2
            for col_min, col_max in col_ranges:
                if col_min <= cx <= col_max:
                    for field, pattern in _LINE_ITEM_COLS.items():
                        if field in labeled:
                            continue
                        if re.search(pattern, line.text, re.IGNORECASE):
                            labeled[field] = (col_min, col_max)
                            break
                    break
        if len(labeled) >= 2:
            return idx, labeled
    return None, {}


def _extract_line_items_with_grid(
    text_lines: List[TextLine],
    column_boundaries: List[int],
) -> List[OcrLineItem]:
    """Use detected vertical grid lines as authoritative column boundaries."""
    col_ranges = list(zip(column_boundaries[:-1], column_boundaries[1:]))
    if not col_ranges:
        return []

    rows = _cluster_by_y(text_lines)
    header_idx, column_x = _identify_columns_with_grid(rows, col_ranges)
    if header_idx is None:
        return []

    items: List[OcrLineItem] = []
    pending_name: Optional[str] = None
    stt_counter = 1

    for row in rows[header_idx + 1:]:
        joined = " ".join(l.text.lower() for l in row)
        if any(m in joined for m in _BODY_END_MARKERS):
            break

        if len(row) == 1 and _line_spans_grid_columns(row[0], col_ranges) >= 2:
            pending_name = row[0].text
            continue

        buckets: dict = {}
        for line in sorted(row, key=lambda l: l.bbox[0]):
            cx = (line.bbox[0] + line.bbox[2]) / 2
            for field, (col_min, col_max) in column_x.items():
                if col_min <= cx <= col_max:
                    buckets.setdefault(field, []).append(line.text)
                    break

        bucket_text = {k: " ".join(v).strip() for k, v in buckets.items()}
        if not bucket_text:
            continue

        if set(bucket_text.keys()) == {"ten_hang_hoa"}:
            new_name = bucket_text["ten_hang_hoa"]
            pending_name = f"{pending_name} {new_name}" if pending_name else new_name
            continue

        stt_raw = bucket_text.get("stt", "").strip()
        parsed_stt = int(stt_raw) if stt_raw.isdigit() else None
        if (
            parsed_stt is None
            or parsed_stt > 99
            or parsed_stt > stt_counter + 9
        ):
            stt = stt_counter
            ten_extra = stt_raw if stt_raw and not stt_raw.isdigit() else None
        else:
            stt = parsed_stt
            ten_extra = None

        ten_bucketed = bucket_text.get("ten_hang_hoa")
        if pending_name and ten_bucketed:
            ten = f"{pending_name} {ten_bucketed}"
        else:
            ten = ten_bucketed or pending_name
        if ten_extra:
            ten = f"{ten} {ten_extra}".strip() if ten else ten_extra

        # The row's own cells declare the decimal convention; one
        # convention then applies to all three numeric columns.
        row_convention = _number_convention(
            bucket_text.get("so_luong"),
            bucket_text.get("don_gia"),
            bucket_text.get("thanh_tien"),
        )
        item = OcrLineItem(
            stt=stt,
            ten_hang_hoa=ten,
            don_vi_tinh=bucket_text.get("don_vi_tinh"),
            so_luong=_to_decimal(bucket_text.get("so_luong"), row_convention),
            don_gia=_to_decimal(bucket_text.get("don_gia"), row_convention),
            thanh_tien=_to_decimal(bucket_text.get("thanh_tien"), row_convention),
        )
        if _is_meaningful_item(item):
            items.append(item)
            stt_counter += 1
            pending_name = None

    return items

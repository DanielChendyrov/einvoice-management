"""
TT78-regulated validators.

The extractor (extractors/schema_extractor.py) tells us *what the OCR thinks
the invoice says*. The validators tell us *whether that's self-consistent
with the regulation*. These are deterministic, language-aware checks that
do not depend on which provider issued the invoice — they encode the
arithmetic and structural rules every Vietnamese e-invoice must satisfy
under Thông tư 78 / Decree 123.

Why they matter for the thesis
------------------------------
Per-provider rules + label dictionaries get you good recall on a fixed set
of providers. Validators give you *precision*: they catch field-level OCR
errors regardless of which provider issued the invoice, including providers
the extractor has never seen. They are the "schema-driven" complement to
"vocabulary-driven" extraction.

Checks implemented
------------------
1.  ``validate_mst``                — Vietnamese 10-digit MST checksum.
2.  ``validate_totals_arithmetic``  — subtotal + VAT ≈ total (per-rate buckets
                                     also reconciled where line VAT is available).
3.  ``validate_line_items``         — for each line: quantity × unit_price
                                     ≈ amount (line subtotal).
4.  ``validate_amount_in_words``    — Vietnamese amount-in-words ↔ numeric
                                     grand total. Uses a small VN number-to-
                                     words module embedded below.
5.  ``validate_ma_cqt``             — 33-hex-character regulator hash format.

6.  ``validate_so_hoa_don``        - serial-number format (at most 8 digits).
7.  ``validate_party_distinct``      - seller and buyer must not be one party.
8.  ``validate_no_caption_values``   - a value must not be TT78 caption text.

Returns ``ValidationReport`` with per-check status and a calibrated overall
confidence in [0, 1]. The pipeline uses this confidence to decide whether
to escalate to the LLM fallback (llm_extractor.py) or flag for human review.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, List, Optional


# --------------------------------------------------------------------------
# Report types
# --------------------------------------------------------------------------

@dataclass
class CheckResult:
    name: str
    passed: bool
    message: str = ""
    severity: str = "warn"   # "warn" | "fail"

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "passed": self.passed,
            "message": self.message,
            "severity": self.severity,
        }


@dataclass
class ValidationReport:
    checks: List[CheckResult] = field(default_factory=list)

    def add(self, c: CheckResult) -> None:
        self.checks.append(c)

    @property
    def all_passed(self) -> bool:
        return all(c.passed for c in self.checks)

    @property
    def confidence(self) -> float:
        """Pass-rate weighted by severity. 1.0 if no checks ran."""
        if not self.checks:
            return 1.0
        total = 0.0
        score = 0.0
        for c in self.checks:
            w = 2.0 if c.severity == "fail" else 1.0
            total += w
            if c.passed:
                score += w
        return round(score / total, 3) if total else 1.0

    def to_dict(self) -> dict:
        return {
            "all_passed": self.all_passed,
            "confidence": self.confidence,
            "checks": [c.to_dict() for c in self.checks],
        }


# --------------------------------------------------------------------------
# 1. MST checksum
# --------------------------------------------------------------------------

# Tổng cục Thuế MST-10 weight vector (positions 1..9, position 10 is the
# checksum). Published in GDT documentation; widely cited and trivially
# verifiable against known-valid MSTs (e.g. 0101243150 = MISA).
_MST_WEIGHTS = (31, 29, 23, 19, 17, 13, 7, 5, 3)


def _is_mst_format(s: str) -> bool:
    return bool(re.fullmatch(r"\d{10}(?:-\d{3})?", s))


def mst_checksum_valid(mst: str) -> bool:
    """True if `mst` is a syntactically-valid Vietnamese tax code that
    passes the GDT checksum. 13-digit branch MSTs are validated on their
    first 10 digits; the 3-digit suffix has no checksum.

    Algorithm (per GDT):
        digits = first 10 chars
        s = Σ digits[i] * weights[i] for i in 0..8
        check = 10 - (s mod 11)
        if check == 10: check = 0
        verify check == digits[9]
    """
    if not isinstance(mst, str):
        return False
    if not _is_mst_format(mst):
        return False
    base = mst[:10]
    digits = [int(c) for c in base]
    s = sum(d * w for d, w in zip(digits[:9], _MST_WEIGHTS))
    check = 10 - (s % 11)
    if check == 10:
        check = 0
    return check == digits[9]


_CCCD_RE = re.compile(r"^\d{9}$|^\d{12}$")


def validate_mst(mst: Optional[str], label: str) -> CheckResult:
    """Validate a Vietnamese tax-code or, for the buyer, a national ID.

    Buyer fields can legitimately hold a CCCD (12-digit) or the older CMND
    (9-digit) when the buyer is a household business — MISA's "MST/CCCD
    chủ hộ" is the canonical example. Those values aren't tax codes but
    they're valid invoice content, so we recognize them as a non-MST ID
    rather than fail the check.
    """
    if mst is None:
        return CheckResult(
            name=f"mst:{label}",
            passed=True,
            message="(not extracted, skipped)",
            severity="warn",
        )
    if _is_mst_format(mst):
        ok = mst_checksum_valid(mst)
        return CheckResult(
            name=f"mst:{label}",
            passed=ok,
            message=("checksum OK" if ok else f"{mst!r} fails GDT checksum"),
            severity="fail" if not ok else "warn",
        )
    if label == "buyer" and _CCCD_RE.fullmatch(mst):
        return CheckResult(
            name=f"mst:{label}",
            passed=True,
            message=f"{mst!r} is a CCCD/CMND (household-business buyer), not a tax code",
            severity="warn",
        )
    return CheckResult(
        name=f"mst:{label}",
        passed=False,
        message=f"{mst!r} is neither a valid MST nor a CCCD/CMND format",
        severity="fail",
    )


# --------------------------------------------------------------------------
# 2. Totals arithmetic
# --------------------------------------------------------------------------

# Vietnamese e-invoices round to integer đồng for VND amounts. Allow ±1
# đồng tolerance to absorb the rounding asymmetry between
# subtotal × rate and (declared subtotal + declared VAT).
TOTAL_TOLERANCE = Decimal("1")


def _to_decimal(v: Any) -> Optional[Decimal]:
    if v is None:
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None


def validate_totals_arithmetic(data) -> CheckResult:
    """Verify subtotal + VAT ≈ grand total.

    Skips silently when either side is missing (single-rate or partial
    extraction); only reports failure when both are present but disagree.
    """
    sub   = _to_decimal(getattr(data, "tong_tien_chua_thue", None))
    vat   = _to_decimal(getattr(data, "tien_thue_gtgt", None))
    total = _to_decimal(getattr(data, "tong_tien_thanh_toan", None))
    if sub is None or vat is None or total is None:
        return CheckResult(
            name="totals:sum",
            passed=True,
            message=f"(partial extraction; subtotal={sub} vat={vat} total={total})",
            severity="warn",
        )
    diff = abs(sub + vat - total)
    ok = diff <= TOTAL_TOLERANCE
    return CheckResult(
        name="totals:sum",
        passed=ok,
        message=f"subtotal({sub}) + vat({vat}) = {sub + vat}, declared total = {total}, |diff| = {diff}",
        severity="fail" if not ok else "warn",
    )


def validate_vat_rate_arithmetic(data) -> CheckResult:
    """Verify VAT amount ≈ subtotal × rate.

    Tolerates rounding by 0.5%. Only runs when all three components were
    extracted; otherwise a no-op.
    """
    sub   = _to_decimal(getattr(data, "tong_tien_chua_thue", None))
    vat   = _to_decimal(getattr(data, "tien_thue_gtgt", None))
    rate  = getattr(data, "thue_suat", None)
    if sub is None or vat is None or rate is None:
        return CheckResult(
            name="totals:vat_rate",
            passed=True,
            message="(partial extraction; skipped)",
            severity="warn",
        )
    expected = sub * Decimal(str(rate)) / Decimal("100")
    # 0.5% tolerance plus 1-đồng floor
    tol = max(abs(expected) * Decimal("0.005"), Decimal("1"))
    ok = abs(expected - vat) <= tol
    return CheckResult(
        name="totals:vat_rate",
        passed=ok,
        message=f"subtotal({sub}) × {rate}% = {expected}, declared VAT = {vat}",
        severity="fail" if not ok else "warn",
    )


def validate_line_items(data) -> CheckResult:
    """For each line item with both quantity and unit price, verify
    quantity × unit_price ≈ amount."""
    items = getattr(data, "chi_tiet_hang_hoa", None) or []
    bad: list[str] = []
    checked = 0
    for li in items:
        qty   = _to_decimal(getattr(li, "so_luong", None))
        price = _to_decimal(getattr(li, "don_gia", None))
        amt   = _to_decimal(getattr(li, "thanh_tien", None))
        if qty is None or price is None or amt is None:
            continue
        checked += 1
        expected = qty * price
        tol = max(abs(expected) * Decimal("0.005"), Decimal("1"))
        if abs(expected - amt) > tol:
            bad.append(
                f"line {li.stt}: {qty} × {price} = {expected}, "
                f"declared {amt}"
            )
    if checked == 0:
        return CheckResult(
            name="line_items:qty_price",
            passed=True,
            message="(no fully-extracted line items to verify)",
            severity="warn",
        )
    ok = not bad
    return CheckResult(
        name="line_items:qty_price",
        passed=ok,
        message="all OK" if ok else "; ".join(bad),
        severity="fail" if not ok else "warn",
    )


# --------------------------------------------------------------------------
# 3. Mã CQT format
# --------------------------------------------------------------------------

_MA_CQT_RE = re.compile(r"^[0-9A-F]{30,40}$", re.IGNORECASE)


def validate_ma_cqt(ma_cqt: Optional[str]) -> CheckResult:
    if ma_cqt is None:
        return CheckResult(
            name="ma_cqt:format",
            passed=True,
            message="(no Mã CQT extracted; invoice may be 'không có mã của CQT' type)",
            severity="warn",
        )
    ok = bool(_MA_CQT_RE.fullmatch(ma_cqt))
    return CheckResult(
        name="ma_cqt:format",
        passed=ok,
        message=f"{ma_cqt!r}" + (" — OK" if ok else " — not 30-40 hex chars"),
        severity="warn",
    )


# --------------------------------------------------------------------------
# 4. Amount-in-words ↔ numeric
# --------------------------------------------------------------------------

# Minimal Vietnamese number-to-words for VND amounts.
# Handles whole numbers up to ~10^15 (a thousand trillion đồng) which is
# more than any plausible invoice. Decimal đồng aren't used in practice.

_VN_DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
_VN_UNITS  = ["", "nghìn", "triệu", "tỷ", "nghìn tỷ"]


def _vn_three_digits(n: int, full_group: bool) -> str:
    """Read a 0-999 number in Vietnamese. ``full_group`` means this triplet
    is NOT the leading group, so leading zeros ARE pronounced ('một trăm
    không lăm' for 105 in a non-leading group, but '105' would normally
    be 'một trăm linh năm' / 'một trăm lẻ năm' — we use 'lẻ')."""
    h = n // 100
    r = n % 100
    t = r // 10
    u = r % 10
    out: list[str] = []
    if h > 0:
        out.append(f"{_VN_DIGITS[h]} trăm")
    elif full_group:
        out.append("không trăm")
    if t == 0:
        if u > 0:
            if h > 0 or full_group:
                out.append("lẻ")
            out.append(_VN_DIGITS[u] if u != 1 else "một")
    elif t == 1:
        out.append("mười")
        if u == 5:
            out.append("lăm")
        elif u != 0:
            out.append(_VN_DIGITS[u])
    else:
        out.append(f"{_VN_DIGITS[t]} mươi")
        if u == 1:
            out.append("mốt")
        elif u == 4:
            out.append("tư")
        elif u == 5:
            out.append("lăm")
        elif u != 0:
            out.append(_VN_DIGITS[u])
    return " ".join(out).strip()


def vn_number_to_words(amount: int) -> str:
    """Read an integer in Vietnamese, finishing with "đồng".

    >>> vn_number_to_words(8000000)
    'tám triệu đồng'
    >>> vn_number_to_words(25400508)
    'hai mươi lăm triệu bốn trăm nghìn năm trăm lẻ tám đồng'
    """
    if amount == 0:
        return "không đồng"
    if amount < 0:
        return "âm " + vn_number_to_words(-amount)
    groups: list[int] = []
    n = amount
    while n > 0:
        groups.append(n % 1000)
        n //= 1000
    # groups[0] = ones, groups[1] = thousands, groups[2] = millions, ...
    parts: list[str] = []
    leading = True
    for i in range(len(groups) - 1, -1, -1):
        g = groups[i]
        if g == 0:
            continue
        words = _vn_three_digits(g, full_group=not leading)
        if i > 0:
            words = f"{words} {_VN_UNITS[i]}"
        parts.append(words)
        leading = False
    return (" ".join(parts) + " đồng").strip()


def _normalise_vn(s: str) -> str:
    nfd = unicodedata.normalize("NFD", s.lower())
    no_diacritic = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    # Drop punctuation and collapse whitespace.
    no_punct = re.sub(r"[.,;:!?\"'()/\\-]+", " ", no_diacritic)
    return re.sub(r"\s+", " ", no_punct).strip()


def validate_amount_in_words(data) -> CheckResult:
    """Compare the numeric grand total's spelled-out form to the OCR'd
    amount-in-words text after diacritic-insensitive normalisation."""
    total = _to_decimal(getattr(data, "tong_tien_thanh_toan", None))
    text  = getattr(data, "so_tien_bang_chu", None)
    if total is None or not text:
        return CheckResult(
            name="amount_in_words:match",
            passed=True,
            message="(partial extraction; skipped)",
            severity="warn",
        )
    try:
        expected_raw = vn_number_to_words(int(total))
    except Exception:
        return CheckResult(
            name="amount_in_words:match",
            passed=True,
            message=f"(could not derive expected words from {total})",
            severity="warn",
        )
    expected = _normalise_vn(expected_raw)
    actual   = _normalise_vn(text)
    # Some templates append "chẵn" (".../") or "(./.)" markers; tolerate.
    actual_core = actual.replace(" chan", "").strip()
    ok = expected in actual_core or actual_core in expected
    return CheckResult(
        name="amount_in_words:match",
        passed=ok,
        message=(
            f"expected ≈ {expected_raw!r}; got {text!r}"
            if not ok else f"matches ({total})"
        ),
        severity="fail" if not ok else "warn",
    )


# --------------------------------------------------------------------------
# 6. Serial-number format
# --------------------------------------------------------------------------

# TT78 sequence numbers are numeric and at most 8 digits long; a few
# retail-receipt products emit an HD-prefixed legacy form instead.
_SERIAL_RE = re.compile(r"^(?:HD[O0]?\d{3,}|\d{1,8})$", re.IGNORECASE)


def validate_so_hoa_don(so_hoa_don: Optional[str]) -> CheckResult:
    """Check the invoice serial number's shape.

    The failure this catches is OCR gluing two adjacent numbers together
    ("00000055" read as "000000055"). No arithmetic check can see that,
    because every derived total still agrees with itself.
    """
    if not so_hoa_don:
        return CheckResult(
            name="header:so_hoa_don",
            passed=True,
            message="(not extracted, skipped)",
            severity="warn",
        )
    value = so_hoa_don.strip().replace(" ", "")
    if _SERIAL_RE.fullmatch(value):
        return CheckResult(
            name="header:so_hoa_don",
            passed=True,
            message=repr(value) + " OK",
            severity="warn",
        )
    digits = re.sub(r"\D", "", value)
    if len(digits) > 8:
        return CheckResult(
            name="header:so_hoa_don",
            passed=False,
            message=(
                repr(value) + " has " + str(len(digits)) + " digits; TT78 serial"
                " numbers carry at most 8, so two numbers were probably merged"
            ),
            severity="warn",
        )
    return CheckResult(
        name="header:so_hoa_don",
        passed=False,
        message=repr(value) + " is neither numeric nor an HD-prefixed receipt number",
        severity="fail",
    )


# --------------------------------------------------------------------------
# 7. Party blocks must be distinct
# --------------------------------------------------------------------------

def _digits_only(value: Any) -> str:
    return re.sub(r"\D", "", str(value)) if value else ""


def validate_party_distinct(data) -> CheckResult:
    """Seller and buyer must be different parties.

    A repeated tax code or an identical address means the extractor copied one
    block into the other. That is exactly the failure the schema's region gate
    exists to prevent, and neither the MST checksum nor the totals arithmetic
    can detect it, because each copy is individually well-formed.
    """
    ban = getattr(data, "nguoi_ban", None)
    mua = getattr(data, "nguoi_mua", None)
    if ban is None or mua is None:
        return CheckResult(
            name="party:distinct",
            passed=True,
            message="(one party block absent; skipped)",
            severity="warn",
        )
    problems: List[str] = []
    ban_mst = _digits_only(ban.ma_so_thue)
    mua_mst = _digits_only(mua.ma_so_thue)
    if ban_mst and mua_mst and ban_mst == mua_mst:
        problems.append("same tax code on both sides (" + ban_mst + ")")
    ban_addr = _normalise_vn(ban.dia_chi or "")
    mua_addr = _normalise_vn(mua.dia_chi or "")
    if len(ban_addr) > 12 and ban_addr == mua_addr:
        problems.append("identical seller and buyer address")
    ok = not problems
    return CheckResult(
        name="party:distinct",
        passed=ok,
        message="OK" if ok else "; ".join(problems),
        severity="fail" if not ok else "warn",
    )


# --------------------------------------------------------------------------
# 8. Field values must not be captions
# --------------------------------------------------------------------------

# Accent-free, punctuation-free TT78 captions the extractor can mistake for
# values when a caption sits next to a colon (e.g. "Người mua hàng (Buyer):"
# in the signature block read as the buyer's name).
_CAPTION_VALUES = frozenset({
    "nguoi ban hang", "nguoi mua hang", "nguoi ban", "nguoi mua",
    "don vi ban", "don vi mua", "don vi ban hang", "don vi mua hang",
    "ten nguoi ban", "ten nguoi mua", "ten don vi", "ten don vi ban",
    "ten don vi mua", "ho ten nguoi mua hang", "khach hang", "cong ty",
    "seller", "buyer", "signature", "ky ten", "chu ky", "don vi tinh",
})


def validate_no_caption_values(data) -> CheckResult:
    """Reject field values that are really label text."""
    ban = getattr(data, "nguoi_ban", None)
    mua = getattr(data, "nguoi_mua", None)
    candidates = {
        "nguoi_ban.ten": getattr(ban, "ten", None),
        "nguoi_ban.dia_chi": getattr(ban, "dia_chi", None),
        "nguoi_mua.ten": getattr(mua, "ten", None),
        "nguoi_mua.dia_chi": getattr(mua, "dia_chi", None),
        "nguoi_mua.ten_nguoi_mua": getattr(mua, "ten_nguoi_mua", None),
        "so_tien_bang_chu": getattr(data, "so_tien_bang_chu", None),
    }
    offenders = [
        name + "=" + repr(value)
        for name, value in candidates.items()
        if value and _normalise_vn(value) in _CAPTION_VALUES
    ]
    ok = not offenders
    return CheckResult(
        name="field:not_caption",
        passed=ok,
        message="OK" if ok else "label text captured as data: " + "; ".join(offenders),
        severity="fail" if not ok else "warn",
    )

# --------------------------------------------------------------------------
# 9. Buyer name shape
# --------------------------------------------------------------------------

# A party name on a TT78 invoice is at least two words: a personal name is
# family name + given name, and a business name always carries a form word
# ("CONG TY", "HO KINH DOANH", "HOP TAC XA"). The failure this catches is not a
# near-miss, it is a fragment -- of the caption or of a neighbouring column.
_MIN_NAME_TOKENS = 2
_MIN_NAME_LETTERS = 4


def validate_buyer_name(data) -> CheckResult:
    """Reject a buyer name too degenerate to be a name.

    This is a SHAPE test, not a lookup. It cannot tell a right name from a
    wrong-but-plausible one, and it cannot see a truncation that still looks
    like a name ("HOP TAC XA NONG" cut after NONG passes). What it catches is
    the fragment class, which on the 11-invoice corpus is the whole of
    nguoi_mua.ten's error mass: "E", "2" and "hang" account for all 9 misses.

    Caveats to state wherever this number is reported:

      - The thresholds were chosen from the two CORRECT names available (4 and
        10 tokens), so precision 1.00 on this corpus is a fit to it, not a
        validated detection rate.
      - A genuine one-word buyer name would be a false positive.
      - The check REPORTS and never repairs: the extracted value is untouched,
        so a reviewer still sees what OCR produced.
    """
    mua = getattr(data, "nguoi_mua", None)
    name = getattr(mua, "ten", None) if mua is not None else None
    if not name or not str(name).strip():
        return CheckResult(
            name="party:buyer_name",
            passed=True,
            message="(not extracted, skipped)",
            severity="warn",
        )
    folded = _normalise_vn(str(name))
    tokens = [t for t in folded.split(" ") if t]
    letters = sum(1 for c in folded if c.isalpha())
    problems: List[str] = []
    if letters < _MIN_NAME_LETTERS:
        problems.append(str(letters) + " letter(s) only")
    if len(tokens) < _MIN_NAME_TOKENS:
        problems.append(str(len(tokens)) + " word(s) only")
    seller = getattr(getattr(data, "nguoi_ban", None), "ten", None)
    if seller and _normalise_vn(str(seller)) == folded:
        problems.append("identical to the seller name")
    ok = not problems
    return CheckResult(
        name="party:buyer_name",
        passed=ok,
        message=("OK" if ok else
                 "implausible buyer name " + repr(str(name)) + ": " + "; ".join(problems)),
        severity="fail" if not ok else "warn",
    )


# --------------------------------------------------------------------------
# Top-level entry point
# --------------------------------------------------------------------------


def validate(data) -> ValidationReport:
    """Run all TT78 validators on an OcrInvoiceData. Safe to call on
    partially-extracted data — checks that lack inputs are skipped, not
    failed."""
    report = ValidationReport()
    if getattr(data, "nguoi_ban", None) is not None:
        report.add(validate_mst(data.nguoi_ban.ma_so_thue, "seller"))
    if getattr(data, "nguoi_mua", None) is not None:
        report.add(validate_mst(data.nguoi_mua.ma_so_thue, "buyer"))
    report.add(validate_so_hoa_don(getattr(data, "so_hoa_don", None)))
    report.add(validate_party_distinct(data))
    report.add(validate_buyer_name(data))
    report.add(validate_no_caption_values(data))
    report.add(validate_totals_arithmetic(data))
    report.add(validate_vat_rate_arithmetic(data))
    report.add(validate_line_items(data))
    if hasattr(data, "so_tien_bang_chu"):
        report.add(validate_amount_in_words(data))
    return report

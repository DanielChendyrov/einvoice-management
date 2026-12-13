"""
Synthetic Vietnamese GTGT invoice generator.

Renders fake-but-plausible hóa đơn GTGT images using nothing but Pillow.
For each generated invoice you also get the matching ground-truth JSON,
which is the core unlock: it lets you compute field-level F1 / accuracy
end-to-end — something none of the published works in `Materials/` report.

Usage:
    python gen_synthetic.py --n 10
    python gen_synthetic.py --n 50 --out samples/synthetic --seed 42
    python gen_synthetic.py --n 5 --font "C:/Windows/Fonts/tahoma.ttf"

Outputs to <out>/:
    invoice_0000.png  invoice_0000.json
    invoice_0001.png  invoice_0001.json
    ...

The JSON shape matches `schema.OcrInvoiceData` — feed it directly into your
evaluation harness next to the pipeline's output JSON.

Vietnamese font note: Pillow needs a TTF that covers Vietnamese diacritics.
The script tries (in order) the --font path, matplotlib's bundled DejaVu
Sans, common Windows fonts (Tahoma, Arial), then PIL's bitmap default.
The default does NOT render diacritics — pass --font if you see "?" boxes.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

# Local imports — works because schema.py sits next to this file
from schema import OcrInvoiceData, OcrLineItem, OcrBuyerData, OcrSellerData


# --------------------------------------------------------------------------
# Page / layout constants — A4 portrait at 150 DPI
# --------------------------------------------------------------------------

PAGE_W, PAGE_H = 1240, 1754
MARGIN = 60
INNER_W = PAGE_W - 2 * MARGIN  # 1120

# Table column widths must sum to INNER_W
COLS: List[Tuple[str, int]] = [
    ("STT",                      60),
    ("Tên hàng hóa, dịch vụ",   470),
    ("ĐVT",                     100),
    ("Số lượng",                120),
    ("Đơn giá",                 170),
    ("Thành tiền",              200),
]
assert sum(w for _, w in COLS) == INNER_W


# --------------------------------------------------------------------------
# Data pools (deliberately fictional / plausible)
# --------------------------------------------------------------------------

COMPANY_FORMS = ["CÔNG TY TNHH", "CÔNG TY CỔ PHẦN", "CÔNG TY TNHH MTV"]
COMPANY_TOPICS = [
    "THƯƠNG MẠI ABC", "CÔNG NGHỆ XYZ", "DỊCH VỤ KỸ THUẬT DEF",
    "SẢN XUẤT VÀ THƯƠNG MẠI GHI", "ĐẦU TƯ VÀ PHÁT TRIỂN MNO",
    "GIẢI PHÁP PHẦN MỀM PQR", "VẬT TƯ VĂN PHÒNG STU",
    "XÂY DỰNG VÀ NỘI THẤT VWX", "TƯ VẤN TÀI CHÍNH YZT",
]
STREETS = [
    "Nguyễn Trãi", "Lê Lợi", "Trần Hưng Đạo", "Phan Đình Phùng",
    "Hai Bà Trưng", "Lý Thường Kiệt", "Nguyễn Văn Cừ", "Bà Triệu",
]
DISTRICTS = [
    "Quận 1, TP. Hồ Chí Minh", "Quận 3, TP. Hồ Chí Minh",
    "Thanh Xuân, Hà Nội", "Cầu Giấy, Hà Nội", "Đống Đa, Hà Nội",
    "Hải Châu, Đà Nẵng", "Ngũ Hành Sơn, Đà Nẵng",
]
PERSON_FIRST = ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Vũ", "Đặng", "Bùi"]
PERSON_MID = ["Văn", "Thị", "Hữu", "Hoài", "Minh", "Thanh", "Quốc"]
PERSON_LAST = ["An", "Bình", "Cường", "Dũng", "Hà", "Hương", "Khánh", "Linh", "Long", "Mai"]

PRODUCTS = [
    ("Dịch vụ tư vấn phần mềm",         "Lần",   5_000_000),
    ("Bảo trì hệ thống 03 tháng",       "Gói",   3_000_000),
    ("Giấy in A4 (500 tờ)",             "Ram",   85_000),
    ("Mực in HP 85A",                   "Hộp",   350_000),
    ("Dịch vụ thiết kế website",        "Gói",   15_000_000),
    ("Laptop Dell Latitude 5540",       "Cái",   25_000_000),
    ("Màn hình Dell 24 inch",           "Cái",   5_500_000),
    ("Dịch vụ hosting 1 năm",           "Gói",   2_000_000),
    ("Cáp mạng Cat6 (305m)",            "Cuộn",  1_200_000),
    ("USB Token ký số",                 "Cái",   800_000),
    ("Phí đào tạo nhân sự",             "Buổi",  4_500_000),
    ("Bàn làm việc gỗ công nghiệp",     "Cái",   2_800_000),
]


# --------------------------------------------------------------------------
# Random data generation
# --------------------------------------------------------------------------

def _random_mst() -> str:
    return "".join(str(random.randint(0, 9)) for _ in range(10))


def _random_person() -> str:
    return f"{random.choice(PERSON_FIRST)} {random.choice(PERSON_MID)} {random.choice(PERSON_LAST)}"


def _random_company() -> str:
    return f"{random.choice(COMPANY_FORMS)} {random.choice(COMPANY_TOPICS)}"


def _random_address() -> str:
    return f"Số {random.randint(1, 250)} {random.choice(STREETS)}, {random.choice(DISTRICTS)}"


def _random_invoice_date() -> str:
    base = datetime(2026, 1, 1)
    delta = random.randint(0, 120)
    d = base + timedelta(days=delta)
    return d.strftime("%d/%m/%Y")


def _random_ky_hieu() -> str:
    # e.g. 1C26TAA — TT78 invoice symbol pattern
    a = random.choice("ABC")
    b = random.choice("ABCDEFGH")
    c = random.choice("ABCDEFGH")
    return f"1C26T{a}{b}{c}"


def random_invoice() -> OcrInvoiceData:
    seller = OcrSellerData(
        ten=_random_company(),
        ma_so_thue=_random_mst(),
        dia_chi=_random_address(),
    )
    buyer = OcrBuyerData(
        ten=_random_company(),
        ma_so_thue=_random_mst(),
        dia_chi=_random_address(),
        ten_nguoi_mua=_random_person(),
    )

    n_items = random.randint(1, 5)
    chosen = random.sample(PRODUCTS, k=min(n_items, len(PRODUCTS)))
    items: List[OcrLineItem] = []
    total_before = Decimal(0)
    for i, (name, unit, price) in enumerate(chosen, start=1):
        qty = random.randint(1, 6)
        amount = Decimal(price) * qty
        total_before += amount
        items.append(OcrLineItem(
            stt=i, ten_hang_hoa=name, don_vi_tinh=unit,
            so_luong=Decimal(qty), don_gia=Decimal(price),
            thanh_tien=amount,
        ))

    vat_rate = random.choice([5.0, 8.0, 10.0])
    vat_amount = (total_before * Decimal(vat_rate) / Decimal(100)).quantize(Decimal("1"))
    grand_total = total_before + vat_amount

    return OcrInvoiceData(
        ky_hieu_hoa_don=_random_ky_hieu(),
        so_hoa_don=str(random.randint(1, 99999)).zfill(7),
        ngay_lap=_random_invoice_date(),
        hinh_thuc_thanh_toan=random.choice(["TM", "CK", "TM/CK"]),
        nguoi_ban=seller,
        nguoi_mua=buyer,
        chi_tiet_hang_hoa=items,
        tong_tien_chua_thue=total_before,
        thue_suat=vat_rate,
        tien_thue_gtgt=vat_amount,
        tong_tien_thanh_toan=grand_total,
        so_tien_bang_chu=number_to_words_vi(int(grand_total)),
    )


# --------------------------------------------------------------------------
# Vietnamese number-to-words ("good enough" — handles 0 to 999 billion)
# --------------------------------------------------------------------------

_DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]


def _read_3digits(n: int, force_hundreds: bool) -> str:
    h, rest = divmod(n, 100)
    t, u = divmod(rest, 10)
    parts: List[str] = []
    if h > 0 or force_hundreds:
        parts.append(f"{_DIGITS[h]} trăm")
    if t == 0:
        if u > 0:
            if h > 0 or force_hundreds:
                parts.append(f"lẻ {_DIGITS[u]}")
            else:
                parts.append(_DIGITS[u])
    elif t == 1:
        parts.append("mười")
        if u == 5:
            parts.append("lăm")
        elif u != 0:
            parts.append(_DIGITS[u])
    else:
        parts.append(f"{_DIGITS[t]} mươi")
        if u == 1:
            parts.append("mốt")
        elif u == 5:
            parts.append("lăm")
        elif u != 0:
            parts.append(_DIGITS[u])
    return " ".join(parts).strip()


def number_to_words_vi(amount: int) -> str:
    if amount == 0:
        return "Không đồng"
    billion, rem = divmod(amount, 1_000_000_000)
    million, rem = divmod(rem, 1_000_000)
    thousand, rest = divmod(rem, 1_000)

    written: List[str] = []
    seen_higher = False
    if billion > 0:
        written.append(_read_3digits(billion, force_hundreds=False) + " tỷ")
        seen_higher = True
    if million > 0:
        written.append(_read_3digits(million, force_hundreds=seen_higher) + " triệu")
        seen_higher = True
    if thousand > 0:
        written.append(_read_3digits(thousand, force_hundreds=seen_higher) + " nghìn")
        seen_higher = True
    if rest > 0:
        written.append(_read_3digits(rest, force_hundreds=seen_higher))

    text = " ".join(written).strip()
    text = text[0].upper() + text[1:] if text else text
    return f"{text} đồng"


# --------------------------------------------------------------------------
# Font resolution
# --------------------------------------------------------------------------

@dataclass
class FontSet:
    title: ImageFont.ImageFont
    body: ImageFont.ImageFont
    body_bold: ImageFont.ImageFont
    small: ImageFont.ImageFont
    small_italic: ImageFont.ImageFont


def _candidate_font_paths(user_path: Optional[Path]) -> List[Path]:
    cands: List[Path] = []
    if user_path:
        cands.append(user_path)
    # matplotlib bundles DejaVuSans which covers Vietnamese
    try:
        import matplotlib
        mpl_dir = Path(matplotlib.matplotlib_fname()).parent / "fonts" / "ttf"
        cands.append(mpl_dir / "DejaVuSans.ttf")
        cands.append(mpl_dir / "DejaVuSans-Bold.ttf")
    except Exception:
        pass
    # Common Windows fonts
    win_fonts = Path("C:/Windows/Fonts")
    for name in ("tahoma.ttf", "tahomabd.ttf", "arial.ttf", "arialbd.ttf",
                 "times.ttf", "timesbd.ttf"):
        cands.append(win_fonts / name)
    return cands


def _load_font(size: int, prefer_bold: bool, user_path: Optional[Path]) -> ImageFont.ImageFont:
    for p in _candidate_font_paths(user_path):
        if not p.exists():
            continue
        name = p.name.lower()
        if prefer_bold and "bold" not in name and not name.endswith(("bd.ttf", "-b.ttf")):
            continue
        try:
            return ImageFont.truetype(str(p), size=size)
        except Exception:
            continue
    # second pass: any font, even non-bold
    if prefer_bold:
        return _load_font(size, prefer_bold=False, user_path=user_path)
    print("WARN: no Vietnamese-capable TTF found, falling back to PIL default. "
          "Diacritics will not render correctly. Pass --font <path-to-ttf>.",
          file=sys.stderr)
    return ImageFont.load_default()


def load_fonts(user_path: Optional[Path]) -> FontSet:
    return FontSet(
        title=_load_font(30, prefer_bold=True, user_path=user_path),
        body=_load_font(18, prefer_bold=False, user_path=user_path),
        body_bold=_load_font(18, prefer_bold=True, user_path=user_path),
        small=_load_font(14, prefer_bold=False, user_path=user_path),
        small_italic=_load_font(14, prefer_bold=False, user_path=user_path),
    )


# --------------------------------------------------------------------------
# Drawing helpers
# --------------------------------------------------------------------------

def _fmt_money(d: Optional[Decimal]) -> str:
    if d is None:
        return ""
    n = int(d)
    return f"{n:,}".replace(",", ".")


def _fmt_qty(d: Optional[Decimal]) -> str:
    if d is None:
        return ""
    return f"{int(d)}"


def _draw_line(draw: ImageDraw.ImageDraw, y: int) -> None:
    draw.line([(MARGIN, y), (PAGE_W - MARGIN, y)], fill="black", width=1)


# --------------------------------------------------------------------------
# Layout / render
# --------------------------------------------------------------------------

def render(inv: OcrInvoiceData, fonts: FontSet) -> Image.Image:
    img = Image.new("RGB", (PAGE_W, PAGE_H), "white")
    draw = ImageDraw.Draw(img)
    y = MARGIN

    # ---- 1. Title ----
    draw.text((PAGE_W // 2, y), "HÓA ĐƠN GIÁ TRỊ GIA TĂNG",
              fill="black", font=fonts.title, anchor="mt")
    y += 38
    draw.text((PAGE_W // 2, y), "(VAT INVOICE)",
              fill="black", font=fonts.small, anchor="mt")
    y += 24

    # ---- 2. Metadata strip (right-aligned) ----
    meta_y = y
    draw.text((PAGE_W - MARGIN, meta_y), f"Mẫu số: 1/001",
              fill="black", font=fonts.body, anchor="rt")
    meta_y += 24
    draw.text((PAGE_W - MARGIN, meta_y), f"Ký hiệu: {inv.ky_hieu_hoa_don}",
              fill="black", font=fonts.body, anchor="rt")
    meta_y += 24
    draw.text((PAGE_W - MARGIN, meta_y), f"Số: {inv.so_hoa_don}",
              fill="black", font=fonts.body_bold, anchor="rt")
    y = max(y, meta_y) + 32

    # ---- 3. Date line (centered) ----
    draw.text((PAGE_W // 2, y), f"Ngày {inv.ngay_lap}",
              fill="black", font=fonts.small, anchor="mt")
    y += 30

    # ---- 4. Seller block ----
    seller = inv.nguoi_ban or OcrSellerData()
    draw.text((MARGIN, y), f"Đơn vị bán hàng: {seller.ten or ''}",
              fill="black", font=fonts.body_bold)
    y += 24
    draw.text((MARGIN, y), f"Mã số thuế: {seller.ma_so_thue or ''}",
              fill="black", font=fonts.body)
    y += 24
    draw.text((MARGIN, y), f"Địa chỉ: {seller.dia_chi or ''}",
              fill="black", font=fonts.body)
    y += 28
    _draw_line(draw, y); y += 16

    # ---- 5. Buyer block ----
    buyer = inv.nguoi_mua or OcrBuyerData()
    draw.text((MARGIN, y), f"Họ tên người mua hàng: {buyer.ten_nguoi_mua or ''}",
              fill="black", font=fonts.body)
    y += 24
    draw.text((MARGIN, y), f"Tên đơn vị: {buyer.ten or ''}",
              fill="black", font=fonts.body_bold)
    y += 24
    draw.text((MARGIN, y), f"Mã số thuế: {buyer.ma_so_thue or ''}",
              fill="black", font=fonts.body)
    y += 24
    draw.text((MARGIN, y), f"Địa chỉ: {buyer.dia_chi or ''}",
              fill="black", font=fonts.body)
    y += 24
    draw.text((MARGIN, y), f"Hình thức thanh toán: {inv.hinh_thuc_thanh_toan or ''}",
              fill="black", font=fonts.body)
    y += 28

    # ---- 6. Line item table ----
    # Header row
    header_h = 44
    draw.rectangle([(MARGIN, y), (PAGE_W - MARGIN, y + header_h)],
                   outline="black", width=1)
    x = MARGIN
    for header, w in COLS:
        draw.text((x + w / 2, y + header_h / 2), header,
                  fill="black", font=fonts.body_bold, anchor="mm")
        x += w
        if x < PAGE_W - MARGIN:
            draw.line([(x, y), (x, y + header_h)], fill="black", width=1)
    y += header_h

    # Data rows
    row_h = 36
    for line in inv.chi_tiet_hang_hoa:
        draw.rectangle([(MARGIN, y), (PAGE_W - MARGIN, y + row_h)],
                       outline="black", width=1)
        x = MARGIN
        values = [
            (str(line.stt),                         "mm"),
            (line.ten_hang_hoa or "",               "lm"),
            (line.don_vi_tinh or "",                "mm"),
            (_fmt_qty(line.so_luong),               "mm"),
            (_fmt_money(line.don_gia),              "rm"),
            (_fmt_money(line.thanh_tien),           "rm"),
        ]
        for (val, anchor), (_, w) in zip(values, COLS):
            if anchor == "lm":
                draw.text((x + 8, y + row_h / 2), val,
                          fill="black", font=fonts.body, anchor=anchor)
            elif anchor == "rm":
                draw.text((x + w - 8, y + row_h / 2), val,
                          fill="black", font=fonts.body, anchor=anchor)
            else:
                draw.text((x + w / 2, y + row_h / 2), val,
                          fill="black", font=fonts.body, anchor=anchor)
            x += w
            if x < PAGE_W - MARGIN:
                draw.line([(x, y), (x, y + row_h)], fill="black", width=1)
        y += row_h

    # ---- 7. Totals (right-aligned, two columns: label / value) ----
    y += 16
    label_x = PAGE_W - MARGIN - 250  # right-side of label column
    value_x = PAGE_W - MARGIN

    def total_row(label: str, value: str, *, bold: bool = False) -> int:
        nonlocal y
        f = fonts.body_bold if bold else fonts.body
        draw.text((label_x, y), label, fill="black", font=f, anchor="rt")
        draw.text((value_x, y), value, fill="black", font=f, anchor="rt")
        y += 26
        return y

    total_row("Cộng tiền hàng:", _fmt_money(inv.tong_tien_chua_thue))
    total_row(f"Thuế suất GTGT: {int(inv.thue_suat or 0)}%   Tiền thuế GTGT:",
              _fmt_money(inv.tien_thue_gtgt))
    total_row("Tổng cộng tiền thanh toán:",
              _fmt_money(inv.tong_tien_thanh_toan), bold=True)
    y += 4

    # ---- 8. Amount in words ----
    draw.text((MARGIN, y), "Số tiền viết bằng chữ:",
              fill="black", font=fonts.body)
    y += 22
    draw.text((MARGIN, y), inv.so_tien_bang_chu or "",
              fill="black", font=fonts.body)
    y += 36

    # ---- 9. Signature blocks ----
    sig_y = y
    draw.text((MARGIN + INNER_W * 0.25, sig_y), "NGƯỜI MUA HÀNG",
              fill="black", font=fonts.body_bold, anchor="mt")
    draw.text((MARGIN + INNER_W * 0.75, sig_y), "NGƯỜI BÁN HÀNG",
              fill="black", font=fonts.body_bold, anchor="mt")
    draw.text((MARGIN + INNER_W * 0.25, sig_y + 22), "(Ký, ghi rõ họ tên)",
              fill="black", font=fonts.small, anchor="mt")
    draw.text((MARGIN + INNER_W * 0.75, sig_y + 22), "(Ký, đóng dấu, ghi rõ họ tên)",
              fill="black", font=fonts.small, anchor="mt")

    return img


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--n", type=int, default=10,
                        help="Number of invoices to generate")
    parser.add_argument("--out", type=Path, default=Path("samples/synthetic"),
                        help="Output directory")
    parser.add_argument("--seed", type=int, default=None,
                        help="Random seed for reproducibility")
    parser.add_argument("--font", type=Path, default=None,
                        help="Path to a Vietnamese-capable TTF (recommended)")
    args = parser.parse_args()

    if args.seed is not None:
        random.seed(args.seed)

    args.out.mkdir(parents=True, exist_ok=True)
    fonts = load_fonts(args.font)

    for i in range(args.n):
        inv = random_invoice()
        img = render(inv, fonts)
        img_path = args.out / f"invoice_{i:04d}.png"
        json_path = args.out / f"invoice_{i:04d}.json"
        img.save(img_path)
        json_path.write_text(
            json.dumps(inv.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"  wrote {img_path}  +  {json_path.name}")

    print(f"\nGenerated {args.n} invoices in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

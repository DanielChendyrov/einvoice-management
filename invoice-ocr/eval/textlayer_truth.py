# -*- coding: utf-8 -*-
"""Extract invoice fields from a Vietnamese e-invoice PDF's embedded text layer.

Why this exists
---------------
FAST, MISA meInvoice and Bkav eHoadon render their PDFs from the declared
invoice data, so every PDF carries a real text layer with the printed values.
pipeline.py rasterises the PDF and runs PaddleOCR over the pixels and never
reads that text layer, so the two channels are independent: this file is an
oracle for the OCR pipeline, not a copy of its answer.

Output goes next to the PDF as <name>.textlayer.json. <name>.label.json is
never opened for writing.

Usage:
    python -m eval.textlayer_truth samples/real_invoices
    python -m eval.textlayer_truth samples/real_invoices --report
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from decimal import Decimal
from pathlib import Path


def nmap(s):
    """Return (diacritic-free lowercase text, source index per output char)."""
    out = []
    idx = []
    for i, ch in enumerate(s):
        base = ch.lower().replace("\u0111", "d").replace("\u0110", "d")
        for c in unicodedata.normalize("NFD", base):
            if unicodedata.category(c) == "Mn":
                continue
            out.append(c)
            idx.append(i)
    return "".join(out), idx


def nz(s):
    return nmap(s)[0]


def cut_at(v, pat):
    n, idx = nmap(v)
    m = re.search(pat, n, re.I)
    if not m:
        return v.strip()
    return v[: idx[m.start()]].strip(" \t:-\u2013|")


def val_after(line, pat, cut=None):
    """Value following a label that matches pat on the diacritic-free line."""
    n, idx = nmap(line)
    m = re.search(pat, n, re.I)
    if not m or m.end() >= len(idx):
        return None
    v = line[idx[m.end() - 1] + 1:].strip(" \t:-\u2013|")
    if cut and v:
        v = cut_at(v, cut)
    return v or None


def digits(v):
    if not v:
        return None
    d = re.sub(r"[^0-9]", "", v)
    return d or None


def money(v):
    return digits(v)


def rate(v):
    if not v:
        return None
    m = re.search(r"(\d{1,2})\s*%", nz(v))
    return m.group(1) if m else None


def find_line(lines, pat):
    for ln in lines:
        if re.search(pat, nz(ln)):
            return ln
    return None


def find_value(lines, pat, cut=None):
    for ln in lines:
        v = val_after(ln, pat, cut)
        if v:
            return v
    return None


def block(lines, start_pat, end_pat):
    s = next((i for i, ln in enumerate(lines) if re.search(start_pat, nz(ln))), -1)
    if s < 0:
        return []
    e = next((i for i in range(s + 1, len(lines)) if re.search(end_pat, nz(lines[i]))), len(lines))
    return lines[s:e]


def in_block(blk, pat, cut=None):
    for ln in blk:
        v = val_after(ln, pat, cut)
        if v:
            return v
    return None


def find_date(lines):
    for ln in lines:
        m = re.search(r"ngay\D*?(\d{1,2})\D+?(\d{1,2})\D+?(\d{4})", nz(ln))
        if m:
            return "%02d/%02d/%s" % (int(m.group(1)), int(m.group(2)), m.group(3))
    return None


def join_value(lines, pat, stops):
    """Value that the renderer wrapped onto the following line(s)."""
    for i, ln in enumerate(lines):
        v = val_after(ln, pat)
        if not v:
            continue
        parts = [v]
        for nxt in lines[i + 1:]:
            if not nxt.strip():
                continue
            if re.search(stops, nz(nxt)):
                break
            parts.append(nxt.strip())
            if len(parts) > 4:
                break
            if re.search(r"dong\s*[.,/]*\s*$", nz(" ".join(parts))):
                break
        return re.sub(r"\s+", " ", " ".join(parts)).strip(" .;/") or None
    return None


def rates_in(lines):
    seen = []
    for ln in lines:
        for m in re.finditer(r"(?<!\d)(\d{1,2})\s*%", nz(ln)):
            r = m.group(1)
            if r in ("0", "5", "8", "10") and r not in seen:
                seen.append(r)
    return ",".join(seen) if seen else None


def find_url(lines):
    for want in (True, False):
        for ln in lines:
            if "http" not in ln:
                continue
            if want and "tra cuu" not in nz(ln):
                continue
            m = re.search(r"https?://[^\s)\"']+", ln)
            if m:
                return m.group(0).rstrip(".,;")
    return None


def grid_rates(lines):
    """Rates in a summary grid, counted only where an amount follows the label."""
    out = []
    for ln in lines:
        n = nz(ln)
        m = re.search(r"thue suat\s*(\d{1,2})\s*%", n)
        if m and re.search(r"\d", n[m.end():]):
            r = m.group(1)
            if r not in out:
                out.append(r)
    return ",".join(out) or None


STOP = (
    r"nguoi mua hang|nguoi ban hang|ky boi|don vi cung cap|ma tra cuu|tra cuu tai|"
    r"can kiem tra|chu ky|phat hanh boi|tong hop|cong tien"
)


def detect(lines):
    joined = "\n".join(nz(ln) for ln in lines)
    if "don vi ban (seller)" in joined or "don vi (company name)" in joined:
        return "bkav"
    if "mst/cccd chu ho" in joined or "misa meinvoice" in joined:
        return "misa"
    return "fast"


def parse_fast(lines):
    out = {}
    out["ky_hieu_hoa_don"] = find_value(lines, r"ky hieu\s*:")
    out["so_hoa_don"] = find_value(lines, r"\bso\s*:")
    out["ma_cqt"] = find_value(lines, r"ma co quan thue cap\s*:")
    out["ngay_lap"] = find_date(lines)

    seller = block(lines, r"ten nguoi ban", r"ten nguoi mua")
    buyer = block(lines, r"ten nguoi mua", r"hinh thuc thanh toan")
    out["nguoi_ban"] = {
        "ten": in_block(seller, r"ten nguoi ban\s*:"),
        "ma_so_thue": digits(in_block(seller, r"ma so thue\s*:")),
        "dia_chi": in_block(seller, r"dia chi\s*:"),
        "dien_thoai": in_block(seller, r"dien thoai\s*:"),
        "so_tai_khoan": in_block(seller, r"so tai khoan\s*:"),
    }
    out["nguoi_mua"] = {
        "ten": in_block(buyer, r"ten nguoi mua\s*:"),
        "ten_nguoi_mua": in_block(buyer, r"ho ten nguoi mua\s*:"),
        "ma_so_thue": digits(in_block(buyer, r"ma so thue\s*:", cut=r"cccd")),
        "dia_chi": in_block(buyer, r"dia chi\s*:"),
        "cccd": digits(in_block(buyer, r"cccd nguoi mua\s*:")),
    }
    htt = find_line(lines, r"hinh thuc thanh toan\s*:")
    out["hinh_thuc_thanh_toan"] = cut_at(val_after(htt, r"hinh thuc thanh toan\s*:") or "", r"don vi tien te") or None
    out["don_vi_tien_te"] = (val_after(htt, r"don vi tien te\s*:") or "").upper() or None
    out["tong_tien_chua_thue"] = money(find_value(lines, r"tong tien chua thue"))
    out["tien_thue_gtgt"] = money(find_value(lines, r"tong tien thue"))
    out["tong_tien_chiet_khau"] = money(find_value(lines, r"tong tien chiet khau thuong mai"))
    out["tong_tien_thanh_toan"] = money(find_value(lines, r"thanh toan bang so"))
    out["so_tien_bang_chu"] = join_value(lines, r"thanh toan bang chu", STOP)
    out["thue_suat"] = rates_in(lines)
    out["ma_tra_cuu"] = find_value(lines, r"ma tra cuu hoa don\s*:")
    out["url_tra_cuu"] = find_url(lines)
    return out


def parse_bkav(lines):
    out = {}
    out["ky_hieu_hoa_don"] = find_value(lines, r"mau so - ky hieu \(serial no\.\)\s*:")
    out["so_hoa_don"] = find_value(lines, r"so \(invoice no\.\)\s*:")
    out["ma_cqt"] = find_value(lines, r"ma cua co quan thue\s*:")
    out["ngay_lap"] = find_date(lines)

    seller = block(lines, r"don vi ban \(seller\)", r"nguoi mua \(buyer\)")
    buyer = block(lines, r"nguoi mua \(buyer\)", r"hinh thuc thanh toan")
    out["nguoi_ban"] = {
        "ten": in_block(seller, r"don vi ban \(seller\)\s*:"),
        "ma_so_thue": digits(in_block(seller, r"ma so thue \(tax code\)\s*:")),
        "dia_chi": in_block(seller, r"dia chi \(address\)\s*:"),
        "dien_thoai": in_block(seller, r"dien thoai \(tel\)\s*:"),
        "so_tai_khoan": in_block(seller, r"so tai khoan \(account no\.\)\s*:"),
    }
    out["nguoi_mua"] = {
        "ten": in_block(buyer, r"don vi \(company name\)\s*:"),
        "ten_nguoi_mua": in_block(buyer, r"nguoi mua \(buyer\)\s*:"),
        "ma_so_thue": digits(in_block(buyer, r"ma so thue \(tax code\)\s*:")),
        "dia_chi": in_block(buyer, r"dia chi \(address\)\s*:"),
        "cccd": None,
    }
    out["hinh_thuc_thanh_toan"] = find_value(lines, r"hinh thuc thanh toan \(payment method\)\s*:")
    out["don_vi_tien_te"] = None
    out["tong_tien_chua_thue"] = money(find_value(lines, r"cong tien hang \(sub total\)\s*:"))
    out["tien_thue_gtgt"] = money(find_value(lines, r"tien thue gtgt \(vat amount\)\s*:"))
    out["tong_tien_chiet_khau"] = None
    out["tong_tien_thanh_toan"] = money(find_value(lines, r"tong cong tien thanh toan \(total payment\)\s*:"))
    out["so_tien_bang_chu"] = join_value(lines, r"so tien viet bang chu \(amount in words\)\s*:", STOP)
    out["thue_suat"] = rate(find_value(lines, r"thue suat gtgt \(tax rate\)\s*:")) or rates_in(lines)
    out["ma_tra_cuu"] = find_value(lines, r"ma tra cuu hddt nay\s*:")
    out["url_tra_cuu"] = find_url(lines)
    return out



def parse_misa(lines):
    out = {}
    out["ky_hieu_hoa_don"] = find_value(lines, r"ky hieu\s*:")
    out["so_hoa_don"] = find_value(lines, r"\bso\s*:")
    out["ma_cqt"] = find_value(lines, r"ma cqt\s*:")
    out["ngay_lap"] = find_date(lines)

    seller_mst_line = next((ln for ln in lines if re.search(r"^\s*ma so thue\s*:", nz(ln))), None)
    seller_end = next((i for i, ln in enumerate(lines) if re.search(r"ho ten nguoi mua hang", nz(ln))), len(lines))
    seller_start = next((i for i in range(len(lines)) if re.search(r"^\s*ma so thue\s*:", nz(lines[i]))), 0)
    seller = lines[seller_start:seller_end]
    buyer = block(lines, r"ho ten nguoi mua hang", r"hinh thuc thanh toan")

    out["nguoi_ban"] = {
        "ten": lines[0].strip() if lines else None,
        "ma_so_thue": digits(val_after(seller_mst_line or "", r"ma so thue\s*:")),
        "dia_chi": in_block(seller, r"dia chi\s*:"),
        "dien_thoai": None,
        "so_tai_khoan": None,
    }
    out["nguoi_mua"] = {
        "ten": in_block(buyer, r"ten don vi\s*:"),
        "ten_nguoi_mua": in_block(buyer, r"ho ten nguoi mua hang\s*:"),
        "ma_so_thue": digits(in_block(buyer, r"mst/cccd chu ho\s*:")),
        "dia_chi": in_block(buyer, r"dia chi\s*:"),
        "cccd": digits(in_block(buyer, r"cccd nguoi mua\s*:")),
    }
    htt = find_line(lines, r"hinh thuc thanh toan\s*:")
    out["hinh_thuc_thanh_toan"] = cut_at(val_after(htt, r"hinh thuc thanh toan\s*:") or "", r"so tai khoan") or None
    out["don_vi_tien_te"] = None

    total_line = find_line(lines, r"tong cong\s*:")
    nums = re.findall(r"\d[\d.,]*", total_line or "")
    if len(nums) >= 3:
        out["tong_tien_chua_thue"] = money(nums[0])
        out["tien_thue_gtgt"] = money(nums[1])
        out["tong_tien_thanh_toan"] = money(nums[2])
    else:
        out["tong_tien_chua_thue"] = money(find_value(lines, r"tong cong\s*:"))
        out["tien_thue_gtgt"] = None
        out["tong_tien_thanh_toan"] = None
    out["tong_tien_chiet_khau"] = None
    out["so_tien_bang_chu"] = join_value(lines, r"so tien viet bang chu\s*:", STOP)
    out["thue_suat"] = grid_rates(lines) or rates_in(lines)
    out["ma_tra_cuu"] = find_value(lines, r"ma tra cuu\s*:")
    out["url_tra_cuu"] = find_url(lines)
    return out


PARSERS = {"fast": parse_fast, "bkav": parse_bkav, "misa": parse_misa}


def read_text(path):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        chunks = []
        for page in pdf:
            tp = page.get_textpage()
            chunks.append(tp.get_text_range())
            tp.close()
        return "\n".join(chunks), len(pdf)
    finally:
        pdf.close()


def parse_pdf(path):
    text, pages = read_text(path)
    lines = text.splitlines()
    tpl = detect(lines)
    rec = PARSERS[tpl](lines)
    rec["_meta"] = {
        "source": "pdf_text_layer",
        "template": tpl,
        "pages": pages,
        "chars": len(text),
        "not_mapped": ["chi_tiet_hang_hoa"],
    }
    sub = Decimal(rec["tong_tien_chua_thue"] or 0)
    tax = Decimal(rec["tien_thue_gtgt"] or 0)
    tot = Decimal(rec["tong_tien_thanh_toan"] or 0)
    rec["_meta"]["arithmetic_ok"] = bool(tot) and abs((sub + tax) - tot) <= 1
    return rec


def flatten(d, prefix=""):
    out = {}
    for k, v in d.items():
        if k.startswith("_"):
            continue
        key = prefix + k
        if isinstance(v, dict):
            out.update(flatten(v, key + "."))
        else:
            out[key] = v
    return out


def same(a, b):
    if a is None or b is None:
        return a is None and b is None
    sa = re.sub(r"\s+", "", str(a))
    sb = re.sub(r"\s+", "", str(b))
    if re.fullmatch(r"-?\d+(\.0+)?", sa) and re.fullmatch(r"-?\d+(\.0+)?", sb):
        try:
            return Decimal(sa) == Decimal(sb)
        except Exception:
            pass
    return sa.casefold() == sb.casefold()


def same_loose(a, b):
    """Like same(), but ignores trailing punctuation.

    A printed address ending in "." is not a different address. Anything that
    still differs here is substantive.
    """

    def norm(v):
        return re.sub(r"\s+", "", str(v)).casefold().rstrip(".,;:")

    return same(norm(a), norm(b))


def elide(v, n=46):
    s = str(v)
    return s if len(s) <= n else s[: n - 1] + "\u2026"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--report", action="store_true", help="also diff against .label.json")
    args = ap.parse_args()

    target = Path(args.target)
    pdfs = [target] if target.is_file() else sorted(target.glob("*.pdf"))
    if not pdfs:
        print("no PDFs at " + str(target))
        return 2

    tot = {"agree": 0, "conflict": 0, "punct_only": 0, "label_blank": 0,
           "truth_blank": 0}
    for p in pdfs:
        rec = parse_pdf(p)
        outpath = p.with_suffix(p.suffix + ".textlayer.json")
        outpath.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        flat = flatten(rec)
        filled = sum(1 for v in flat.values() if v not in (None, ""))
        print("%-42s %-5s %2d fields  arith=%s" % (
            p.name[:42], rec["_meta"]["template"], filled,
            "ok" if rec["_meta"]["arithmetic_ok"] else "FAIL"))

        lab_path = p.with_suffix(p.suffix + ".label.json")
        if not args.report or not lab_path.exists():
            continue
        label = flatten(json.loads(lab_path.read_text(encoding="utf-8")).get("ground_truth", {}))
        rows = []
        for k, tv in flat.items():
            if k not in label:
                continue
            lv = label[k]
            if lv in (None, "") and tv in (None, ""):
                continue
            if lv in (None, ""):
                tot["label_blank"] += 1
                rows.append(("+", k, tv, lv))
            elif tv in (None, ""):
                tot["truth_blank"] += 1
            elif same(tv, lv):
                tot["agree"] += 1
            elif same_loose(tv, lv):
                tot["punct_only"] += 1
                rows.append(("~", k, tv, lv))
            else:
                tot["conflict"] += 1
                rows.append(("!", k, tv, lv))
        for mark, k, tv, lv in rows:
            print("     %s %-24s text=%-46s label=%s" % (mark, k, elide(tv), elide(lv)))

    if args.report:
        print("\nvs labels: agree=%d conflict=%d punct_only=%d label_blank=%d truth_blank=%d" % (
            tot["agree"], tot["conflict"], tot["punct_only"], tot["label_blank"],
            tot["truth_blank"]))
        print("legend: ! substantive conflict  ~ differs only by trailing punctuation  "
              "+ label blank. A value ending in ... is truncated for display only; "
              "the comparison always uses the full value.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""Map exported Vietnamese e-invoice XML (HDon / DLHDon) to the project's
25-field TT78 label schema.

Input : data/hddt_xml/{incoming,outgoing}/*.xml
Output: data/hddt_xml/TRUTH.jsonl  (one record per invoice)
        data/hddt_xml/COVERAGE.md  (field coverage + data-quality notes)

This is exact ground truth: the values are the declared invoice data, not OCR.
Usage:
    python -m eval.xml_truth
    python -m eval.xml_truth --dir data/hddt_xml --verbose
"""
from __future__ import annotations
import argparse
import collections
import io
import json
import os
import re
import sys
from decimal import Decimal, InvalidOperation
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DIR = os.path.join(ROOT, "data", "hddt_xml")


def txt(el, tag, default=None):
    if el is None:
        return default
    c = el.find(tag)
    if c is None or c.text is None:
        return default
    v = c.text.strip()
    return v if v else default


def deep_text(el, tag, default=None):
    """Some providers nest TSuat twice (TSuat > TSuat)."""
    if el is None:
        return default
    for c in el.iter(tag):
        if c.text and c.text.strip():
            return c.text.strip()
    return default


def money(v):
    """Canonical VND amount from an XML decimal string.

    Providers write amounts as plain decimals with varying precision:
    "106160000", "787037.0", "1000000.000000". The previous rule stripped every
    non-digit, which multiplied any amount carrying decimal places by a power of
    ten: 787037.0 -> 7870370, and 1000000.000000 -> 1000000000000. Measured
    2026-12-14: 242 of the 295 company XMLs had at least one totals field
    mislabelled this way (tong_tien_chua_thue 201, tien_thue_gtgt 237,
    tong_tien_thanh_toan 202, tong_tien_chiet_khau 129). Those labels then read
    as extraction failures, which is what the first render-arm measurement was
    actually scoring.

    Integral amounts return as digits. A genuine fraction keeps Vietnamese
    grouping ("787.037,04") because eval_harness._as_number parses that form and
    would read a bare "787037.04" as a thousands separator.
    """
    if v is None:
        return None
    s = v.strip().replace(",", "")
    if not s:
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        digits = re.sub(r"[^0-9]", "", s)
        return digits or None
    if d == d.to_integral_value():
        return str(int(d))
    whole, _, frac = format(d.normalize(), "f").partition(".")
    sign = ""
    if whole.startswith("-"):
        sign, whole = "-", whole[1:]
    groups = []
    while len(whole) > 3:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    groups.insert(0, whole)
    return sign + ".".join(groups) + "," + frac


def date_vn(v):
    if not v:
        return None
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", v)
    return "%s/%s/%s" % (m.group(3), m.group(2), m.group(1)) if m else v


def rate(v):
    if not v:
        return None
    v = v.strip()
    if v.upper() in ("KCT", "KKKNT", "KKNT"):
        return v.upper()
    m = re.match(r"(\d+(?:[.,]\d+)?)\s*%", v)
    return (m.group(1).replace(",", ".") if m else v)


def qr_fields(root):
    raw = txt(root, "DLQRCode")
    if not raw:
        return {}
    parts = raw.split("|")
    tail = parts[1] if len(parts) > 1 else ""
    seg = tail.split(";")
    out = {"raw_present": True}
    for i, k in enumerate(("pattern", "serial", "number", "seller_mst", "buyer_mst")):
        if i < len(seg):
            out[k] = seg[i]
    return out


def parse(path):
    root = ET.parse(path).getroot()
    if root.tag != "HDon":
        raise ValueError("root is not HDon: " + root.tag)
    dlh = root.find("DLHDon")
    if dlh is None:
        raise ValueError("no DLHDon")
    tt = dlh.find("TTChung")
    nd = dlh.find("NDHDon")
    nban = nd.find("NBan") if nd is not None else None
    nmua = nd.find("NMua") if nd is not None else None
    ttoan = nd.find("TToan") if nd is not None else None

    items = []
    dshh = nd.find("DSHHDVu") if nd is not None else None
    if dshh is not None:
        for h in dshh.findall("HHDVu"):
            items.append({
                "stt": txt(h, "STT"),
                "ma_hang": txt(h, "MHHDVu"),
                "tinh_chat": txt(h, "TChat"),
                "ten_hang_hoa": txt(h, "THHDVu"),
                "don_vi_tinh": txt(h, "DVTinh"),
                "so_luong": txt(h, "SLuong"),
                "don_gia": txt(h, "DGia"),
                "chiet_khau": txt(h, "STCKhau"),
                "thanh_tien": txt(h, "ThTien"),
                "thue_suat": rate(txt(h, "TSuat")),
            })

    rates = []
    for lt in (ttoan.iter("LTSuat") if ttoan is not None else []):
        r = rate(txt(lt, "TSuat"))
        if r and r not in rates:
            rates.append(r)

    rec = {
        "ky_hieu_hoa_don": txt(tt, "KHHDon"),
        "so_hoa_don": txt(tt, "SHDon"),
        "ngay_lap": date_vn(txt(tt, "NLap")),
        "ma_cqt": txt(root, "MCCQT"),
        "hinh_thuc_thanh_toan": txt(tt, "HTTToan"),
        "don_vi_tien_te": txt(tt, "DVTTe"),
        "ty_gia": txt(tt, "TGia"),
        "nguoi_ban": {
            "ten": txt(nban, "Ten"),
            "ma_so_thue": txt(nban, "MST"),
            "dia_chi": txt(nban, "DChi"),
            "dien_thoai": txt(nban, "SDThoai"),
            "so_tai_khoan": txt(nban, "STKNHang"),
        },
        "nguoi_mua": {
            "ten": txt(nmua, "Ten"),
            "ten_nguoi_mua": txt(nmua, "HVTNMHang"),
            "ma_so_thue": txt(nmua, "MST"),
            "dia_chi": txt(nmua, "DChi"),
            "cccd": txt(nmua, "CCCDan") or txt(nmua, "CCCD") or txt(nmua, "SHChieu"),
        },
        "chi_tiet_hang_hoa": items,
        "tong_tien_chua_thue": money(txt(ttoan, "TgTCThue")),
        "thue_suat": ",".join(rates) if rates else (
            ",".join(x for x in dict.fromkeys(i["thue_suat"] for i in items if i["thue_suat"])) or None),
        "tien_thue_gtgt": money(txt(ttoan, "TgTThue")),
        "tong_tien_chiet_khau": money(txt(ttoan, "TTCKTMai")),
        "tong_tien_thanh_toan": money(txt(ttoan, "TgTTTBSo")),
        "so_tien_bang_chu": txt(ttoan, "TgTTTBChu"),
        "ma_tra_cuu": (qr_fields(root).get("raw_present") and txt(root, "DLQRCode")[:40]) or None,
        "url_tra_cuu": None,
    }
    meta = {
        "file": os.path.basename(path),
        "source": txt(tt, "PBan"),
        "provider_mst": txt(tt, "MSTTCGP"),
        "invoice_title": txt(tt, "THDon"),
        "template_no": txt(tt, "KHMSHDon"),
        "has_qr": bool(txt(root, "DLQRCode")),
        "item_count": len(items),
    }
    return rec, meta


FLAT_FIELDS = [
    "ky_hieu_hoa_don", "so_hoa_don", "ngay_lap", "ma_cqt", "hinh_thuc_thanh_toan",
    "don_vi_tien_te", "ty_gia", "tong_tien_chua_thue", "thue_suat", "tien_thue_gtgt",
    "tong_tien_thanh_toan", "so_tien_bang_chu", "ma_tra_cuu", "url_tra_cuu",
    "nguoi_ban.ten", "nguoi_ban.ma_so_thue", "nguoi_ban.dia_chi", "nguoi_ban.dien_thoai",
    "nguoi_ban.so_tai_khoan", "nguoi_mua.ten", "nguoi_mua.ten_nguoi_mua",
    "nguoi_mua.ma_so_thue", "nguoi_mua.dia_chi", "nguoi_mua.cccd",
]


def get_flat(rec, path):
    cur = rec
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=DEFAULT_DIR)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    src = args.dir
    files = []
    for sub in ("incoming", "outgoing"):
        d = os.path.join(src, sub)
        if os.path.isdir(d):
            files += [(sub, os.path.join(d, f)) for f in sorted(os.listdir(d)) if f.endswith(".xml")]
    if not files:
        print("no XML found under " + src)
        return 2

    recs, errors = [], []
    for sub, p in files:
        try:
            rec, meta = parse(p)
        except Exception as e:
            errors.append("%s: %s" % (os.path.basename(p), e))
            continue
        rec["_meta"] = meta
        rec["_store"] = sub
        recs.append(rec)

    out = os.path.join(src, "TRUTH.jsonl")
    with io.open(out, "w", encoding="utf-8", newline="\n") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    cov = collections.Counter()
    for r in recs:
        for fp in FLAT_FIELDS:
            if get_flat(r, fp) not in (None, ""):
                cov[fp] += 1
    prov = collections.Counter(r["_meta"]["provider_mst"] or "(none)" for r in recs)
    qr = sum(1 for r in recs if r["_meta"]["has_qr"])
    items = sum(r["_meta"]["item_count"] for r in recs)

    print("parsed %d invoices from %d files (%d errors)" % (len(recs), len(files), len(errors)))
    print("wrote " + out)
    print("line items total: %d | invoices with QR payload: %d" % (items, qr))
    print("\nfield coverage (invoices with a non-empty value):")
    for fp in FLAT_FIELDS:
        print("   %-26s %4d / %d" % (fp, cov[fp], len(recs)))
    print("\nproviders:")
    for k, v in prov.most_common():
        print("   %-14s %d" % (k, v))
    if errors:
        print("\nerrors (first 10):")
        for e in errors[:10]:
            print("   " + e)
    if args.verbose:
        for r in recs[:2]:
            print(json.dumps(r, ensure_ascii=False, indent=1)[:1200])
    return 0


if __name__ == "__main__":
    sys.exit(main())

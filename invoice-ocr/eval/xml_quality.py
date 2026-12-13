# -*- coding: utf-8 -*-
"""Data-quality and field-presence checks over data/hddt_xml/TRUTH.jsonl.

Answers: which of the 25 schema fields are always present, which are
provider-optional, and whether the invoices are internally consistent.
"""
from __future__ import annotations
import collections
import io
import json
import os
import sys
from decimal import Decimal, InvalidOperation

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRUTH = os.path.join(ROOT, "data", "hddt_xml", "TRUTH.jsonl")


def dec(v):
    if v in (None, ""):
        return None
    try:
        return Decimal(str(v).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None


def load():
    rows = []
    with io.open(TRUTH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def main():
    rows = load()
    if not rows:
        print("TRUTH.jsonl is empty; run python -m eval.xml_truth first")
        return 2
    print("invoices: %d" % len(rows))

    ids = collections.Counter((r.get("ky_hieu_hoa_don"), r.get("so_hoa_don"),
                               (r.get("nguoi_ban") or {}).get("ma_so_thue")) for r in rows)
    dup = [k for k, v in ids.items() if v > 1]
    print("distinct invoice identities: %d | duplicated identities: %d" % (len(ids), len(dup)))

    line_ok = line_bad = 0
    tot_ok = tot_bad = 0
    for r in rows:
        items = r.get("chi_tiet_hang_hoa") or []
        s = sum((dec(i.get("thanh_tien")) or Decimal(0)) for i in items)
        sub = dec(r.get("tong_tien_chua_thue"))
        tax = dec(r.get("tien_thue_gtgt")) or Decimal(0)
        tot = dec(r.get("tong_tien_thanh_toan"))
        if sub is None:
            continue
        if abs(s - sub) <= Decimal(1):
            line_ok += 1
        else:
            line_bad += 1
        if tot is not None and abs((sub + tax) - tot) <= Decimal(1):
            tot_ok += 1
        elif tot is not None:
            tot_bad += 1
    print("line items sum == subtotal : %d ok / %d mismatch" % (line_ok, line_bad))
    print("subtotal + VAT == total    : %d ok / %d mismatch" % (tot_ok, tot_bad))

    lens = collections.Counter(len(r.get("so_hoa_don") or "") for r in rows)
    print("invoice-number string lengths: " + ", ".join("%d chars:%d" % (k, v) for k, v in sorted(lens.items())))

    print("\nfield presence by provider (share of that provider's invoices with a value):")
    byprov = collections.defaultdict(list)
    for r in rows:
        byprov[(r.get("_meta") or {}).get("provider_mst") or "(none)"].append(r)
    keys = [
        ("ma_cqt", lambda r: r.get("ma_cqt")),
        ("so_tien_bang_chu", lambda r: r.get("so_tien_bang_chu")),
        ("buyer.name", lambda r: (r.get("nguoi_mua") or {}).get("ten")),
        ("buyer.taxcode", lambda r: (r.get("nguoi_mua") or {}).get("ma_so_thue")),
        ("buyer.rep", lambda r: (r.get("nguoi_mua") or {}).get("ten_nguoi_mua")),
        ("seller.address", lambda r: (r.get("nguoi_ban") or {}).get("dia_chi")),
        ("seller.bank", lambda r: (r.get("nguoi_ban") or {}).get("so_tai_khoan")),
        ("rate", lambda r: r.get("thue_suat")),
    ]
    hdr = "provider      n  " + "  ".join(k for k, _ in keys)
    print(hdr)
    for p, rs in sorted(byprov.items(), key=lambda kv: -len(kv[1])):
        n = len(rs)
        cells = []
        for _, fn in keys:
            c = sum(1 for r in rs if fn(r) not in (None, ""))
            cells.append("%4d%%" % (100 * c // n))
        print("%-12s %4d  %s" % (p, n, " ".join(cells)))

    rates = collections.Counter()
    for r in rows:
        for part in (r.get("thue_suat") or "").split(","):
            if part:
                rates[part] += 1
    print("\ntax rate values seen: " + ", ".join("%s:%d" % (k, v) for k, v in rates.most_common(10)))

    n_items = sum(len(r.get("chi_tiet_hang_hoa") or []) for r in rows)
    no_unit = sum(1 for r in rows for i in (r.get("chi_tiet_hang_hoa") or []) if not i.get("don_vi_tinh"))
    print("line items: %d | items without a unit: %d" % (n_items, no_unit))
    return 0


if __name__ == "__main__":
    sys.exit(main())

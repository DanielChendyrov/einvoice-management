"""
TT78 / Decree 123 XML parser for Vietnamese e-invoices.

The XML format is regulated by Tổng Cục Thuế (Vietnamese General Department
of Taxation). All vendors (MISA MeInvoice, Bkav, Viettel-eInvoice, FPT, etc.)
emit the same canonical XML when issuing an e-invoice — only the rendered
PDF varies. So parsing this XML once gives us 100%-accurate field data for
ANY TT78-compliant invoice, regardless of which vendor issued it.

Schema reference: official XSD published at hoadondientu.gdt.gov.vn.

Element name reference (Vietnamese abbreviations, mostly):
  HDon       — Hóa đơn (Invoice, the root)
  DLHDon     — Dữ liệu hóa đơn (Invoice data)
  TTChung    — Thông tin chung (General info: number, symbol, date)
  KHHDon     — Ký hiệu hóa đơn (Invoice symbol, e.g. "1C26TAA")
  SHDon      — Số hóa đơn (Invoice number)
  NLap       — Ngày lập (Issue date, ISO format)
  HTTToan    — Hình thức thanh toán (Payment method, e.g. "TM/CK")
  NDHDon     — Nội dung hóa đơn (Invoice content)
  NBan       — Người bán (Seller block)
  NMua       — Người mua (Buyer block)
  Ten        — Tên (Name)
  MST        — Mã số thuế (Tax code)
  DCh / DChi — Địa chỉ (Address — vendors use one or the other)
  HVTNMHang  — Họ và tên người mua hàng (Individual buyer's name)
  DSHHDVu    — Danh sách hàng hóa dịch vụ (Line item list)
  HHDVu      — Hàng hóa dịch vụ (One line item)
  STT        — Số thứ tự (Row number)
  THHDVu     — Tên hàng hóa dịch vụ (Product name)
  DVTinh     — Đơn vị tính (Unit of measure)
  SLuong     — Số lượng (Quantity)
  DGia       — Đơn giá (Unit price)
  ThTien     — Thành tiền (Line total)
  TSuat      — Thuế suất (VAT rate)
  TToan      — Tổng toán (Totals block)
  TgTCThue   — Tổng tiền chưa thuế (Subtotal)
  TgTThue    — Tổng tiền thuế (VAT total)
  TgTTTBSo   — Tổng tiền thanh toán bằng số (Grand total, numeric)
  TgTTTBChu  — Tổng tiền thanh toán bằng chữ (Grand total, in words)
  THTTLTSuat — Tổng hợp thuế theo loại thuế suất (VAT breakdown by rate)
  LTSuat     — Loại thuế suất (One VAT rate bucket)
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from typing import Optional

from schema import OcrInvoiceData, OcrLineItem, OcrBuyerData, OcrSellerData


def _txt(elem: Optional[ET.Element], path: str) -> Optional[str]:
    """Find a child by path, return stripped text or None."""
    if elem is None:
        return None
    found = elem.find(path)
    if found is None or found.text is None:
        return None
    text = found.text.strip()
    return text or None


def _decimal(s: Optional[str]) -> Optional[Decimal]:
    if s is None or not s.strip():
        return None
    try:
        return Decimal(s.strip())
    except (InvalidOperation, ValueError):
        return None


def _vat_rate(s: Optional[str]) -> Optional[float]:
    """Parse VAT rate strings like '8%', '10', '0%' into float percentages."""
    if not s:
        return None
    m = re.search(r"\d+(?:[.,]\d+)?", s)
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", "."))
    except ValueError:
        return None


def _iso_to_ddmmyyyy(iso: Optional[str]) -> Optional[str]:
    """Normalise TT78 ISO date '2026-01-12T00:00:00' -> '12/01/2026'."""
    if not iso:
        return iso
    date_part = iso.split("T")[0]
    parts = date_part.split("-")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f"{parts[2]}/{parts[1]}/{parts[0]}"
    return iso


def parse_tt78_xml(xml_str: str) -> Optional[OcrInvoiceData]:
    """Parse a TT78 e-invoice XML string into OcrInvoiceData.

    Returns None if the XML can't be parsed or doesn't look like an invoice.
    Quietly tolerates missing fields — TT78 has optional elements and
    different vendors fill in different subsets.
    """
    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError:
        return None

    # The QR payload might wrap DLHDon inside HDon, or come bare. Cover both.
    dlh = root.find(".//DLHDon")
    if dlh is None:
        if root.tag == "DLHDon":
            dlh = root
        else:
            return None

    ttc = dlh.find("TTChung")
    nd = dlh.find("NDHDon")

    # ---- general info ----
    ky_hieu     = _txt(ttc, "KHHDon")
    so_hoa_don  = _txt(ttc, "SHDon")
    ngay_lap    = _iso_to_ddmmyyyy(_txt(ttc, "NLap"))
    payment     = _txt(ttc, "HTTToan")

    # ---- seller ----
    nban_el = nd.find("NBan") if nd is not None else None
    nguoi_ban: Optional[OcrSellerData] = None
    if nban_el is not None:
        nguoi_ban = OcrSellerData(
            ten=_txt(nban_el, "Ten"),
            ma_so_thue=_txt(nban_el, "MST"),
            dia_chi=_txt(nban_el, "DCh") or _txt(nban_el, "DChi"),
        )

    # ---- buyer ----
    nmua_el = nd.find("NMua") if nd is not None else None
    nguoi_mua: Optional[OcrBuyerData] = None
    if nmua_el is not None:
        nguoi_mua = OcrBuyerData(
            ten=_txt(nmua_el, "Ten"),
            ma_so_thue=_txt(nmua_el, "MST"),
            dia_chi=_txt(nmua_el, "DCh") or _txt(nmua_el, "DChi"),
            ten_nguoi_mua=_txt(nmua_el, "HVTNMHang"),
        )

    # ---- line items ----
    chi_tiet: list[OcrLineItem] = []
    dshh = nd.find("DSHHDVu") if nd is not None else None
    if dshh is not None:
        for hh in dshh.findall("HHDVu"):
            stt_raw = _txt(hh, "STT")
            try:
                stt = int(stt_raw) if stt_raw else len(chi_tiet) + 1
            except ValueError:
                stt = len(chi_tiet) + 1
            chi_tiet.append(OcrLineItem(
                stt=stt,
                ten_hang_hoa=_txt(hh, "THHDVu"),
                don_vi_tinh=_txt(hh, "DVTinh"),
                so_luong=_decimal(_txt(hh, "SLuong")),
                don_gia=_decimal(_txt(hh, "DGia")),
                thanh_tien=_decimal(_txt(hh, "ThTien")),
            ))

    # ---- totals ----
    tt = nd.find("TToan") if nd is not None else None
    tong_chua_thue = _decimal(_txt(tt, "TgTCThue"))
    tien_thue      = _decimal(_txt(tt, "TgTThue"))
    tong_thanh_toan = _decimal(_txt(tt, "TgTTTBSo"))
    bang_chu       = _txt(tt, "TgTTTBChu")

    # VAT rate breakdown is in TToan/THTTLTSuat/LTSuat[]/TSuat. Pick the first
    # non-zero rate; multi-rate invoices need richer schema later.
    thue_suat: Optional[float] = None
    if tt is not None:
        thtt = tt.find("THTTLTSuat")
        if thtt is not None:
            for ltsuat in thtt.findall("LTSuat"):
                rate = _vat_rate(_txt(ltsuat, "TSuat"))
                if rate is not None and rate > 0:
                    thue_suat = rate
                    break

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

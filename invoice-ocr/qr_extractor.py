"""
Tier 1 extractor: QR code → canonical TT78 XML.

For TT78-compliant e-invoices issued after 2022, the canonical data lives
in a regulator-defined XML. Many vendor PDFs embed either the XML itself
or a lookup URL in a QR code on the rendered invoice. When that's the case,
we can bypass OCR entirely and get 100%-accurate field data.

Payload taxonomy:

  - "xml"             Raw TT78 XML in the QR. Rare but happens with small
                      invoices. Parsed directly → done.
  - "url"             URL to a vendor's tra-cứu page. Needs a Tier-2 HTTP
                      adapter (meinvoice.vn, ehoadon.vn, gdt.gov.vn, …).
                      Surfaced for now, fetching deferred.
  - "vietqr_payment"  NAPAS VietQR for mobile-banking payment. NOT invoice
                      data — it's the customer-pays-the-bill QR on receipts.
                      Recognised so we don't waste time trying to parse it
                      as an invoice.
  - "unknown"         Anything else. Logged for inspection.

QR detection uses OpenCV (no new pip dep). If detection finds nothing at
the input resolution, we retry at 2× scale — invoice QRs are small (~1.5cm)
and a 180-DPI PDF render lands them right at the detector's lower bound.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

import cv2
import numpy as np

from schema import OcrInvoiceData


# --------------------------------------------------------------------------
# Decoding (with adaptive retry at higher resolution)
# --------------------------------------------------------------------------

def _decode_at_native(img_bgr: np.ndarray) -> List[str]:
    """Single-pass decode at the image's native resolution."""
    detector = cv2.QRCodeDetector()
    try:
        ok, decoded_info, _pts, _qrs = detector.detectAndDecodeMulti(img_bgr)
    except cv2.error:
        return []
    if not ok or decoded_info is None:
        return []
    return [s for s in decoded_info if s]


def decode_qr_codes(img_bgr: np.ndarray) -> List[str]:
    """Decode every QR in the image. Returns decoded payload strings.

    Adaptive: if nothing decodes at native scale, retries at 2× upscale.
    Invoice QRs are typically too small at 180-DPI PDF renders for the
    OpenCV detector — the upscale routinely unblocks them.
    """
    payloads = _decode_at_native(img_bgr)
    if payloads:
        return payloads

    h, w = img_bgr.shape[:2]
    if max(h, w) > 4500:
        # Already huge; further upscaling won't help.
        return []
    upscaled = cv2.resize(
        img_bgr, (w * 2, h * 2), interpolation=cv2.INTER_CUBIC,
    )
    return _decode_at_native(upscaled)


# --------------------------------------------------------------------------
# Payload classification
# --------------------------------------------------------------------------

def classify_payload(payload: str) -> str:
    """One of: 'xml', 'url', 'vietqr_payment', 'unknown'."""
    s = payload.lstrip()
    if s.startswith("<?xml") or s.startswith("<HDon") or s.startswith("<hdon"):
        return "xml"
    try:
        u = urlparse(payload)
        if u.scheme in ("http", "https") and u.netloc:
            return "url"
    except Exception:
        pass
    # VietQR / NAPAS EMV QR payment format always starts with the "00 02 01"
    # Payload Format Indicator (literal characters "000201" in the string).
    if s.startswith("000201") and len(s) >= 30:
        return "vietqr_payment"
    return "unknown"


# --------------------------------------------------------------------------
# Tier-1 entry point
# --------------------------------------------------------------------------

def try_qr_extraction(
    img_bgr: np.ndarray,
) -> Tuple[Optional[OcrInvoiceData], List[Dict[str, str]]]:
    """Decode QRs, attempt to extract invoice data, surface diagnostics.

    Returns:
        (data, payload_info) where:
            data is OcrInvoiceData iff a QR contained parseable TT78 XML.
            payload_info is a list of {kind, payload} dicts for every QR
                detected on the image — surfaced into the orchestrator's
                raw_response for debugging.
    """
    from tt78 import parse_tt78_xml

    raw_payloads = decode_qr_codes(img_bgr)
    classified = [
        {"kind": classify_payload(p), "payload": p}
        for p in raw_payloads
    ]

    for item in classified:
        if item["kind"] != "xml":
            continue
        try:
            data = parse_tt78_xml(item["payload"])
            if data is not None:
                return data, classified
        except Exception:
            continue

    return None, classified

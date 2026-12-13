"""
Provider classifier — router of the multi-template KIE architecture.

Every TT78 invoice is regulated content rendered by an e-invoice provider's
template. The same canonical fields (Số HĐ, MST, totals, line items) appear
on every invoice, but the *label wording, layout, bilingual annotations and
totals matrix* vary per provider — MISA's "Mã CQT" is Bkav's "Mã của Cơ quan
thuế"; FAST splits the line-item amount as "Thành tiền chưa có thuế GTGT"
where MISA writes "Thành tiền"; Bkav annotates every Vietnamese label with
English in parentheses where the others don't.

The classifier identifies the issuing provider so the pipeline can dispatch
to a template-specific extractor. The "generic" fallback is the existing
rule-based KIE — kept as a baseline both in production (for unknown vendors)
and in the thesis (as the comparison point).

Cues (in order of strength):

  1. Footer lookup URL  — definitive when present. Each provider prints a
                          stable tra-cứu URL in the footer of every invoice
                          they issue (e.g. "https://einvoice.fast.com.vn").
  2. Provider MST       — the software disclaimer at the bottom lists the
                          e-invoice provider's tax code; these are public
                          and stable.
  3. Brand keyword      — "meinvoice", "bkav", "fast", "viettel-einvoice",
                          "vnpt-invoice", "efy" appear in disclaimer text.
  4. Bilingual layout   — "(Seller)" / "(Buyer)" / "(Tax Code)" parens
                          patterns. Useful as a tiebreaker (Bkav uses it
                          consistently; some MISA templates also do).

Each cue contributes a weighted vote toward a provider; the highest-scoring
provider above MIN_CONFIDENCE wins, otherwise we return "generic".

References:
  - MISA  (MeInvoice)    MST 0101243150  meinvoice.vn / misa.vn
  - Bkav  (eHoadon)      MST 0101360697  ehoadon.vn / tracuu.ehoadon.vn
  - FAST  (eInvoice)     MST 0100727825  einvoice.fast.com.vn / fast.com.vn
  - Viettel (vInvoice)   MST 0100109106  vinvoice.viettel.vn
  - VNPT  (VNPT Invoice) MST 0100684378  vnpt-invoice.com.vn / vnpt.vn
  - EFY   (eInvoice)     MST 0102134867  efy.com.vn / einvoice.efy.com.vn
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence


# --------------------------------------------------------------------------
# Provider knowledge base
# --------------------------------------------------------------------------

# Canonical provider identifiers used throughout the pipeline.
PROVIDER_MISA    = "misa"
PROVIDER_BKAV    = "bkav"
PROVIDER_FAST    = "fast"
PROVIDER_VIETTEL = "viettel"
PROVIDER_VNPT    = "vnpt"
PROVIDER_EFY     = "efy"
PROVIDER_GENERIC = "generic"

ALL_PROVIDERS: tuple[str, ...] = (
    PROVIDER_MISA, PROVIDER_BKAV, PROVIDER_FAST,
    PROVIDER_VIETTEL, PROVIDER_VNPT, PROVIDER_EFY,
)


@dataclass(frozen=True)
class _ProviderProfile:
    """Static knowledge about how a provider's invoices fingerprint."""
    id: str
    display: str
    # Substrings (case-insensitive) we expect in the lookup URL printed at
    # the bottom of every invoice this provider issues.
    url_substrings: tuple[str, ...]
    # The e-invoice software vendor's MST. Stable; rarely changes.
    vendor_mst: tuple[str, ...]
    # Brand keywords that appear in the disclaimer / "Phát hành bởi …" line.
    brand_keywords: tuple[str, ...]


_PROFILES: tuple[_ProviderProfile, ...] = (
    _ProviderProfile(
        id=PROVIDER_MISA, display="MISA meInvoice",
        url_substrings=("meinvoice.vn", "misa.vn"),
        vendor_mst=("0101243150",),
        brand_keywords=("misa", "meinvoice"),
    ),
    _ProviderProfile(
        id=PROVIDER_BKAV, display="Bkav eHoadon",
        url_substrings=("ehoadon.vn", "tracuu.ehoadon.vn", "bkav.com"),
        vendor_mst=("0101360697",),
        brand_keywords=("bkav", "ehoadon"),
    ),
    _ProviderProfile(
        id=PROVIDER_FAST, display="FAST eInvoice",
        url_substrings=("einvoice.fast.com.vn", "fast.com.vn"),
        vendor_mst=("0100727825",),
        brand_keywords=("fast", "einvoice.fast"),
    ),
    _ProviderProfile(
        id=PROVIDER_VIETTEL, display="Viettel vInvoice",
        url_substrings=("vinvoice.viettel.vn", "viettel.vn"),
        vendor_mst=("0100109106",),
        brand_keywords=("viettel-einvoice", "viettel-ca", "vinvoice"),
    ),
    _ProviderProfile(
        id=PROVIDER_VNPT, display="VNPT Invoice",
        url_substrings=("vnpt-invoice.com.vn", "vnpt-ca.vn", "vnpt.vn"),
        vendor_mst=("0100684378",),
        brand_keywords=("vnpt-invoice", "vnpt invoice"),
    ),
    _ProviderProfile(
        id=PROVIDER_EFY, display="EFY eInvoice",
        url_substrings=("einvoice.efy.com.vn", "efy.com.vn"),
        vendor_mst=("0102134867",),
        brand_keywords=("efy",),
    ),
)

_PROFILE_BY_ID: dict[str, _ProviderProfile] = {p.id: p for p in _PROFILES}


# --------------------------------------------------------------------------
# Scoring weights
# --------------------------------------------------------------------------

# Sum of all weights for a single provider is unbounded; we cap the final
# confidence at 1.0 in classify(). Weights tuned so any one strong cue
# (URL match) alone clears MIN_CONFIDENCE, but a single brand-keyword or
# bilingual hit does not.
_WEIGHT_URL          = 0.70   # definitive when found
_WEIGHT_VENDOR_MST   = 0.55   # very strong; only weaker than URL because of OCR digit errors
_WEIGHT_BRAND_KEYW   = 0.35   # softer (brand mentioned in text)
_WEIGHT_BILINGUAL    = 0.15   # tiebreaker only

# Minimum total score for a provider to "win" the classification.
MIN_CONFIDENCE = 0.50


# --------------------------------------------------------------------------
# Result type
# --------------------------------------------------------------------------

@dataclass
class ClassificationResult:
    """The classifier's output for downstream dispatching and audit."""
    provider: str                       # canonical id, or "generic" if none clear
    confidence: float                   # 0.0–1.0
    evidence: List[str] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "provider": self.provider,
            "confidence": round(self.confidence, 3),
            "evidence": list(self.evidence),
            "scores": {k: round(v, 3) for k, v in self.scores.items()},
        }


# --------------------------------------------------------------------------
# Cue detectors
# --------------------------------------------------------------------------

_BILINGUAL_PAREN = re.compile(r"\([A-Za-z][A-Za-z .\-/]{2,}\)")
_MST_TOKEN = re.compile(r"\b\d{10}(?:-\d{3})?\b")


def _norm(s: str) -> str:
    return s.lower()


def _hit_url(text_norm: str, profile: _ProviderProfile) -> Optional[str]:
    for sub in profile.url_substrings:
        if sub in text_norm:
            return sub
    return None


def _hit_vendor_mst(all_msts: Iterable[str], profile: _ProviderProfile) -> Optional[str]:
    msts = set(all_msts)
    for mst in profile.vendor_mst:
        if mst in msts:
            return mst
    return None


def _hit_brand(text_norm: str, profile: _ProviderProfile) -> Optional[str]:
    for kw in profile.brand_keywords:
        if kw in text_norm:
            return kw
    return None


def _bilingual_density(text: str) -> int:
    """Count English-translation parens annotations like '(Seller)' / '(Tax Code)'.

    Useful as a Bkav signature — Bkav's TT78 templates annotate nearly every
    Vietnamese label this way, whereas MISA and FAST rarely do.
    """
    return len(_BILINGUAL_PAREN.findall(text))


# --------------------------------------------------------------------------
# Public entry point
# --------------------------------------------------------------------------

def classify_text(text: str) -> ClassificationResult:
    """Classify a provider from a single raw text blob.

    Convenience entry point for unit tests and PDF-text-only paths. The
    pipeline calls `classify_lines` with the OCR'd text_lines.
    """
    text_norm = _norm(text)
    all_msts = [m.group(0) for m in _MST_TOKEN.finditer(text)]
    return _classify(text_norm, text, all_msts)


def classify_lines(text_lines: Sequence) -> ClassificationResult:
    """Classify a provider from OCR'd TextLine objects.

    Accepts anything with a `.text` attribute (pipeline.TextLine). Joins
    the text in reading order so URL substrings and provider MSTs can be
    found across line splits the OCR may have introduced.
    """
    joined = " ".join(getattr(tl, "text", "") for tl in text_lines)
    return classify_text(joined)


def _classify(
    text_norm: str,
    text_raw: str,
    all_msts: Sequence[str],
) -> ClassificationResult:
    scores: dict[str, float] = {p.id: 0.0 for p in _PROFILES}
    evidence: dict[str, List[str]] = {p.id: [] for p in _PROFILES}

    for profile in _PROFILES:
        url_hit = _hit_url(text_norm, profile)
        if url_hit:
            scores[profile.id] += _WEIGHT_URL
            evidence[profile.id].append(f"url:{url_hit}")
        mst_hit = _hit_vendor_mst(all_msts, profile)
        if mst_hit:
            scores[profile.id] += _WEIGHT_VENDOR_MST
            evidence[profile.id].append(f"mst:{mst_hit}")
        brand_hit = _hit_brand(text_norm, profile)
        if brand_hit:
            scores[profile.id] += _WEIGHT_BRAND_KEYW
            evidence[profile.id].append(f"brand:{brand_hit}")

    # Bilingual annotations tend to bias toward Bkav specifically (its
    # templates always include "(English)" after every Vietnamese label).
    # We add a small bonus only when at least 5 bilingual parens appear,
    # i.e. the document is *systematically* bilingual rather than just
    # mentioning "VAT INVOICE" once.
    biling_count = _bilingual_density(text_raw)
    if biling_count >= 5:
        scores[PROVIDER_BKAV] += _WEIGHT_BILINGUAL
        evidence[PROVIDER_BKAV].append(f"bilingual:{biling_count}")

    # Pick the winner.
    best_id = max(scores, key=lambda k: scores[k])
    best_score = scores[best_id]
    if best_score < MIN_CONFIDENCE:
        return ClassificationResult(
            provider=PROVIDER_GENERIC,
            confidence=round(min(best_score, 0.99), 3),
            evidence=evidence[best_id],  # surface best candidate's clues
            scores={k: v for k, v in scores.items()},
        )
    return ClassificationResult(
        provider=best_id,
        confidence=round(min(best_score, 1.0), 3),
        evidence=evidence[best_id],
        scores={k: v for k, v in scores.items()},
    )


def display_name(provider: str) -> str:
    """Human-readable provider name for logs and reports."""
    if provider == PROVIDER_GENERIC:
        return "Generic / Unknown"
    p = _PROFILE_BY_ID.get(provider)
    return p.display if p else provider

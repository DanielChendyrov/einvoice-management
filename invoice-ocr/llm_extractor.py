"""
LLM-assisted extraction fallback.

When the schema-anchored extractor + TT78 validators produce a result
that fails the regulated cross-checks (subtotal+VAT ≠ total, MST fails
checksum, amount-in-words ≠ numeric, etc.), the pipeline can escalate
the OCR text to a Vietnamese-capable language model and ask it to
re-extract the canonical fields directly. The model's output is then
fed back through the SAME validators — only an LLM answer that also
passes the regulated arithmetic is accepted.

This module exposes a provider-agnostic interface so the user can plug
their LLM of choice without touching the pipeline:

    class LLMClient(Protocol):
        def complete(self, system: str, prompt: str) -> str: ...

Concrete adapters (Anthropic Claude, OpenAI, a local Vietnamese model
loaded via transformers, etc.) implement that one method. Each adapter
is a 10–20 line shim — see the bottom of this file for a Claude example.

Why an LLM at all?
------------------
Schema-anchored extraction + validators handle the *known* templates and
their regulated arithmetic. Genuinely novel templates — a new e-invoice
provider, a retail receipt format we've never indexed, an OCR-mangled
phone photo — may still leak. The LLM is the long-tail safety net,
constrained by validators so it can't quietly fabricate numbers: any LLM
answer that would let `subtotal + VAT ≠ total` is rejected and the
invoice is flagged for human review instead.

In the thesis evaluation chapter, this gives the comparison curve a
fourth point:

    rule-only baseline  →  schema-anchored  →  +validators  →  +LLM fallback

with a clear ablation showing what each layer contributes to per-field F1.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable, List, Optional, Protocol, Sequence

from schema import OcrInvoiceData, OcrLineItem, OcrBuyerData, OcrSellerData


# --------------------------------------------------------------------------
# Provider-agnostic interface
# --------------------------------------------------------------------------

class LLMClient(Protocol):
    """A minimal completion-style client. Adapters implement `complete`
    and may freely encode whichever HTTP/SDK call is appropriate for
    their provider."""
    def complete(self, system: str, prompt: str) -> str: ...


# --------------------------------------------------------------------------
# Prompt construction
# --------------------------------------------------------------------------

# The system prompt orients the model on the task: it is extracting
# fields from a Vietnamese TT78 e-invoice. We DO NOT include layout
# information — the LLM only sees OCR text. This matches the deployment
# scenario where the rest of the pipeline already failed.
_SYSTEM_PROMPT = """\
Bạn là trợ lý chuyên trích xuất thông tin từ hóa đơn điện tử Việt Nam
tuân thủ Thông tư 78/2021/TT-BTC. Người dùng sẽ gửi cho bạn nội dung văn
bản đã được OCR từ một hóa đơn (có thể chứa lỗi nhận dạng ký tự, dấu
tiếng Việt sai, hoặc dòng bị tách). Nhiệm vụ của bạn là trả về duy nhất
một đối tượng JSON đúng theo lược đồ dưới đây, không kèm bất kỳ chú
thích hay markdown nào khác:

{
  "ky_hieu_hoa_don":      string | null,
  "so_hoa_don":           string | null,
  "ngay_lap":             "DD/MM/YYYY" | null,
  "hinh_thuc_thanh_toan": string | null,
  "nguoi_ban": {
    "ten":         string | null,
    "ma_so_thue":  string | null,
    "dia_chi":     string | null
  } | null,
  "nguoi_mua": {
    "ten":            string | null,
    "ten_nguoi_mua":  string | null,
    "ma_so_thue":     string | null,
    "dia_chi":        string | null
  } | null,
  "chi_tiet_hang_hoa": [
    {
      "stt":          int,
      "ten_hang_hoa": string,
      "don_vi_tinh":  string | null,
      "so_luong":     number | null,
      "don_gia":      number | null,
      "thanh_tien":   number | null
    }
  ],
  "tong_tien_chua_thue":   number | null,
  "thue_suat":             number | null,
  "tien_thue_gtgt":        number | null,
  "tong_tien_thanh_toan":  number | null,
  "so_tien_bang_chu":      string | null
}

Quy tắc bắt buộc:
- Số tiền là số nguyên đồng (không có dấu phân tách hàng nghìn, không có .00).
- Mã số thuế là 10 hoặc 13 chữ số liền nhau, không có khoảng trắng.
- Ngày lập theo định dạng DD/MM/YYYY ngay cả khi hóa đơn ghi "Ngày X tháng Y năm Z".
- Nếu không trích xuất được trường nào, trả về null cho trường đó.
- Tổng tiền chưa thuế + Tiền thuế GTGT PHẢI bằng Tổng tiền thanh toán.
"""


_USER_PROMPT_TEMPLATE = """\
Đây là toàn bộ nội dung OCR của một hóa đơn:

```
{ocr_text}
```

{hint_block}Hãy trả về JSON theo đúng lược đồ đã mô tả.
"""


def _build_user_prompt(ocr_text: str, hint: Optional[dict]) -> str:
    """Optionally include a hint block carrying what the rule-based
    extractor already found, so the LLM can correct rather than start
    from scratch. Hints make the LLM's job easier and the output more
    consistent with the rest of the pipeline."""
    hint_block = ""
    if hint:
        hint_block = (
            "Gợi ý: hệ thống quy tắc đã trích xuất được kết quả sơ bộ "
            "sau đây nhưng một số trường KHÔNG vượt qua kiểm tra số học "
            "TT78. Hãy sửa các trường sai và giữ nguyên các trường đúng:\n"
            f"```json\n{json.dumps(hint, ensure_ascii=False, indent=2)}\n```\n\n"
        )
    return _USER_PROMPT_TEMPLATE.format(ocr_text=ocr_text, hint_block=hint_block)


# --------------------------------------------------------------------------
# Output parsing
# --------------------------------------------------------------------------

def _strip_code_fences(s: str) -> str:
    """LLMs sometimes wrap JSON in ```json … ``` despite instructions
    to the contrary. Strip those before parsing."""
    s = s.strip()
    if s.startswith("```"):
        # Drop the opening fence (and optional language tag).
        s = s.split("\n", 1)[1] if "\n" in s else s[3:]
        if s.endswith("```"):
            s = s[: -3]
    return s.strip()


def _parse_llm_json(raw: str) -> dict:
    """Parse the model's response; raise ValueError if it isn't usable."""
    cleaned = _strip_code_fences(raw)
    try:
        obj = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(f"LLM did not return valid JSON: {e}") from e
    if not isinstance(obj, dict):
        raise ValueError(f"LLM returned {type(obj).__name__}, expected object")
    return obj


def _build_invoice_data(obj: dict) -> OcrInvoiceData:
    """Map an LLM-produced dict to the OcrInvoiceData pydantic model."""
    def seller(d: Any) -> Optional[OcrSellerData]:
        if not isinstance(d, dict):
            return None
        if not any(d.get(k) for k in ("ten", "ma_so_thue", "dia_chi")):
            return None
        return OcrSellerData(
            ten=d.get("ten"),
            ma_so_thue=d.get("ma_so_thue"),
            dia_chi=d.get("dia_chi"),
        )

    def buyer(d: Any) -> Optional[OcrBuyerData]:
        if not isinstance(d, dict):
            return None
        if not any(d.get(k) for k in ("ten", "ten_nguoi_mua", "ma_so_thue", "dia_chi")):
            return None
        return OcrBuyerData(
            ten=d.get("ten"),
            ten_nguoi_mua=d.get("ten_nguoi_mua"),
            ma_so_thue=d.get("ma_so_thue"),
            dia_chi=d.get("dia_chi"),
        )
    items: List[OcrLineItem] = []
    for i, li in enumerate(obj.get("chi_tiet_hang_hoa") or [], start=1):
        if not isinstance(li, dict):
            continue
        items.append(OcrLineItem(
            stt=int(li.get("stt") or i),
            ten_hang_hoa=li.get("ten_hang_hoa"),
            don_vi_tinh=li.get("don_vi_tinh"),
            so_luong=li.get("so_luong"),
            don_gia=li.get("don_gia"),
            thanh_tien=li.get("thanh_tien"),
        ))
    return OcrInvoiceData(
        ky_hieu_hoa_don=obj.get("ky_hieu_hoa_don"),
        so_hoa_don=obj.get("so_hoa_don"),
        ngay_lap=obj.get("ngay_lap"),
        hinh_thuc_thanh_toan=obj.get("hinh_thuc_thanh_toan"),
        nguoi_ban=seller(obj.get("nguoi_ban")),
        nguoi_mua=buyer(obj.get("nguoi_mua")),
        chi_tiet_hang_hoa=items,
        tong_tien_chua_thue=obj.get("tong_tien_chua_thue"),
        thue_suat=obj.get("thue_suat"),
        tien_thue_gtgt=obj.get("tien_thue_gtgt"),
        tong_tien_thanh_toan=obj.get("tong_tien_thanh_toan"),
        so_tien_bang_chu=obj.get("so_tien_bang_chu"),
    )


# --------------------------------------------------------------------------
# Top-level entry point
# --------------------------------------------------------------------------

@dataclass
class LLMResult:
    data: Optional[OcrInvoiceData]
    raw_response: Optional[str]
    error: Optional[str] = None


def extract_with_llm(
    text_lines: Sequence,
    client: Optional[LLMClient] = None,
    hint: Optional[dict] = None,
) -> LLMResult:
    """Run the LLM fallback. Returns LLMResult with .data or .error.

    `client` is the user-supplied adapter. If None, this returns an
    "LLM not configured" result without making a network call — the
    pipeline treats that as a no-op and falls back to the rule-based
    output.
    """
    if client is None:
        return LLMResult(
            data=None, raw_response=None,
            error="LLM client not configured; install an adapter to enable fallback",
        )
    # Concatenate text lines in reading order to build a single OCR blob.
    ordered = sorted(text_lines, key=lambda l: (l.bbox[1], l.bbox[0]))
    ocr_text = "\n".join(l.text for l in ordered)
    user_prompt = _build_user_prompt(ocr_text, hint)
    try:
        raw = client.complete(_SYSTEM_PROMPT, user_prompt)
    except Exception as e:
        return LLMResult(
            data=None, raw_response=None,
            error=f"{type(e).__name__}: {e}",
        )
    try:
        obj = _parse_llm_json(raw)
    except ValueError as e:
        return LLMResult(data=None, raw_response=raw, error=str(e))
    return LLMResult(data=_build_invoice_data(obj), raw_response=raw)


# --------------------------------------------------------------------------
# Example adapter — Anthropic Claude (commented out, requires `anthropic` SDK)
# --------------------------------------------------------------------------
#
# To enable Claude as the LLM fallback, install the SDK and instantiate the
# adapter once at app startup:
#
#     pip install anthropic
#
#     from llm_extractor import extract_with_llm
#
#     class ClaudeClient:
#         def __init__(self, api_key, model="claude-sonnet-4-6"):
#             import anthropic
#             self._anthropic = anthropic.Anthropic(api_key=api_key)
#             self._model = model
#
#         def complete(self, system, prompt):
#             msg = self._anthropic.messages.create(
#                 model=self._model,
#                 max_tokens=2048,
#                 system=system,
#                 messages=[{"role": "user", "content": prompt}],
#             )
#             return "".join(b.text for b in msg.content if hasattr(b, "text"))
#
#     client = ClaudeClient(api_key=os.environ["ANTHROPIC_API_KEY"])
#     result = extract_with_llm(text_lines, client=client, hint=rule_based_partial)
#
# Equivalent adapters for OpenAI, Google Gemini, or a local Vietnamese
# LLaMA-family model loaded via `transformers.AutoModelForCausalLM` are
# straightforward — they all reduce to "send system+prompt, return string."

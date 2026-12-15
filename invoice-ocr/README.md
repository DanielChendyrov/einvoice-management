# invoice-ocr — Vietnamese tax-invoice OCR pipeline

Python module that turns an invoice image into the JSON shape consumed by
`Codes/InvoiceApi/Services/IOcrService.cs`.

The pipeline is assembled from open-source pretrained pieces:

| Stage | Model | Role | Trained? |
| ----- | ----- | ---- | -------- |
| Preprocess | OpenCV | Deskew + denoise | n/a |
| Table detection | Microsoft Table Transformer (TATR) | Find table region(s) | Off-the-shelf |
| Text OCR | PaddleOCR (DBNet) + VietOCR | Detect + recognize Vietnamese text | Off-the-shelf |
| Table structure | PaddleOCR PP-Structure (SLANet) | Recover row/col/spans | Off-the-shelf, optionally fine-tune |
| KIE | rule-based (`kie.py`) | Map cells/lines → invoice fields | n/a |

Direct lineage for design choices: Bui/Nguyen/Pham 2025 (IGI book chapter,
in `Materials/`), and Cường's prior thesis which assembled effectively
the same stack with `~550` self-labeled images.

---

## Architecture — schema-anchored extraction + validators + LLM fallback

Real Vietnamese e-invoices are TT78-regulated content rendered by a small
set of e-invoice providers (MISA meInvoice, Bkav eHoadon, FAST eInvoice,
Viettel vInvoice, VNPT, EFY, …). The *fields* are the same on every
invoice. The *labels* and *layouts* differ per provider.

An earlier design routed extraction per provider, but that approach was
whack-a-mole: every new e-invoice software vendor required another module.
The current architecture instead inverts the unit of work — the
extractor is keyed by **TT78 field**, not by provider, and per-provider
knowledge collapses to a single schema file of label variants.

```
PDF / image
   │
   ▼
[OCR pipeline — TATR + PaddleOCR + VietOCR + SLANet]
   │  text_lines, cells, column_boundaries
   ▼
[provider_classifier]  ← diagnostic ONLY (analytics, not routing)
   │
   ▼
[extractors.schema_extractor]
   │   reads tt78_schema.yml.
   │   For each TT78 field: gather candidates by label-variant matching,
   │   filter by value pattern, pick by occurrence/position.
   ▼
[validators]
   │   TT78-regulated cross-checks:
   │     • MST checksum (Vietnamese 10-digit tax-code algorithm)
   │     • subtotal + VAT ≈ total
   │     • subtotal × rate ≈ VAT
   │     • line items: qty × price ≈ amount
   │     • Vietnamese amount-in-words ↔ numeric grand total
   │   Returns calibrated confidence in [0, 1].
   ▼
[llm_extractor]  ← optional, fires when validators flag inconsistency
   │   Sends OCR text + rule-based hint to a Vietnamese-capable LLM,
   │   parses JSON, RE-RUNS the same validators. Only accepted if it
   │   passes at least as well as the rule-based answer.
   ▼
OcrInvoiceData  (+ raw_response with validation report and diagnostics)
```

### Why this beats per-provider routing

- **Adding a new provider** = appending strings to `tt78_schema.yml`'s
  `labels:` lists. No new Python module, no new branch in the router.
- **Generalisation** is regulated rather than empirical: validators encode
  what TT78 actually requires (arithmetic consistency, MST format,
  amount-in-words ↔ numeric), so they catch errors on providers the
  extractor has never seen.
- **LLM fallback** is constrained by the same validators — the LLM can't
  quietly fabricate numbers, because any answer that breaks subtotal+VAT=total
  is rejected and the invoice is flagged for human review.

### Why the QR / lookup-code path is deprioritized

On the real corpus: none of the 11 real-invoice samples carries a QR with
TT78 XML or a lookup URL (when QRs appear, they're NAPAS VietQR payment
codes). Every invoice carries a printed `Tra cứu tại: <url>` + `Mã tra
cứu: <code>` block, but every vendor's tra-cứu portal is captcha-gated
with no public XML API. The QR extractor (`qr_extractor.py`) is retained
but only fires on rare PDFs that embed XML directly.

### Adding a new provider

1. Open `tt78_schema.yml`.
2. Append the provider's new label variants to the relevant fields' `labels:`
   lists. Examples:
   ```yaml
   nguoi_ban.ten:
     labels:
       - "đơn\\s*vị\\s*bán(\\s*hàng)?"     # existing — Bkav, classical
       - "tên\\s*người\\s*bán"             # existing — FAST
       - "đơn\\s*vị\\s*xuất\\s*hóa\\s*đơn"  # NEW — your new vendor's variant
   ```
3. (Optional, only for analytics) Add a `_ProviderProfile` entry in
   `provider_classifier._PROFILES` so the classifier can recognise this
   issuer in dashboard reporting.

No Python code changes for the extraction path itself. The shim modules
under `extractors/<vendor>.py` are deprecated but kept so existing
imports keep working; their original docstrings remain as documentation
of where each label variant came from.

### Four-point evaluation curve

The thesis evaluation compares four configurations against the labelled
real-invoice set:

| Tier | Configuration | What it proves |
| ---- | ------------- | -------------- |
| Baseline | rule-only KIE (original `kie.py`, no schema) | what a single-template extractor achieves |
| Schema | schema-anchored extractor over `tt78_schema.yml` | vocabulary generalisation across providers |
| + Validators | schema + TT78 arithmetic / checksum checks | precision contribution from regulated constraints |
| + LLM fallback | + Vietnamese LLM when validators flag inconsistency | long-tail safety net for genuinely novel templates |

Each tier is a strict superset of the previous, so the ablation table is
clean: every column should be ≥ the column to its left, and the gap is
the layer's contribution.

---

## File map

```txt
invoice-ocr/
├── requirements.txt
├── README.md                ← this file
├── schema.py                ← Pydantic types mirroring C# OcrInvoiceData
├── smoke_test.py            ← Day-1: verify all 4 models load
├── pipeline.py              ← Stages 1-5 + InvoiceOcrPipeline orchestrator
├── qr_extractor.py          ← Tier-0 QR → XML (rare; preserved for completeness)
├── tt78.py                  ← Canonical TT78 XML parser
├── provider_classifier.py   ← Diagnostics: maps invoice text to one of 6 providers (no longer routes extraction)
├── tt78_schema.yml          ← Canonical TT78 field schema (single source of truth)
├── validators.py            ← TT78-regulated cross-checks (MST checksum, totals arithmetic, amount-in-words)
├── llm_extractor.py         ← Optional LLM fallback (provider-agnostic; user plugs adapter)
├── extractors/              ← KIE extractors
│   ├── __init__.py             backward-compatible dispatch() shim
│   ├── schema_extractor.py     UNIVERSAL extractor — reads tt78_schema.yml
│   ├── generic.py              DEPRECATED — forwards to schema_extractor
│   ├── misa.py                 DEPRECATED — forwards to schema_extractor; docstring documents migrated vocabulary
│   ├── bkav.py                 DEPRECATED — see above
│   ├── fast.py                 DEPRECATED — see above
│   ├── viettel.py              DEPRECATED — see above
│   ├── vnpt.py                 DEPRECATED — see above
│   └── efy.py                  DEPRECATED — see above
├── kie.py                   ← Original rule-based extraction (kept as the baseline for the eval comparison)
├── eval/                    ← Evaluation harness
│   ├── make_labels.py          generates predicted.json + label.json seeds
│   └── eval_harness.py         scores classifier + per-provider field accuracy
├── gen_synthetic.py         ← Day-0: synthesize invoices + ground-truth JSON
├── run_e2e.py               ← CLI: image -> JSON
├── serve.py                 ← FastAPI wrapper for the .NET backend to call
└── samples/                 ← see samples/README.md for sourcing guide
    ├── public/                 tier 1: downloaded template images
    ├── synthetic/              tier 2: gen_synthetic.py output
    └── real_invoices/          tier 3: real photographed/PDF invoices
```

---

## Setup (Windows laptop, CPU)

> **Requires Python 3.10 or 3.11.** Newer Python (3.12+) lacks prebuilt
> wheels for `paddlepaddle 2.6.1` and `numpy<2`, which forces source builds
> via Meson. On Windows, Meson writes native-file config using `cp1252`,
> which fails on this project's Vietnamese path (`Tài liệu…`). Stay on
> 3.10 / 3.11 and pip will only fetch wheels — no source builds, no Unicode
> grief.

If you don't have 3.11 already:

```powershell
# Install Python 3.11 from https://www.python.org/downloads/release/python-3119/
# (pick the 64-bit installer, tick "Add to PATH"). Then verify:
py -3.11 --version
```

Create the venv against 3.11 specifically:

```powershell
cd "D:\Codes\MSE\Tài liệu khóa luận\Codes\invoice-ocr"

# If a broken .venv already exists from an earlier attempt, scrub it first:
Remove-Item -Recurse -Force .venv -ErrorAction SilentlyContinue

py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1

# Belt-and-suspenders: tell Python to use UTF-8 for all I/O. Harmless if
# your wheels are pure-binary, helpful if anything ever falls back to
# source builds.
$env:PYTHONUTF8 = "1"

python -m pip install --upgrade pip
pip install -r requirements.txt
```

Verify:

```powershell
python -c "import sys; print(sys.version)"            # should say 3.11.x
python -c "import torch, paddle, paddleocr, vietocr"  # no errors = good
```

### Model weights and offline operation

The pipeline is offline by default: at inference time it never reaches the
Internet. All weights are read from local caches:

- `~/.cache/huggingface` - TableTransformer (`microsoft/table-transformer-detection`)
- `~/.paddleocr/whl` - PaddleOCR detection and PP-Structure SLANet
- `~/.cache/vietocr/vgg_transformer.pth` - VietOCR recognition (override with
  `INVOICE_OCR_VIETOCR_WEIGHTS`)
- VietOCR's YAML config is vendored at `configs/vietocr_vgg_transformer.yml`;
  upstream `Cfg.load_config_from_name()` fetched it over HTTP on every start,
  which the pipeline no longer calls.

On a fresh machine, populate those caches once during setup and then go offline:

```powershell
$env:INVOICE_OCR_ALLOW_DOWNLOAD = "1"   # first-time setup only
python run_e2e.py <sample-image-or-pdf>
$env:INVOICE_OCR_ALLOW_DOWNLOAD = ""
```

Without the flag, a missing weight raises `FileNotFoundError` naming the cache
path it expected, instead of silently downloading.

---

## Day 0: get sample invoices to test against

You need at least one Vietnamese GTGT invoice image before the pipeline is
worth running. Three sources, in order of effort — see
`samples/README.md` for the long version.

**Fastest** — download 5–10 public template PNGs by searching
`mẫu hóa đơn GTGT điện tử` / `hóa đơn điện tử mẫu TT78`. Drop them in
`samples/public/`. These are clean renders with no photographic noise,
ideal for first-run debugging.

**Most useful** — generate synthetic invoices with `gen_synthetic.py`:

```powershell
python gen_synthetic.py --n 20 --font "C:/Windows/Fonts/tahoma.ttf"
# default --out is samples/synthetic/
```

You get `invoice_NNNN.png` plus `invoice_NNNN.json` (ground truth in the
schema the pipeline produces). The JSON is the unlock — it lets you compute
end-to-end field-level F1, which the IGI paper does not report and which
makes a defensible thesis contribution.

Pass `--font` to a TTF that covers Vietnamese diacritics (Tahoma, Arial,
DejaVu Sans). Without one, you'll see "?" boxes where the diacritics
should be.

**Best for evaluation** — photographed real invoices, when supervisor or
colleagues come through with samples. Drop those in `samples/real/`. You
don't need these to start; they go into the held-out test set.

---

## Day 1: smoke test

The single most useful first action — confirm the four model libraries
coexist in your venv before writing any pipeline code.

```powershell
python smoke_test.py
# or, with a sample image to also exercise inference:
python smoke_test.py --image samples/synthetic/invoice_0000.png
```

Pass criteria: four `[OK]` lines and a `Summary` block of all-OK.
If something fails, that's the dependency you debug next.

Likely first failures and fixes:

- `paddlepaddle` install fails → install Visual C++ Redistributable, reinstall
- `vietocr` complains about `gdown` / Drive download → re-run, transient
- `numpy >= 2.0` ABI break → `pip install "numpy<2"` then reinstall paddleocr

---

## Day 2-3: end-to-end on a sample image

```powershell
python run_e2e.py samples/synthetic/invoice_0000.png --out out.json --debug
```

You should see a JSON `OcrResult` with:

- `success: true`
- a partially filled `data.nguoi_ban.ma_so_thue` (MST regex hits)
- empty `chi_tiet_hang_hoa` (line items — wired up in week 2)
- `raw_response` summarising stage counts (text lines, cells, tables)

This output is the contract for the .NET side. The dashboard's
correction UI is what closes the gap on missing fields.

---

## Day 4-7: serve it to the .NET API

```powershell
uvicorn serve:app --reload --port 8000
# health check: http://localhost:8000/health
# scan endpoint: POST multipart 'file' to http://localhost:8000/api/scan
```

Then add a sibling to `MockOcrService` in the .NET project:

```csharp
// Codes/InvoiceApi/Services/HttpOcrService.cs
public class HttpOcrService : IOcrService
{
    private readonly HttpClient _http;
    public HttpOcrService(HttpClient http) => _http = http;

    public async Task<OcrResult> ExtractInvoiceAsync(string imagePath, CancellationToken ct = default)
    {
        using var content = new MultipartFormDataContent();
        await using var fs = File.OpenRead(imagePath);
        content.Add(new StreamContent(fs), "file", Path.GetFileName(imagePath));
        var resp = await _http.PostAsync("api/scan", content, ct);
        resp.EnsureSuccessStatusCode();
        var body = await resp.Content.ReadAsStringAsync(ct);
        // OcrResult JSON shape matches IOcrService.OcrResult — but your
        // existing Mock returns the .NET DTO directly. Add a thin adapter
        // to map snake_case Pydantic → PascalCase C#.
        return JsonSerializer.Deserialize<OcrResult>(body, _snakeCase)!;
    }
}
```

Wire it up in `Program.cs`:

```csharp
// builder.Services.AddScoped<IOcrService, MockOcrService>();
builder.Services.AddHttpClient<IOcrService, HttpOcrService>(c =>
    c.BaseAddress = new Uri(builder.Configuration["Ocr:BaseUrl"] ?? "http://localhost:8000"));
```

Behaviour-flag the swap so you can fall back to Mock when iterating on the
Python side.

---

## Evaluation workflow

The thesis's headline claim is *provider-aware KIE beats single-template
KIE*. To produce a defensible number for that claim:

1. Drop invoices into `samples/real_invoices/`. PDFs and images both work.
2. Bootstrap label files (one-time, slow because it runs the pipeline):
   ```powershell
   python -m eval.make_labels samples/real_invoices
   ```
   This writes `<filename>.predicted.json` (the OcrResult) and seeds
   `<filename>.label.json` next to each invoice.
3. Open each `<filename>.label.json` and:
   - Set `ground_truth_provider` to the real issuer (`misa`, `bkav`,
     `fast`, `viettel`, `vnpt`, `efy`, or `generic` for unknown).
   - Hand-correct any field the pipeline got wrong. Untouched fields are
     treated as accepted.
4. Score:
   ```powershell
   python -m eval.eval_harness samples/real_invoices
   # or, with detailed mismatch listings:
   python -m eval.eval_harness samples/real_invoices --include-misses
   ```
   You'll get classifier accuracy, a confusion table, and per-provider /
   per-field accuracy tables ready to paste into the thesis evaluation
   chapter.

`make_labels.py` never overwrites an existing `.label.json` — your human
edits are sacred. Pass `--force-relabel` only when you want to re-seed.

## Where the work actually lives

| Effort | Where |
| ------ | ----- |
| Easy wins | `extractors/{misa,bkav,fast}.py` — add the per-provider override helpers listed in each module's docstring (e.g. MISA's totals matrix, Bkav's buyer-name anchor, FAST's `Tên người bán` / `Tên người mua` leads) |
| Medium | `pipeline.py::TableStructureRecognizer.recognize` — parse the SLANet HTML output into `(row_start, row_end, col_start, col_end)` so `kie.py` can group cells by column. ~50 lines, well-defined. |
| Medium | Label 50-80 real invoices (any provider) and run `eval_harness` — this is the headline numbers chapter |
| Optional / thesis depth | Fine-tune SLANet on Vietnamese tables. See "Fine-tuning SLANet" below. |
| Risk | The first time you run a real invoice through. Plan for `--debug` outputs to be ugly; iterate. |

---

## Fine-tuning SLANet (optional, thesis depth)

Only worth doing once the rule-based pipeline plateaus.

Datasets in priority order:

1. Quân's 1,000-image labelled Vietnamese TSR set (ask supervisor)
2. The IGI paper's 379-image VTD (ask supervisor)
3. Self-label invoices from `samples/real/` (real photos, when available)
   or `samples/synthetic/` (controllable, ground-truth-ed) using PPOCRLabel
   or a copy of Quân's PyQt5 tool

Training run (per IGI paper §5.1): SLANet 7.7 MB model, batch 4, 60 epochs,
Adam, LR step 0.001 → 0.00025 → 0.0001 → 0.000025. Fits a Colab T4 in one
12h session. Use the `PaddleOCR/configs/table/SLANet.yml` recipe and
substitute the dataset path.

---

## What to escalate to your supervisor

1. Access to the VTD or Quân's labelled TSR dataset.
2. Whether the team is willing to share their fine-tuned SLANet checkpoint
   from the IGI paper. If yes, you skip the only training step entirely.
3. Real Vietnamese tax-invoice samples for the thesis evaluation set —
   ideally 50+ photographed invoices with permission to redact MSTs.
   Useful sources: their lab's existing collections, sanitized samples
   from the company's HDDT system, or colleagues' personal invoices.

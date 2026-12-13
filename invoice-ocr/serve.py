"""
FastAPI wrapper. The .NET InvoiceApi will call this over HTTP from
`HttpOcrService : IOcrService` (replacing MockOcrService).

Run locally:
    uvicorn serve:app --reload --port 8000

Endpoint:
    POST /api/scan   multipart file field 'file'
       -> 200 OcrResult (matches schema.OcrResult)
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, UploadFile

from pipeline import InvoiceOcrPipeline
from schema import OcrResult


app = FastAPI(title="Invoice OCR (thesis)")
_pipeline: InvoiceOcrPipeline | None = None


def _get_pipeline() -> InvoiceOcrPipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = InvoiceOcrPipeline()
    return _pipeline


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/scan", response_model=OcrResult)
async def scan(file: UploadFile = File(...)) -> OcrResult:
    suffix = Path(file.filename or "upload.jpg").suffix or ".jpg"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = Path(tmp.name)
    try:
        result = _get_pipeline().run(tmp_path)
        return result
    finally:
        tmp_path.unlink(missing_ok=True)

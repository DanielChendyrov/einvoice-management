"""
CLI for running the pipeline on a single image and dumping JSON.

    python run_e2e.py path/to/invoice.jpg
    python run_e2e.py path/to/invoice.jpg --out result.json --debug
"""
from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.json import JSON

from pipeline import InvoiceOcrPipeline


cli = typer.Typer(add_completion=False)
console = Console()


@cli.command()
def main(
    image: Path = typer.Argument(..., exists=True, dir_okay=False, readable=True),
    out: Path = typer.Option(None, "--out", help="Write JSON result to file."),
    debug: bool = typer.Option(False, "--debug", help="Print stage debug info."),
) -> None:
    pipeline = InvoiceOcrPipeline()
    result = pipeline.run(image)
    payload = result.model_dump(mode="json")

    if debug:
        console.print(JSON.from_data(payload))
    else:
        console.print_json(data={
            "success": result.success,
            "confidence": result.confidence,
            "data": payload.get("data"),
        })

    if out:
        out.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        console.print(f"[green]Wrote[/] {out}")


if __name__ == "__main__":
    cli()

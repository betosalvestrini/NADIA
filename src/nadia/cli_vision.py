"""CLI subcommands for Layer 5: Optical memory archiving and transient OCR recall."""

from __future__ import annotations

from pathlib import Path

import typer
from nadia_vision import (
    OpticalMemoryIndex,
    SubprocessOcrWorker,
    archive_conversation_turns,
    ensure_ppocr_onnx_model,
    evaluate_optical_recall_gate,
)
from rich.console import Console
from rich.panel import Panel

vision_app = typer.Typer(
    help="Layer 5: Archive chat pages to PNG and run transient OCR recall.",
    no_args_is_help=True,
)
console = Console()


@vision_app.command("setup")
def vision_setup() -> None:
    """Download the cross-platform PP-OCRv5 English ONNX model (~7.5 MB) for onnx-ppocr."""
    rec_path, dict_path = ensure_ppocr_onnx_model()
    size_mb = rec_path.stat().st_size / (1024**2)
    console.print(
        f"[green]Ready:[/green] {rec_path} ({size_mb:.1f} MB) + {dict_path.name}"
    )


@vision_app.command("archive")
def vision_archive(
    session: str = typer.Option("default", "--session"),
    turns: str = typer.Option(..., "--turns", help="Text or conversation turns to render to PNG."),
    turn_range: str = typer.Option("0-0", "--turn-range"),
    summary: str = typer.Option("", "--summary"),
    tag: list[str] | None = typer.Option(None, "--tag"),  # noqa: B008
) -> None:
    """Render conversation turns into compact grayscale PNG page(s) and index them."""
    idx = OpticalMemoryIndex()
    pages = archive_conversation_turns(
        idx,
        session_id=session,
        turns=turns,
        turn_range=turn_range,
        tags=list(tag or []),
        summary=summary,
    )
    for p in pages:
        console.print(f"[green]Archived[/green] {p.page_id} -> {p.image_path}")


@vision_app.command("ocr")
def vision_ocr(
    page_id: str | None = typer.Option(None, "--page-id"),
    image_path: str | None = typer.Option(None, "--image"),
    engine: str = typer.Option("auto", "--engine"),
) -> None:
    """Extract text from an archived PNG using a transient zero-residency OCR subprocess."""
    idx = OpticalMemoryIndex()
    target = Path(image_path) if image_path else None
    pid = page_id or "ad-hoc"
    if target is None and page_id:
        matches = [p for p in idx.list_pages() if p.page_id == page_id]
        if not matches:
            console.print(f"[red]Page not found:[/red] {page_id}")
            raise typer.Exit(code=1)
        target = Path(matches[0].image_path)
    if target is None:
        console.print("[red]Specify --page-id or --image.[/red]")
        raise typer.Exit(code=1)

    worker = SubprocessOcrWorker(engine=engine)
    rec = worker.extract_text(target, pid)
    gate = evaluate_optical_recall_gate(
        worker.last_engine or engine, rec.transient_ram_mb, worker.last_leaked_ram_mb
    )
    console.print(
        Panel(rec.extracted_text, title=f"OCR [{worker.last_engine}] {pid}", border_style="cyan")
    )
    console.print(
        f"[dim]Transient RAM: {rec.transient_ram_mb:.1f} MB | "
        f"Leaked: {worker.last_leaked_ram_mb:.1f} MB | "
        f"Elapsed: {worker.last_elapsed_ms:.1f} ms | "
        f"Gate 5: {'PASS' if gate.overall_pass else 'FAIL'}[/dim]"
    )


@vision_app.command("recall")
def vision_recall(
    query: str,
    run_ocr: bool = typer.Option(False, "--run-ocr"),
    limit: int = typer.Option(3, "--limit"),
    engine: str = typer.Option("auto", "--engine"),
) -> None:
    """Search archived pages, optionally invoking transient OCR on matched PNGs."""
    idx = OpticalMemoryIndex()
    worker = SubprocessOcrWorker(engine=engine) if run_ocr else None
    pairs = idx.recall_with_ocr(query, worker=worker, limit=limit)
    if not pairs:
        console.print("[yellow]No archived pages matched.[/yellow]")
        return
    for page, rec in pairs:
        body = rec.extracted_text if rec is not None else (page.summary or "(no summary)")
        console.print(
            Panel(body, title=f"{page.page_id} ({page.image_path})", border_style="green")
        )

"""CLI commands for N.A.D.I.A.'s zero-bloat SQLite FTS5 local document RAG index."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from nadia.rag.store import LocalDocIndex

docs_app = typer.Typer(
    help="Zero-bloat SQLite FTS5 local document RAG (PDF/MD/TXT/CSV/DOCX + transient OCR).",
    no_args_is_help=True,
)
_console = Console()


@docs_app.command("add")
def docs_add(
    path: Path = typer.Argument(..., help="File or folder to index locally."),  # noqa: B008
    collection: str = typer.Option("default", "--collection", "-c", help="Logical group name."),
    recursive: bool = typer.Option(False, "--recursive", "-r", help="Recurse into subfolders."),
    ocr: bool = typer.Option(
        True, "--ocr/--no-ocr", help="Run transient nadia-vision OCR on image files."
    ),
) -> None:
    """Index a local file or folder into SQLite FTS5 (0 MB permanent embedding RAM)."""
    idx = LocalDocIndex()
    target = path.expanduser()
    if target.is_dir():
        docs = idx.index_folder(
            target, collection=collection, recursive=recursive, allow_ocr=ocr
        )
        _console.print(f"Indexed [bold]{len(docs)}[/bold] document(s) from {target}.")
        for d in docs:
            _console.print(f"  - {d.filename} [{d.doc_id}] ({d.chunk_count} chunks)")
        return
    if not target.is_file():
        _console.print(f"[red]Path not found:[/red] {target}")
        raise typer.Exit(code=1)
    doc = idx.index_file(target, collection=collection, allow_ocr=ocr)
    _console.print(
        f"Indexed [bold]{doc.filename}[/bold] id=[cyan]{doc.doc_id}[/cyan] "
        f"({doc.chunk_count} chunks, collection={doc.collection})."
    )


@docs_app.command("list")
def docs_list() -> None:
    """List indexed local documents."""
    idx = LocalDocIndex()
    docs = idx.list_documents()
    if not docs:
        _console.print("No local documents indexed yet. Use: nadia docs add <path>")
        return
    tbl = Table(title="Indexed Local Documents (SQLite FTS5)")
    tbl.add_column("ID", style="cyan")
    tbl.add_column("Filename")
    tbl.add_column("Collection")
    tbl.add_column("Chunks", justify="right")
    tbl.add_column("Size KB", justify="right")
    tbl.add_column("Indexed At")
    for d in docs:
        tbl.add_row(
            d.doc_id,
            d.filename,
            d.collection,
            str(d.chunk_count),
            f"{d.size_bytes / 1024:.1f}",
            d.indexed_at,
        )
    _console.print(tbl)


@docs_app.command("search")
def docs_search(
    query: str = typer.Argument(..., help="Search query."),
    limit: int = typer.Option(5, "--limit", "-n", help="Maximum passages to return."),
    collection: str = typer.Option("", "--collection", "-c", help="Optional collection filter."),
) -> None:
    """Run BM25 full-text search with exact file and page/line citations."""
    idx = LocalDocIndex()
    hits = idx.search(query, limit=limit, collection=collection.strip() or None)
    if not hits:
        _console.print(f"No matches for '{query}'.")
        return
    for i, h in enumerate(hits, start=1):
        _console.print(
            f"[bold cyan][{i}] {h.citation}[/bold cyan] (score={h.score:.3f})\n"
            f"  {h.content[:400]}"
        )


@docs_app.command("remove")
def docs_remove(
    doc_id: str = typer.Argument(..., help="Document ID from 'nadia docs list'."),
) -> None:
    """Delete an indexed document and all its FTS5 chunks."""
    if LocalDocIndex().delete_document(doc_id):
        _console.print(f"Removed document [cyan]{doc_id}[/cyan].")
    else:
        _console.print(f"[red]Document not found:[/red] {doc_id}")
        raise typer.Exit(code=1)


@docs_app.command("stats")
def docs_stats() -> None:
    """Display local FTS5 index size and zero-RAM footprint stats."""
    st = LocalDocIndex().stats()
    _console.print(
        f"Documents: [bold]{st['total_docs']}[/bold] | Chunks: [bold]{st['total_chunks']}[/bold] "
        f"| DB size: [bold]{st['db_size_kb']} KB[/bold] | Resident RAM: [green]0.0 MB[/green]\n"
        f"Path: {st['db_path']}"
    )

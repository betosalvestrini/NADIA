"""CLI subcommands for Phase 22 frontier-grade small models & context-drift defense."""

from __future__ import annotations

import json

import typer
from rich.console import Console
from rich.table import Table

from nadia.eval import GOLDEN_V3_CASES, run_golden_v3_offline
from nadia.frontier import cross_check_sources
from nadia.tools.web_search import search_web_live

frontier_app = typer.Typer(
    help="Phase 22: Drift guard, GBNF grammars, citation cross-checker & Golden v3.",
    no_args_is_help=True,
)
console = Console()


@frontier_app.command("status")
def frontier_status() -> None:
    """Show Phase 22 frontier small-model capabilities & Golden v3 count."""
    tbl = Table(title="N.A.D.I.A. Phase 22 Frontier Capabilities")
    tbl.add_column("Capability", style="cyan")
    tbl.add_column("Status")
    tbl.add_row("Hierarchical context guard (KV-safe)", "[green]enabled[/green]")
    tbl.add_row("BM25 & JSON pre-filtering", "[green]enabled[/green]")
    tbl.add_row("GBNF grammars", "[green]tool_call, json, a2ui[/green]")
    tbl.add_row("Opt-in 2-pass reflection loop", "[green]enabled (header/flag)[/green]")
    tbl.add_row("Multi-source citation cross-checker", "[green]COLD tool + API[/green]")
    tbl.add_row("Golden Dataset v3 cases", f"[bold]{len(GOLDEN_V3_CASES)}[/bold]")
    console.print(tbl)


@frontier_app.command("golden-v3")
def frontier_golden_v3(
    json_out: bool = typer.Option(False, "--json", help="Print JSON summary."),
) -> None:
    """Run all 36 deterministic Phase 22 Golden v3 checks offline."""
    rep = run_golden_v3_offline()
    if json_out:
        typer.echo(json.dumps(rep, indent=2))
        if not rep["ok"]:
            raise typer.Exit(code=1)
        return
    color = "green" if rep["ok"] else "red"
    console.print(
        f"[{color}]Golden v3: {rep['passed']}/{rep['total']} passed "
        f"({rep['pass_rate'] * 100:.1f}%)[/{color}]"
    )
    if not rep["ok"]:
        failed = [k for k, v in rep["cases"].items() if not v]
        console.print(f"[red]Failed:[/red] {', '.join(failed)}")
        raise typer.Exit(code=1)


@frontier_app.command("cross-check")
def frontier_cross_check(
    claim: str = typer.Argument(..., help="Claim or headline to cross-check."),
    max_sources: int = typer.Option(5, "--max-sources"),
    json_out: bool = typer.Option(False, "--json", help="Print JSON report."),
) -> None:
    """Cross-check a claim across multiple independent web/cached sources."""
    hits = search_web_live(claim, max_results=max(2, min(8, max_sources)))
    sources = [
        {
            "title": getattr(h, "title", ""),
            "url": getattr(h, "url", ""),
            "snippet": getattr(h, "snippet", ""),
        }
        for h in hits
    ]
    rep = cross_check_sources(claim, sources)
    if json_out:
        typer.echo(json.dumps(rep.model_dump(mode="json"), indent=2))
        return
    console.print(rep.formatted_markdown)

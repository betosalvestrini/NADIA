"""CLI subcommands for Phase 6C (Model Forge)."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from nadia.forge import (
    QUANT_RECIPES,
    build_calibration_corpus,
    build_imatrix_cmd,
    build_quantize_cmd,
    find_forge_binary,
    run_quantize,
    verify_forged_model,
)
from nadia.forge.imatrix import run_imatrix

forge_app = typer.Typer(
    help="Phase 6C (Model Forge): imatrix calibration, mixed-bit quantize & quality gate.",
    no_args_is_help=True,
)
console = Console()


@forge_app.command("recipes")
def forge_recipes() -> None:
    """List validated mixed-bit quantization recipes."""
    table = Table(title="Model Forge Quantization Recipes", border_style="cyan")
    table.add_column("Recipe", style="bold cyan")
    table.add_column("Base Type")
    table.add_column("Description")
    for name, spec in QUANT_RECIPES.items():
        table.add_row(name, str(spec["base_type"]), str(spec["description"]))
    console.print(table)


@forge_app.command("imatrix")
def forge_imatrix(
    model: str = typer.Option(..., "--model", help="Path to base .gguf model."),
    corpus: str = typer.Option(
        ..., "--corpus", help="Directory of opt-in calibration text files."
    ),
    out: str = typer.Option(..., "--out", help="Output imatrix.dat path."),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Build a bounded calibration corpus and run `llama-imatrix`."""
    model_p, corpus_p, out_p = Path(model), Path(corpus), Path(out)
    corpus_file = out_p.with_suffix(".corpus.txt")
    _, count = build_calibration_corpus(corpus_p, corpus_file)
    cmd = build_imatrix_cmd(model_path=model_p, corpus_file=corpus_file, out_path=out_p)
    console.print(f"[cyan]Corpus:[/cyan] {corpus_file} ({count} file(s))")
    console.print(f"[cyan]Command:[/cyan] {' '.join(cmd)}")
    if dry_run:
        return
    if find_forge_binary("llama-imatrix") is None:
        console.print("[red]llama-imatrix binary not found under ~/.nadia/bin or PATH.[/red]")
        raise typer.Exit(code=1)
    res = run_imatrix(cmd)
    if res.returncode != 0:
        console.print(f"[red]llama-imatrix failed:[/red] {res.stderr[:400]}")
        raise typer.Exit(code=1)
    console.print(f"[green]Saved imatrix:[/green] {out_p}")


@forge_app.command("quantize")
def forge_quantize(
    model: str = typer.Option(..., "--model", help="Path to base .gguf model."),
    out: str = typer.Option(..., "--out", help="Output quantized .gguf path."),
    recipe: str = typer.Option("q4_k_m_standard", "--recipe"),
    imatrix: str | None = typer.Option(None, "--imatrix"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Quantize a base GGUF using a validated mixed-bit recipe."""
    model_p, out_p = Path(model), Path(out)
    im_p = Path(imatrix) if imatrix else None
    cmd = build_quantize_cmd(model_path=model_p, out_path=out_p, recipe=recipe, imatrix_path=im_p)
    console.print(f"[cyan]Command:[/cyan] {' '.join(cmd)}")
    if dry_run:
        return
    if find_forge_binary("llama-quantize") is None:
        console.print("[red]llama-quantize binary not found under ~/.nadia/bin or PATH.[/red]")
        raise typer.Exit(code=1)
    res = run_quantize(cmd)
    if res.returncode != 0:
        console.print(f"[red]llama-quantize failed:[/red] {res.stderr[:400]}")
        raise typer.Exit(code=1)
    console.print(f"[green]Saved quantized model:[/green] {out_p}")


@forge_app.command("verify")
def forge_verify(
    model: str,
    pass_rate: float | None = typer.Option(
        None, "--pass-rate", help="Measured quality pass rate (0..1)."
    ),
    url: str | None = typer.Option(
        None,
        "--url",
        help="Live gateway/llama-server URL to run nadia quality automatically.",
    ),
    model_id: str | None = typer.Option(None, "--model-id", help="Optional model ID label."),
    min_quality: float = typer.Option(0.75, "--min-quality"),
    promote: bool = typer.Option(False, "--promote", help="Copy & register in custom_models.yaml."),
) -> None:
    """Evaluate a forged GGUF against the quality floor before optional promotion."""
    sample_outputs: list[str] = []
    resolved_rate = pass_rate
    if url:
        from nadia.bench.quality import run_quality_suite

        report = run_quality_suite(
            base_url=url,
            model_id=model_id or Path(model).stem,
            min_pass_rate=min_quality,
        )
        resolved_rate = report.pass_rate
        sample_outputs = [item.response for item in report.items]
    if resolved_rate is None:
        console.print("[red]Provide either --pass-rate or --url.[/red]")
        raise typer.Exit(code=1)
    result = verify_forged_model(
        Path(model),
        pass_rate=resolved_rate,
        sample_outputs=sample_outputs,
        min_quality=min_quality,
        promote=promote,
        model_id=model_id,
    )
    if not result.passed:
        console.print(f"[red]VERIFY FAILED:[/red] {'; '.join(result.notes)}")
        raise typer.Exit(code=1)
    console.print(f"[green]VERIFY PASSED[/green] (pass_rate={result.pass_rate})")
    if result.promoted_path:
        console.print(f"[green]Promoted:[/green] {result.promoted_path}")

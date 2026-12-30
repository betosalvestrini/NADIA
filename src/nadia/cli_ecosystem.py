"""CLI commands for Phase 15 Ecosystem (`pack`, `eval`, `ide-config`)."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console

from nadia.bench.eval_lab import format_ab_markdown, run_ab_eval
from nadia.packs import NadiaPack, export_pack, install_pack, validate_pack

pack_app = typer.Typer(
    help="Validate, export, and install declarative zero-code-exec .nadia-pack bundles.",
    no_args_is_help=True,
)
_console = Console()


@pack_app.command("validate")
def pack_validate(path: Path = typer.Argument(...)) -> None:  # noqa: B008
    raw = json.loads(path.read_text(encoding="utf-8"))
    pack = validate_pack(raw)
    _console.print(f"[green]Valid pack:[/green] {pack.name} (`{pack.id}` v{pack.version})")


@pack_app.command("install")
def pack_install(path: Path = typer.Argument(...)) -> None:  # noqa: B008
    res = install_pack(path)
    _console.print(f"Installed [cyan]{res['pack_id']}[/cyan]: {', '.join(res['installed'])}")


@pack_app.command("init")
def pack_init(
    pack_id: str = typer.Argument(...),
    out: Path = typer.Option(Path("bundle.nadia-pack.json"), "--out"),  # noqa: B008
) -> None:
    pack = NadiaPack(id=pack_id, name=pack_id.replace("-", " ").title())
    p = export_pack(pack, out)
    _console.print(f"Created sample pack at [cyan]{p}[/cyan].")


def register_ecosystem_commands(app: typer.Typer) -> None:
    @app.command("ide-config")
    def ide_config(url: str = typer.Option("http://127.0.0.1:8080", "--url")) -> None:
        """Print ready-to-paste Continue.dev / IDE FIM autocomplete config."""
        cfg = {
            "tabAutocompleteModel": {
                "title": "N.A.D.I.A. Local FIM",
                "provider": "openai",
                "model": "auto",
                "apiBase": f"{url.rstrip('/')}/v1",
                "apiKey": "nadia-local",
            }
        }
        _console.print_json(json.dumps(cfg, indent=2))

    @app.command("eval")
    def eval_cmd(
        url_a: str = typer.Option(..., "--url-a"),
        url_b: str = typer.Option(..., "--url-b"),
        model_a: str = typer.Option("model-a", "--model-a"),
        model_b: str = typer.Option("model-b", "--model-b"),
        prompt: list[str] = typer.Option(  # noqa: B008
            ["Explain RAM bandwidth in 2 short sentences."], "--prompt", "-p"
        ),
    ) -> None:
        """Run a side-by-side local A/B model or prompt benchmark."""
        rep = run_ab_eval(
            url_a=url_a, url_b=url_b, prompts=prompt, model_a=model_a, model_b=model_b
        )
        _console.print(format_ab_markdown(rep))

"""CLI commands for Phase 14 Edge Appliance Mode (`doctor`, `service`)."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from nadia.ops import export_service_template, generate_service_template, run_doctor

service_app = typer.Typer(
    help="Generate auto-start OS service units & slim Docker Compose templates.",
    no_args_is_help=True,
)
_console = Console()


def register_appliance_commands(app: typer.Typer) -> None:
    @app.command("doctor")
    def doctor_cmd() -> None:
        """Run self-diagnostics across Python, RAM, backends, ports, FTS5 DB & Docker."""
        rep = run_doctor()
        tbl = Table(title=f"N.A.D.I.A. Doctor (overall={rep['status'].upper()})")
        tbl.add_column("Check", style="cyan")
        tbl.add_column("Status")
        tbl.add_column("Detail")
        tbl.add_column("Remediation")
        for c in rep["checks"]:
            color = {"ok": "green", "warn": "yellow", "info": "dim"}.get(c["status"], "white")
            tbl.add_row(
                c["name"], f"[{color}]{c['status'].upper()}[/{color}]", c["detail"], c["fix"]
            )
        _console.print(tbl)


@service_app.command("generate")
def service_generate(
    kind: str = typer.Argument(..., help="systemd|windows|launchd|docker"),
    model_id: str = typer.Option("gemma-4-e2b", "--model"),
    port: int = typer.Option(8080, "--port"),
    out: Path | None = typer.Option(None, "--out"),  # noqa: B008
) -> None:
    """Print or export an OS service / slim Docker Compose template."""
    if out is not None:
        p = export_service_template(kind, out, model_id=model_id, port=port)
        _console.print(f"Wrote {kind} template to [cyan]{p}[/cyan].")
    else:
        _console.print(generate_service_template(kind, model_id=model_id, port=port))

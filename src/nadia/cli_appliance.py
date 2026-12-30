"""CLI commands for Phase 14 Appliance Mode & Phase 20 Installers."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from nadia_profiler import probe_hardware
from rich.console import Console
from rich.table import Table

from nadia.ops import (
    build_rescue_plan,
    detect_installer_tools,
    export_service_template,
    generate_service_template,
    run_doctor,
    validate_installer_kit,
)

service_app = typer.Typer(
    help="Generate auto-start OS service units & slim Docker Compose templates.",
    no_args_is_help=True,
)
installer_app = typer.Typer(
    help="Phase 20: One-click installer status, validation & old-hardware rescue planner.",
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


@installer_app.command("status")
def installer_status() -> None:
    """Show installer kit validation status and available packaging tools."""
    report = validate_installer_kit()
    tools = detect_installer_tools()
    tbl = Table(title="N.A.D.I.A. Installer Kit Status")
    tbl.add_column("Check / Tool", style="cyan")
    tbl.add_column("Status")
    tbl.add_row(
        "Installer kit",
        "[green]PASS[/green]" if report["ok"] else f"[red]FAIL ({len(report['errors'])})[/red]",
    )
    for k, ok in tools.items():
        tbl.add_row(
            f"tool:{k}",
            "[green]available[/green]" if ok else "[yellow]not installed[/yellow]",
        )
    _console.print(tbl)


@installer_app.command("validate")
def installer_validate(
    json_out: bool = typer.Option(False, "--json", help="Print JSON summary."),
) -> None:
    """Validate Windows & Linux installer scripts, Inno Setup spec & safety guards."""
    report = validate_installer_kit()
    if json_out:
        typer.echo(json.dumps(report, indent=2))
        if not report["ok"]:
            raise typer.Exit(code=1)
        return
    if report["ok"]:
        _console.print(f"[green]PASS[/green] — {len(report['checks'])} installer checks verified.")
        return
    for err in report["errors"]:
        _console.print(f"[red]FAIL:[/red] {err}")
    raise typer.Exit(code=1)


@installer_app.command("rescue-plan")
def installer_rescue_plan(
    json_out: bool = typer.Option(False, "--json", help="Print JSON summary."),
) -> None:
    """Print the safest model, installer script, and --serve-only command for this PC."""
    plan = build_rescue_plan(probe_hardware())
    if json_out:
        typer.echo(json.dumps(plan, indent=2))
        return
    _console.print(f"[bold]Host:[/bold] {plan['total_ram_gb']} GB RAM ({plan['ram_tier']})")
    _console.print(f"[bold]Recommended model:[/bold] {plan['recommended_model']}")
    _console.print(f"[bold]UI tier:[/bold] {plan['recommended_ui_tier']}")
    _console.print(f"[bold]Installer:[/bold] {plan['installer_script']}")
    _console.print(f"[bold]Serve-Only cmd:[/bold] {plan['serve_only_cmd']}")
    _console.print(f"[bold]Rationale:[/bold] {plan['rationale']}")

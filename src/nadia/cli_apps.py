"""CLI subcommands for Phase 19 Desktop (Tauri v2) & Mobile (Capacitor) thin clients."""

from __future__ import annotations

import json

import typer
from rich.console import Console
from rich.table import Table

from nadia.apps.sync import (
    detect_native_toolchains,
    sync_app_web_assets,
    validate_app_workspaces,
)

apps_app = typer.Typer(
    help="Phase 19: Sync and validate Tauri v2 desktop & Capacitor mobile thin clients.",
    no_args_is_help=True,
)
console = Console()


@apps_app.command("status")
def apps_status() -> None:
    """Show thin-client workspace status and local native build toolchain availability."""
    tools = detect_native_toolchains()
    report = validate_app_workspaces()
    table = Table(title="N.A.D.I.A. Thin-Client Status")
    table.add_column("Check / Toolchain", style="cyan")
    table.add_column("Status")
    table.add_row(
        "Workspace validation",
        "[green]PASS[/green]" if report["ok"] else f"[red]FAIL ({len(report['errors'])})[/red]",
    )
    for name, present in tools.items():
        table.add_row(
            f"toolchain:{name}",
            "[green]available[/green]" if present else "[yellow]not installed[/yellow]",
        )
    console.print(table)


@apps_app.command("sync")
def apps_sync(
    json_out: bool = typer.Option(False, "--json", help="Print JSON summary."),
) -> None:
    """Sync `src/nadia/ui/static/*` into `apps/desktop/dist/` and `apps/mobile/www/`."""
    res = sync_app_web_assets()
    if json_out:
        typer.echo(json.dumps(res, indent=2))
        return
    console.print(
        f"[green]Synced {res['copied_files']} static asset copies[/green] "
        f"(v{res['version']}) to desktop & mobile workspaces."
    )


@apps_app.command("validate")
def apps_validate(
    json_out: bool = typer.Option(False, "--json", help="Print JSON summary."),
) -> None:
    """Validate Desktop & Mobile workspace manifests, synced bundles, and XSS invariants."""
    report = validate_app_workspaces()
    if json_out:
        typer.echo(json.dumps(report, indent=2))
        if not report["ok"]:
            raise typer.Exit(code=1)
        return
    if report["ok"]:
        console.print(f"[green]PASS[/green] — {len(report['checks'])} checks verified.")
        return
    for err in report["errors"]:
        console.print(f"[red]FAIL:[/red] {err}")
    raise typer.Exit(code=1)

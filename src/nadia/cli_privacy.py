"""CLI commands for Phase 13 Household Profiles & Encrypted Backup/Restore."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from nadia.privacy import (
    HouseholdProfile,
    export_encrypted_backup,
    load_profiles,
    restore_encrypted_backup,
    save_profile,
    set_active_profile,
)

profiles_app = typer.Typer(
    help="Household member profiles & role boundaries.", no_args_is_help=True
)
backup_app = typer.Typer(
    help="Encrypted backup & restore of local N.A.D.I.A. data.", no_args_is_help=True
)
_console = Console()


@profiles_app.command("list")
def profiles_list() -> None:
    tbl = Table(title="Household Profiles")
    tbl.add_column("ID", style="cyan")
    tbl.add_column("Name")
    tbl.add_column("Role")
    tbl.add_column("Writes")
    tbl.add_column("Active")
    for p in load_profiles():
        tbl.add_row(
            p.id, p.name, p.role, "yes" if p.allow_writes else "no", "✓" if p.active else ""
        )
    _console.print(tbl)


@profiles_app.command("add")
def profiles_add(
    profile_id: str = typer.Argument(...),
    name: str = typer.Option(..., "--name"),
    role: str = typer.Option("member", "--role", help="admin|member|kid"),
) -> None:
    prof = HouseholdProfile(
        id=profile_id.strip().lower(), name=name.strip(), role=role.strip().lower()
    )  # type: ignore[arg-type]
    save_profile(prof)
    _console.print(f"Saved profile [cyan]{prof.id}[/cyan] ({prof.role}).")


@profiles_app.command("use")
def profiles_use(profile_id: str = typer.Argument(...)) -> None:
    hit = set_active_profile(profile_id.strip().lower())
    if hit is None:
        _console.print(f"[red]Profile not found:[/red] {profile_id}")
        raise typer.Exit(code=1)
    _console.print(f"Active profile set to [cyan]{hit.id}[/cyan].")


@backup_app.command("export")
def backup_export(
    out: Path = typer.Argument(..., help="Destination encrypted backup file path."),  # noqa: B008
    password: str = typer.Option(..., "--password", prompt=True, hide_input=True),
) -> None:
    res = export_encrypted_backup(out, password)
    _console.print(
        f"Exported encrypted backup to [cyan]{res['path']}[/cyan] ({len(res['files'])} files)."
    )  # type: ignore[arg-type]


@backup_app.command("restore")
def backup_restore(
    src: Path = typer.Argument(..., help="Encrypted backup file to restore."),  # noqa: B008
    password: str = typer.Option(..., "--password", prompt=True, hide_input=True),
) -> None:
    res = restore_encrypted_backup(src, password)
    _console.print(f"Restored [bold]{res['count']}[/bold] file(s) into {res['target']}.")

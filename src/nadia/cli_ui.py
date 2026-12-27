"""CLI subcommands for Phase 4.5 Interactive Companion UI & custom mascot packs."""

from __future__ import annotations

import shutil
import subprocess
import webbrowser
from pathlib import Path

import httpx
import typer
from rich.console import Console
from rich.table import Table

from nadia.ui.mascots import (
    discover_mascot_packs,
    scaffold_custom_mascot_pack,
    validate_mascot_pack_file,
)

ui_app = typer.Typer(
    help="Phase 4.5: Interactive Companion UI and customizable mascot packs.",
    no_args_is_help=True,
)
mascot_app = typer.Typer(
    help="List, scaffold, and validate mascot packs.",
    no_args_is_help=True,
)
ui_app.add_typer(mascot_app, name="mascot")

console = Console()


def _find_chromium_app_browser() -> str | None:
    for name in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    for win_path in (
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    ):
        if win_path.is_file():
            return str(win_path)
    return None


@ui_app.command("open")
def ui_open(
    url: str = typer.Option("http://127.0.0.1:8080", "--url", help="Running N.A.D.I.A. gateway."),
    app_mode: bool = typer.Option(
        True,
        "--app/--browser",
        help="Launch in slim frameless Edge/Chrome --app window when available.",
    ),
) -> None:
    """Open the animated Shiba Inu Companion UI in an app window or browser."""
    base = url.rstrip("/")
    target = f"{base}/ui"
    try:
        r = httpx.get(f"{base}/health", timeout=2.5)
        if r.status_code != 200:
            console.print(f"[yellow]Warning: {base}/health returned {r.status_code}.[/yellow]")
    except httpx.HTTPError:
        console.print(
            f"[yellow]Gateway not reachable at {base}. Start one first with "
            "'nadia serve <model-id>'.[/yellow]"
        )

    if app_mode:
        browser = _find_chromium_app_browser()
        if browser:
            subprocess.Popen(
                [browser, f"--app={target}", "--window-size=980,720"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            console.print(f"[green]Opened Companion UI app window:[/green] {target}")
            return

    webbrowser.open(target)
    console.print(f"[green]Opened Companion UI:[/green] {target}")


@mascot_app.command("list")
def mascot_list() -> None:
    """List built-in and custom mascot packs discovered in ~/.nadia/mascots/."""
    packs = discover_mascot_packs()
    table = Table(title="N.A.D.I.A. Mascot Packs")
    table.add_column("ID", style="bold cyan", no_wrap=True)
    table.add_column("Name")
    table.add_column("Source", no_wrap=True)
    table.add_column("Mode", no_wrap=True)
    table.add_column("Default Theme")
    table.add_column("Persona")
    for p in packs:
        table.add_row(
            p.id,
            p.name,
            "built-in" if p.builtin else "custom",
            p.sprite_mode,
            p.default_theme,
            p.persona_name,
        )
    console.print(table)


@mascot_app.command("init")
def mascot_init(
    pack_id: str,
    name: str = typer.Option("", "--name", help="Display name for the custom mascot."),
    mode: str = typer.Option(
        "pixel_grid", "--mode", help="Pack format: pixel_grid or sprite_sheet."
    ),
) -> None:
    """Scaffold a customizable mascot pack under ~/.nadia/mascots/<pack-id>/."""
    try:
        manifest = scaffold_custom_mascot_pack(
            pack_id=pack_id, name=name or pack_id, mode=mode
        )
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]Created custom mascot pack:[/green] {manifest}")
    console.print(
        "[dim]Edit mascot.json (and sprites.png for sprite_sheet mode), then select it "
        "in the Companion UI Customize drawer.[/dim]"
    )


@mascot_app.command("validate")
def mascot_validate(manifest_path: Path) -> None:
    """Validate a mascot.json or mascot.yaml pack manifest file."""
    try:
        pack = validate_mascot_pack_file(manifest_path)
    except Exception as exc:
        console.print(f"[red]Invalid mascot pack:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    if pack.sprite_mode == "pixel_grid" and pack.pixel_grid is not None:
        states = len(pack.pixel_grid.frames)
        detail = f"{pack.pixel_grid.width}x{pack.pixel_grid.height} pixel_grid ({states} states)"
    else:
        assert pack.sprite_sheet is not None
        states = len(pack.sprite_sheet.states)
        detail = (
            f"{pack.sprite_sheet.frame_width}x{pack.sprite_sheet.frame_height} "
            f"sprite_sheet '{pack.sprite_sheet.image}' ({states} states)"
        )
    console.print(f"[green]VALID:[/green] {pack.id} ({pack.name}) — {detail}")

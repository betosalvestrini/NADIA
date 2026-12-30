"""CLI subcommands for Phase 6A multi-model pool management."""

from __future__ import annotations

import httpx
import typer
from rich.console import Console
from rich.table import Table

pool_app = typer.Typer(
    help="Phase 6A: Manage concurrent local model slots on >= 24-32 GB / high-VRAM hosts.",
    no_args_is_help=True,
)
console = Console()


@pool_app.command("status")
def pool_status(
    url: str = typer.Option("http://127.0.0.1:8080", "--url"),
) -> None:
    """Display active model slots and remaining RAM/VRAM budget."""
    r = httpx.get(f"{url.rstrip('/')}/nadia/models/pool", timeout=5.0)
    r.raise_for_status()
    data = r.json()
    table = Table(title="Active Model Pool", border_style="cyan")
    table.add_column("Slot ID", style="bold cyan")
    table.add_column("Model")
    table.add_column("Role")
    table.add_column("Port")
    table.add_column("RAM (GB)")
    table.add_column("Pinned")
    table.add_column("Status")
    for s in data.get("slots") or []:
        table.add_row(
            str(s.get("slot_id")),
            str(s.get("model_id")),
            str(s.get("role")),
            str(s.get("port", "-")),
            str(s.get("reserved_ram_gb", "-")),
            "yes" if s.get("pinned") else "no",
            str(s.get("status", "ready")),
        )
    console.print(table)
    console.print(
        f"[dim]Budget: {data.get('ram_used_gb', 0)}/{data.get('ram_budget_gb', 0)} GB RAM | "
        f"multi_model_capable={data.get('multi_model_capable')}[/dim]"
    )


@pool_app.command("load")
def pool_load(
    model_id: str,
    role: str = typer.Option("general", "--role", help="general|coding|reasoning|vision|custom"),
    pin: bool = typer.Option(False, "--pin", help="Prevent LRU eviction of this slot."),
    url: str = typer.Option("http://127.0.0.1:8080", "--url"),
) -> None:
    """Load a model into a pool slot on a running gateway."""
    r = httpx.post(
        f"{url.rstrip('/')}/nadia/models/pool/load",
        json={"model_id": model_id, "role": role, "pinned": pin},
        timeout=120.0,
    )
    if r.status_code >= 400:
        console.print(f"[red]Failed ({r.status_code}):[/red] {r.text}")
        raise typer.Exit(code=1)
    slot = r.json()["slot"]
    console.print(
        f"[green]Loaded[/green] {slot['model_id']} as [cyan]{slot['slot_id']}[/cyan] "
        f"(role={slot['role']}, port={slot['port']}, pinned={slot['pinned']})"
    )


@pool_app.command("pin")
def pool_pin(
    slot_id: str,
    pinned: bool = typer.Option(True, "--pin/--unpin"),
    url: str = typer.Option("http://127.0.0.1:8080", "--url"),
) -> None:
    """Pin or unpin an active model slot."""
    r = httpx.post(
        f"{url.rstrip('/')}/nadia/models/pool/pin",
        json={"slot_id": slot_id, "pinned": pinned},
        timeout=10.0,
    )
    r.raise_for_status()
    console.print(f"[green]Updated[/green] {slot_id}: pinned={pinned}")


@pool_app.command("unload")
def pool_unload(
    slot_id: str,
    url: str = typer.Option("http://127.0.0.1:8080", "--url"),
) -> None:
    """Unload a model slot and reclaim RAM/VRAM."""
    r = httpx.delete(f"{url.rstrip('/')}/nadia/models/pool/{slot_id}", timeout=15.0)
    if r.status_code >= 400:
        console.print(f"[red]Failed ({r.status_code}):[/red] {r.text}")
        raise typer.Exit(code=1)
    console.print(f"[green]Unloaded[/green] {slot_id}")

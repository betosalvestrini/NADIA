"""CLI subcommands for built-in everyday assistant tools (weather, notes, reminders, timers)."""

from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table

from nadia.tools.assistant_tools import (
    get_device_status,
    get_weather,
    list_available_tools,
    list_notes,
    list_reminders,
    list_timers,
    route_assistant_tool,
)

tools_app = typer.Typer(
    help="Everyday assistant tools: weather, time, calc, notes, reminders, timers, status.",
    no_args_is_help=True,
)
console = Console()


@tools_app.command("list")
def tools_list() -> None:
    """List all built-in everyday assistant tools."""
    table = Table(title="N.A.D.I.A. Built-in Assistant Tools")
    table.add_column("Tool", style="bold cyan", no_wrap=True)
    table.add_column("Description")
    for item in list_available_tools():
        table.add_row(item["name"], item["description"])
    console.print(table)


@tools_app.command("run")
def tools_run(query: str) -> None:
    """Run the deterministic intent router on a natural-language request."""
    res = route_assistant_tool(query)
    if res is None:
        console.print("[yellow]No built-in tool matched that query.[/yellow]")
        raise typer.Exit(code=1)
    console.print(f"[bold green]{res.tool}:[/bold green] {res.summary}")


@tools_app.command("weather")
def tools_weather(location: str) -> None:
    """Fetch live weather for any city via Open-Meteo (no API key)."""
    res = get_weather(location)
    console.print(res.summary if res.ok else f"[red]{res.summary}[/red]")


@tools_app.command("notes")
def tools_notes() -> None:
    """Show saved local notes."""
    console.print(list_notes().summary)


@tools_app.command("reminders")
def tools_reminders() -> None:
    """Show active local reminders."""
    console.print(list_reminders().summary)


@tools_app.command("timers")
def tools_timers() -> None:
    """Show active countdown timers."""
    console.print(list_timers().summary)


@tools_app.command("status")
def tools_status() -> None:
    """Show device battery, free RAM, and free disk space."""
    console.print(get_device_status().summary)

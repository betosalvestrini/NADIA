"""CLI subcommands for multi-provider Calendar connectors (local, ICS, Google, CalDAV)."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from nadia.tools.calendar_tools import (
    CalendarSource,
    build_google_oauth_url,
    create_calendar_event,
    exchange_google_oauth_code,
    export_ics_file,
    find_free_slots,
    import_ics_file,
    list_calendar_events,
    load_calendar_sources,
    remove_calendar_source,
    save_calendar_source,
)
from nadia.tools.guardrails import ToolPolicy

calendar_app = typer.Typer(
    help="Multi-provider calendar connector: local, ICS feeds, Google Calendar, and CalDAV.",
    no_args_is_help=True,
)
console = Console()


@calendar_app.command("sources")
def cal_sources() -> None:
    """List connected calendar sources."""
    sources = load_calendar_sources()
    table = Table(title="Connected Calendar Sources")
    table.add_column("Name", style="bold cyan")
    table.add_column("Provider")
    table.add_column("Target / URL")
    table.add_column("Enabled")
    for s in sources:
        target = s.url or s.calendar_id
        table.add_row(s.name, s.provider, target, "yes" if s.enabled else "no")
    console.print(table)


@calendar_app.command("connect")
def cal_connect(
    name: str = typer.Option(..., "--name", help="Short alias (e.g., work, family, google)."),
    provider: str = typer.Option(..., "--provider", help="ics | google | caldav"),
    url: str = typer.Option("", "--url", help="ICS feed URL/path or CalDAV calendar URL."),
    calendar_id: str = typer.Option("primary", "--calendar-id", help="Google calendar ID."),
    username: str = typer.Option("", "--username", help="CalDAV username."),
    password_env: str = typer.Option("", "--password-env", help="Env var holding CalDAV password."),
) -> None:
    """Register an ICS, Google Calendar, or CalDAV calendar source."""
    prov = provider.strip().lower()
    if prov not in {"ics", "google", "caldav"}:
        console.print("[red]Provider must be 'ics', 'google', or 'caldav'.[/red]")
        raise typer.Exit(code=1)
    src = CalendarSource(
        name=name.strip(),
        provider=prov,  # type: ignore[arg-type]
        url=url.strip(),
        calendar_id=calendar_id.strip() or "primary",
        username=username.strip(),
        password_env=password_env.strip(),
    )
    path = save_calendar_source(src)
    console.print(f"[green]Connected[/green] '{src.name}' ({src.provider}) in {path}")


@calendar_app.command("remove")
def cal_remove(name: str) -> None:
    """Disconnect a calendar source (cannot remove built-in 'local')."""
    if not remove_calendar_source(name):
        console.print(f"[yellow]Could not remove '{name}'.[/yellow]")
        raise typer.Exit(code=1)
    console.print(f"[green]Removed[/green] calendar source '{name}'.")


@calendar_app.command("auth-google")
def cal_auth_google(
    client_id: str = typer.Option(..., "--client-id"),
    client_secret: str = typer.Option("", "--client-secret"),
    code: str = typer.Option("", "--code", help="OAuth authorization code from Google."),
    redirect_uri: str = typer.Option("http://127.0.0.1:8085/callback", "--redirect-uri"),
) -> None:
    """Print Google Calendar OAuth URL or exchange an authorization code for tokens."""
    if not code:
        url = build_google_oauth_url(client_id, redirect_uri=redirect_uri)
        console.print("Open this URL in your browser, authorize, then re-run with --code:")
        console.print(url)
        return
    if not client_secret:
        console.print("[red]--client-secret is required when exchanging --code.[/red]")
        raise typer.Exit(code=1)
    exchange_google_oauth_code(
        code=code, client_id=client_id, client_secret=client_secret, redirect_uri=redirect_uri
    )
    console.print("[green]Google Calendar OAuth token saved locally.[/green]")


@calendar_app.command("events")
def cal_events(
    range_desc: str = typer.Argument(
        "today", help="today | tomorrow | week | upcoming | YYYY-MM-DD"
    ),
    calendar: str = typer.Option("all", "--calendar"),
) -> None:
    """List events from local and connected calendars."""
    console.print(list_calendar_events(range_desc=range_desc, calendar=calendar).summary)


@calendar_app.command("add")
def cal_add(
    title: str,
    start: str = typer.Option(..., "--start", help="e.g. 'tomorrow 10:00' or '2026-12-28 14:30'"),
    duration: int = typer.Option(60, "--duration", help="Duration in minutes."),
    location: str = typer.Option("", "--location"),
    calendar: str = typer.Option("local", "--calendar"),
    allow_side_effects: bool = typer.Option(False, "--allow-side-effects"),
) -> None:
    """Schedule a new calendar event (remote writes require --allow-side-effects)."""
    pol = ToolPolicy(allow_side_effects=allow_side_effects)
    try:
        res = create_calendar_event(
            title=title,
            start=start,
            duration_minutes=duration,
            location=location,
            calendar=calendar,
            policy=pol,
        )
    except PermissionError as exc:
        console.print(f"[red][BLOCKED][/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(res.summary if res.ok else f"[red]{res.summary}[/red]")


@calendar_app.command("free")
def cal_free(
    date_desc: str = typer.Argument("today"),
    duration: int = typer.Option(30, "--duration", help="Minimum free slot in minutes."),
) -> None:
    """Find open working-hours slots across connected calendars."""
    console.print(find_free_slots(date_desc=date_desc, duration_minutes=duration).summary)


@calendar_app.command("import-ics")
def cal_import_ics(path: Path) -> None:
    """Import events from an RFC 5545 .ics file into the local calendar."""
    count = import_ics_file(path)
    console.print(f"[green]Imported {count} event(s)[/green] from {path}")


@calendar_app.command("export-ics")
def cal_export_ics(path: Path) -> None:
    """Export all local calendar events to an RFC 5545 .ics file."""
    out = export_ics_file(path)
    console.print(f"[green]Exported local calendar[/green] to {out}")

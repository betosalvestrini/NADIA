"""`nadia connectors` CLI: discover, import, test and manage self-hosted service connectors."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from nadia.connectors.discovery import discover_service_endpoints, import_openapi_spec
from nadia.connectors.runtime import test_connector
from nadia.connectors.schema import ServiceConnectorManifest
from nadia.connectors.store import (
    BUILTIN_BLUEPRINTS,
    delete_connector,
    get_blueprint,
    get_connector,
    has_connector_secret,
    load_connectors,
    save_connector,
    set_connector_secret,
)

connectors_app = typer.Typer(
    help="Integrate your self-hosted services (Phase 7).",
    no_args_is_help=True,
)
console = Console()


def _need(connector_id: str) -> ServiceConnectorManifest:
    m = get_connector(connector_id)
    if m is None:
        console.print(f"[red]Connector '{connector_id}' not found.[/red]")
        raise typer.Exit(code=1)
    return m


@connectors_app.command("list")
def list_cmd() -> None:
    """List configured connectors."""
    table = Table(title="Connected Services")
    for col in ("ID", "Name", "Base URL", "State", "Writes", "Actions", "Key"):
        table.add_column(col)
    for m in load_connectors():
        table.add_row(
            m.id,
            m.name,
            m.base_url,
            "active" if m.enabled else "draft",
            "read+write" if m.allow_writes else "read-only",
            str(len(m.actions)),
            "yes" if has_connector_secret(m.auth, connector_id=m.id) else "missing",
        )
    console.print(table)


@connectors_app.command()
def templates() -> None:
    """List built-in blueprints."""
    for key, bp in BUILTIN_BLUEPRINTS.items():
        console.print(f"[bold]{key}[/bold] - {bp['name']}: {bp['description']}")


@connectors_app.command()
def discover(
    service: str = typer.Argument(..., help="Service name, e.g. sure"),
    base_url: str = typer.Option("", "--base-url", help="e.g. http://192.168.1.48:3002"),
    allow_lan: bool = typer.Option(False, "--allow-lan", help="Trust this private LAN origin."),
    save_draft: bool = typer.Option(False, "--save-draft", help="Save disabled read-only draft."),
    no_probe: bool = typer.Option(False, "--no-probe", help="Skip live route verification."),
) -> None:
    """Search ALL endpoints of a service (live spec, upstream spec, web) and verify live routes."""
    res = discover_service_endpoints(
        service,
        base_url=base_url,
        allow_lan=True if allow_lan else None,
        probe_live=not no_probe,
        save_draft=save_draft,
    )
    console.print(
        f"[bold]{res['service_id']}[/bold] via {res['spec_source']} | "
        f"{res['total_endpoints']} endpoints | auth={res['auth_detected'].get('kind')} "
        f"({res['auth_detected'].get('header_name', '')}) | health={res['health'] or 'n/a'}"
    )
    for p in res["live_probes"]:
        console.print(f"  live {p.get('status_code', p.get('error'))}  {p['path']}")
    if res["saved_draft_path"]:
        console.print(f"[green]Saved draft:[/green] {res['saved_draft_path']}")


@connectors_app.command()
def init(
    connector_id: str = typer.Argument(...),
    base_url: str = typer.Option(..., "--base-url"),
    template: str = typer.Option("", "--template"),
    allow_lan: bool = typer.Option(False, "--allow-lan"),
) -> None:
    """Create a disabled read-only draft from a blueprint."""
    bp = get_blueprint(template or connector_id, base_url=base_url, allow_lan=allow_lan)
    if bp is None:
        console.print("[red]Unknown template. Run 'nadia connectors templates'.[/red]")
        raise typer.Exit(code=1)
    path = save_connector(bp.model_copy(update={"id": connector_id}))
    console.print(f"[green]Draft saved:[/green] {path}")


@connectors_app.command("import-openapi")
def import_openapi(
    source: str = typer.Argument(..., help="Local file path or https URL"),
    connector_id: str = typer.Option(..., "--id"),
    base_url: str = typer.Option(..., "--base-url"),
    allow_lan: bool = typer.Option(False, "--allow-lan"),
) -> None:
    """Import an OpenAPI 3.x / Swagger 2.0 file into a disabled draft."""
    p = Path(source)
    if p.is_file():
        text = p.read_text(encoding="utf-8")
    else:
        from nadia.connectors.discovery import _fetch_text_safe

        text = _fetch_text_safe(source)
    m, eps = import_openapi_spec(
        text, service_id=connector_id, base_url=base_url, allow_lan=allow_lan, openapi_url=source
    )
    save_connector(m)
    console.print(
        f"[green]Imported {len(eps)} endpoints ({len(m.actions)} actions) as draft.[/green]"
    )


@connectors_app.command()
def validate(path: str = typer.Argument(...)) -> None:
    """Validate a manifest file."""
    target = Path(path)
    ServiceConnectorManifest.model_validate(json.loads(target.read_text(encoding="utf-8")))
    console.print("[green]Valid manifest.[/green]")


@connectors_app.command("test")
def test_cmd(connector_id: str = typer.Argument(...)) -> None:
    """Safe read-only connectivity probe."""
    console.print_json(json.dumps(test_connector(_need(connector_id))))


@connectors_app.command("discover-lan")
def discover_lan_cmd(
    host: str = typer.Option("", "--host", help="Optional single host IP to probe."),
    timeout_s: float = typer.Option(0.25, "--timeout", help="TCP connect timeout (s)."),
) -> None:
    """Scan bounded LAN addresses for common self-hosted services."""
    from nadia.tools.lan_discovery import discover_lan_services

    hosts = [host.strip()] if host.strip() else None
    found = discover_lan_services(hosts=hosts, timeout_s=timeout_s)
    console.print_json(json.dumps({"count": len(found), "services": found}, indent=2))


def _toggle(connector_id: str, **changes: bool) -> None:
    m = _need(connector_id)
    save_connector(m.model_copy(update=changes))
    console.print(f"[green]{connector_id}[/green] -> {changes}")


@connectors_app.command()
def enable(connector_id: str = typer.Argument(...)) -> None:
    """Enable (approve) a connector."""
    _toggle(connector_id, enabled=True)


@connectors_app.command()
def disable(connector_id: str = typer.Argument(...)) -> None:
    """Disable a connector."""
    _toggle(connector_id, enabled=False)


@connectors_app.command("allow-writes")
def allow_writes(
    connector_id: str = typer.Argument(...),
    on: bool = typer.Option(True, "--on/--off"),
) -> None:
    """Allow or block write actions."""
    _toggle(connector_id, allow_writes=on)


@connectors_app.command("set-secret")
def set_secret(connector_id: str = typer.Argument(...), token: str = typer.Argument(...)) -> None:
    """Store an API key in the local vault (prefer the env var)."""
    _need(connector_id)
    set_connector_secret(connector_id, token)
    console.print("[green]Secret stored (masked).[/green]")


@connectors_app.command()
def remove(connector_id: str = typer.Argument(...)) -> None:
    """Delete a connector and its stored secret."""
    console.print("removed" if delete_connector(connector_id) else "not found")

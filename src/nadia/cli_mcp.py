"""CLI commands for Phase 9 MCP client & server (`nadia mcp`)."""

from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table

from nadia.mcp.client import list_mcp_tools
from nadia.mcp.schema import (
    McpServerConfig,
    load_mcp_servers,
    remove_mcp_server,
    save_mcp_server,
)
from nadia.mcp.server import serve_mcp_stdio

mcp_app = typer.Typer(
    help="Model Context Protocol (MCP) client and stdio server.", no_args_is_help=True
)
_console = Console()


@mcp_app.command("list")
def mcp_list() -> None:
    """List configured external MCP servers."""
    items = load_mcp_servers()
    if not items:
        _console.print("No MCP servers configured. Use: nadia mcp add <id> ...")
        return
    tbl = Table(title="Configured MCP Servers")
    tbl.add_column("ID", style="cyan")
    tbl.add_column("Name")
    tbl.add_column("Transport")
    tbl.add_column("Target")
    tbl.add_column("Writes")
    for s in items:
        target = s.command if s.transport == "stdio" else s.url
        tbl.add_row(s.id, s.name, s.transport, target, "yes" if s.allow_writes else "read-only")
    _console.print(tbl)


@mcp_app.command("add")
def mcp_add(
    server_id: str = typer.Argument(...),
    name: str = typer.Option("", "--name"),
    transport: str = typer.Option("stdio", "--transport", help="stdio|http"),
    command: str = typer.Option("", "--command"),
    args: str = typer.Option("", "--args", help="Space-separated stdio args."),
    url: str = typer.Option("", "--url"),
    allow_writes: bool = typer.Option(False, "--allow-writes/--read-only"),
) -> None:
    """Register an external MCP server (mounted as COLD lazy-loaded tools)."""
    cfg = McpServerConfig(
        id=server_id.strip().lower(),
        name=name.strip() or server_id,
        transport=transport.strip().lower(),  # type: ignore[arg-type]
        command=command.strip(),
        args=[a for a in args.split() if a],
        url=url.strip(),
        allow_writes=allow_writes,
    )
    save_mcp_server(cfg)
    _console.print(f"Saved MCP server [cyan]{cfg.id}[/cyan] ({cfg.transport}).")


@mcp_app.command("remove")
def mcp_remove(server_id: str = typer.Argument(...)) -> None:
    """Remove a configured MCP server."""
    if remove_mcp_server(server_id):
        _console.print(f"Removed MCP server [cyan]{server_id}[/cyan].")
    else:
        _console.print(f"[red]MCP server not found:[/red] {server_id}")
        raise typer.Exit(code=1)


@mcp_app.command("test")
def mcp_test(server_id: str = typer.Argument(...)) -> None:
    """Probe an MCP server and display its advertised tools."""
    cfg = next((s for s in load_mcp_servers() if s.id == server_id), None)
    if cfg is None:
        _console.print(f"[red]MCP server not found:[/red] {server_id}")
        raise typer.Exit(code=1)
    tools = list_mcp_tools(cfg)
    _console.print(f"Server [cyan]{cfg.id}[/cyan] advertised [bold]{len(tools)}[/bold] tool(s):")
    for t in tools:
        _console.print(f"  - {t.get('name')}: {t.get('description', '')}")


@mcp_app.command("serve")
def mcp_serve() -> None:
    """Expose N.A.D.I.A.'s safe local tools over stdio JSON-RPC 2.0 MCP."""
    serve_mcp_stdio()

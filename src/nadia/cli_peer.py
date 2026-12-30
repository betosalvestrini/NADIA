"""CLI subcommands for Phase 6B (Cascadia) LAN peer-pooling."""

from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table

from nadia.cluster import PeerRegistry, load_or_create_cluster_token, validate_peer_url

peer_app = typer.Typer(
    help="Phase 6B (Cascadia): Opt-in LAN peer-pooling for 4-8 GB node clusters.",
    no_args_is_help=True,
)
console = Console()


@peer_app.command("token")
def peer_token() -> None:
    """Print (or initialize) the 0600 pairing secret for LAN peer authentication."""
    tok = load_or_create_cluster_token()
    console.print(f"[green]Cluster pairing token:[/green] {tok}")
    console.print(
        "[dim]Stored at ~/.nadia/cluster_secret.json (override: NADIA_CLUSTER_TOKEN).[/dim]"
    )


@peer_app.command("serve")
def peer_serve(
    model_id: str,
    host: str = typer.Option("0.0.0.0", "--host"),
    port: int = typer.Option(8095, "--port"),
    backend_port: int = typer.Option(8096, "--backend-port"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Expose a model as an authenticated Mode 1 LAN peer worker."""
    from nadia.cli import _execute_serve

    tok = load_or_create_cluster_token()
    console.print(f"[green]Peer worker endpoint:[/green] http://{host}:{port}")
    console.print(
        f"[dim]Pair another node with: nadia peer join http://<this-ip>:{port} "
        "(auth: ~/.nadia/cluster_secret.json)[/dim]"
    )
    _execute_serve(
        model_id=model_id,
        host=host,
        port=port,
        backend_port=backend_port,
        api_key=tok,
        cluster_token=tok,
        dry_run=dry_run,
    )


@peer_app.command("join")
def peer_join(
    peer_url: str,
    name: str = typer.Option("", "--name", help="Friendly label for this peer node."),
) -> None:
    """Explicitly authorize a trusted LAN peer URL for task offload or RPC splitting."""
    reg = PeerRegistry()
    try:
        clean = validate_peer_url(peer_url)
    except ValueError as exc:
        console.print(f"[red]Invalid peer URL:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    node = reg.add_peer(clean, name=name)
    console.print(
        f"[green]Paired peer[/green] [cyan]{node.peer_id}[/cyan]: {node.name} ({node.base_url})"
    )


@peer_app.command("status")
def peer_status() -> None:
    """List explicitly paired LAN peers and circuit-breaker health."""
    peers = PeerRegistry().list_peers()
    if not peers:
        console.print("[dim]No LAN peers paired. Clustering is disabled by default.[/dim]")
        return
    table = Table(title="Paired LAN Peers", border_style="cyan")
    table.add_column("Peer ID", style="bold cyan")
    table.add_column("Name")
    table.add_column("URL")
    table.add_column("Healthy")
    table.add_column("Latency (ms)")
    table.add_column("Failures")
    for p in peers:
        table.add_row(
            p.peer_id,
            p.name,
            p.base_url,
            "yes" if p.healthy else "no",
            f"{p.last_latency_ms:.1f}" if p.last_latency_ms is not None else "-",
            str(p.failure_count),
        )
    console.print(table)


@peer_app.command("remove")
def peer_remove(peer_id: str) -> None:
    """Remove a paired LAN peer from the local allowlist."""
    ok = PeerRegistry().remove_peer(peer_id)
    if not ok:
        console.print(f"[red]Peer '{peer_id}' not found.[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Removed[/green] {peer_id}")

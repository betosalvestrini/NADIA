"""CLI commands for Phase 11 Guided Docker Services (`nadia docker`)."""

from __future__ import annotations

import typer
from nadia_profiler import probe_hardware_cached
from rich.console import Console
from rich.table import Table

from nadia.docker_ops import (
    DOCKER_SERVICE_CATALOG,
    build_network_exposure_guide,
    check_host_fit,
    get_container_logs,
    get_service_blueprint,
    list_containers,
    manage_docker_target,
    write_compose_draft,
)

docker_app = typer.Typer(
    help="Guided self-hosted Docker service launcher, monitor & safe network exposure coach.",
    no_args_is_help=True,
)
_console = Console()


@docker_app.command("catalog")
def docker_catalog() -> None:
    """List curated lightweight self-hosted Docker services with host RAM fit."""
    prof = probe_hardware_cached()
    tbl = Table(title="Curated Self-Hosted Services")
    tbl.add_column("ID", style="cyan")
    tbl.add_column("Name")
    tbl.add_column("Category")
    tbl.add_column("Min RAM", justify="right")
    tbl.add_column("Port", justify="right")
    tbl.add_column("Fit")
    for s in DOCKER_SERVICE_CATALOG:
        fit = check_host_fit(s, prof)
        tbl.add_row(
            s.id, s.name, s.category, f"{s.min_ram_mb} MB", str(s.default_port), fit["verdict"]
        )
    _console.print(tbl)


@docker_app.command("explain")
def docker_explain(service_id: str = typer.Argument(...)) -> None:
    """Explain what a service does, RAM fit, and manual setup steps."""
    svc = get_service_blueprint(service_id)
    if svc is None:
        _console.print(f"[red]Unknown service:[/red] {service_id}")
        raise typer.Exit(code=1)
    fit = check_host_fit(svc, probe_hardware_cached())
    _console.print(f"[bold cyan]{svc.name}[/bold cyan] ({svc.category})\n{svc.what_it_does}")
    _console.print(f"[bold]Host fit:[/bold] {fit['note']}")
    _console.print("[bold]Manual setup steps:[/bold]")
    for i, st in enumerate(svc.manual_setup_steps, start=1):
        _console.print(f"  {i}. {st}")


@docker_app.command("draft")
def docker_draft(
    service_id: str = typer.Argument(...),
    bind_host: str = typer.Option("127.0.0.1", "--bind"),
    port: int = typer.Option(0, "--port"),
) -> None:
    """Generate a safe, loopback-default, mem-capped docker-compose.yml draft."""
    svc = get_service_blueprint(service_id)
    if svc is None:
        _console.print(f"[red]Unknown service:[/red] {service_id}")
        raise typer.Exit(code=1)
    path = write_compose_draft(svc, bind_host=bind_host, host_port=port or None)
    _console.print(f"Drafted safe Compose file at [cyan]{path}[/cyan].")


@docker_app.command("status")
def docker_status() -> None:
    """Show running/stopped Docker containers and resource usage."""
    res = list_containers(all_containers=True)
    d_info = res.get("docker") or {}
    _console.print(d_info.get("message", ""))
    containers = res.get("containers") or []
    if not containers:
        return
    tbl = Table(title="Docker Containers")
    tbl.add_column("Name", style="cyan")
    tbl.add_column("Image")
    tbl.add_column("State")
    tbl.add_column("CPU")
    tbl.add_column("MEM")
    tbl.add_column("Ports")
    for c in containers:
        tbl.add_row(c["name"], c["image"], c["state"], c["cpu"], c["mem"], c["ports"])
    _console.print(tbl)


@docker_app.command("up")
def docker_up(
    service_id: str = typer.Argument(...),
    yes: bool = typer.Option(False, "--yes", "-y", help="Confirm starting container stack."),
) -> None:
    """Start a drafted Docker Compose stack (confirmation required)."""
    if not yes:
        _console.print(
            f"[yellow]Confirmation required.[/yellow] Re-run with --yes to start '{service_id}'."
        )
        raise typer.Exit(code=1)
    res = manage_docker_target("up", service_id)
    _console.print(res.get("output") or res.get("error") or str(res))


@docker_app.command("stop")
def docker_stop(
    target: str = typer.Argument(...),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Stop a Docker container."""
    if not yes:
        _console.print(f"[yellow]Re-run with --yes to stop '{target}'.[/yellow]")
        raise typer.Exit(code=1)
    res = manage_docker_target("stop", target)
    _console.print(res.get("output") or res.get("error") or str(res))


@docker_app.command("logs")
def docker_logs(
    container: str = typer.Argument(...), tail: int = typer.Option(80, "--tail")
) -> None:
    """View secret-scrubbed container log tail."""
    res = get_container_logs(container, tail=tail)
    _console.print(res.get("logs") or res.get("error") or "")


@docker_app.command("expose")
def docker_expose(
    service_id: str = typer.Argument(...), port: int = typer.Option(0, "--port")
) -> None:
    """Show the Safe Network Exposure Guide (LAN, HTTPS proxy, Tailscale/WireGuard)."""
    g = build_network_exposure_guide(service_id, port=port or None)
    _console.print(f"[bold yellow]Warning:[/bold yellow] {g['warning']}")
    for o in g["options"]:
        _console.print(
            f"\n[bold cyan]{o['title']}[/bold cyan] (`{o['binding']}`)\n  {o['summary']}"
        )

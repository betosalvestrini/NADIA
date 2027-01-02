"""CLI commands for Phase 10 Independent Persona Agents & Schedules."""

from __future__ import annotations

import httpx
import typer
from rich.console import Console
from rich.table import Table

from nadia.agents.scheduler import (
    add_agent_schedule,
    list_all_schedules,
    remove_agent_schedule,
)
from nadia.agents.schema import AgentManifest, AgentSchedule
from nadia.agents.store import delete_agent, get_agent, list_agents, save_agent

agents_app = typer.Typer(
    help="Manage independent persona agents sharing a single local LLM.",
    no_args_is_help=True,
)
schedule_app = typer.Typer(
    help="Manage proactive local schedules attached to persona agents.",
    no_args_is_help=True,
)
_console = Console()


@agents_app.command("list")
def agents_list() -> None:
    """List configured persona agents."""
    items = list_agents()
    tbl = Table(title="Independent Persona Agents")
    tbl.add_column("ID", style="cyan")
    tbl.add_column("Persona", style="green")
    tbl.add_column("Role")
    tbl.add_column("Voice")
    tbl.add_column("Tools", justify="right")
    tbl.add_column("Writes")
    tbl.add_column("Enabled")
    for a in items:
        tbl.add_row(
            a.id,
            a.display_name(),
            a.name,
            f"{a.voice_gender}/{a.voice_id}",
            str(len(a.allowed_tools)),
            "yes" if a.allow_writes else "no",
            "yes" if a.enabled else "no",
        )
    _console.print(tbl)


@agents_app.command("create")
def agents_create(
    agent_id: str = typer.Argument(...),
    name: str = typer.Option("", "--name"),
    prompt: str = typer.Option("You are a helpful local specialist.", "--prompt"),
    description: str = typer.Option("", "--description"),
    tools: str = typer.Option("", "--tools", help="Comma-separated allowed tool names."),
    voice_gender: str = typer.Option("female", "--voice-gender"),
    allow_writes: bool = typer.Option(False, "--allow-writes/--read-only"),
) -> None:
    """Create a declarative persona agent manifest (~1-2 KB JSON)."""
    manifest = AgentManifest(
        id=agent_id,
        name=name.strip() or agent_id,
        description=description.strip(),
        system_prompt=prompt.strip(),
        allowed_tools=[t.strip() for t in tools.split(",") if t.strip()],
        voice_gender="male" if voice_gender.lower() == "male" else "female",  # type: ignore[arg-type]
        allow_writes=allow_writes,
    )
    save_agent(manifest)
    _console.print(f"Saved agent [cyan]{manifest.id}[/cyan] ({manifest.name}).")


@agents_app.command("show")
def agents_show(agent_id: str = typer.Argument(...)) -> None:
    """Display full JSON manifest for a persona agent."""
    agent = get_agent(agent_id)
    if agent is None:
        _console.print(f"[red]Agent not found:[/red] {agent_id}")
        raise typer.Exit(code=1)
    _console.print_json(agent.model_dump_json(indent=2))


@agents_app.command("delete")
def agents_delete(agent_id: str = typer.Argument(...)) -> None:
    """Delete a persona agent manifest."""
    if delete_agent(agent_id):
        _console.print(f"Deleted agent [cyan]{agent_id}[/cyan].")
    else:
        _console.print(f"[red]Agent not found:[/red] {agent_id}")
        raise typer.Exit(code=1)


@agents_app.command("catalog")
def agents_catalog(
    group: str = typer.Option("", "--group", "-g", help="Filter by group: 23.1..23.5."),
) -> None:
    """List the 17 opt-in Phase 23 pre-built specialist persona agents."""
    from nadia.agents.catalog import catalog_status_payload

    payload = catalog_status_payload(group=group or None)
    tbl = Table(title="Pre-Built Specialist Catalog (0 MB idle until enabled)")
    tbl.add_column("Group", style="dim")
    tbl.add_column("ID", style="cyan")
    tbl.add_column("Persona", style="green")
    tbl.add_column("Role")
    tbl.add_column("Mascot")
    tbl.add_column("Status")
    tbl.add_column("Description")
    for s in payload["specialists"]:
        status = "installed" if s["installed"] else "available"
        tbl.add_row(
            s["group"],
            s["id"],
            s.get("persona_name") or s["name"],
            s["name"],
            s["mascot_id"],
            status,
            s["tagline"],
        )
    _console.print(tbl)


@agents_app.command("install")
def agents_install(
    agent_id: str = typer.Argument(..., help="Specialist ID (e.g. cooking-expert, docker-expert)."),
    side_agents: bool = typer.Option(True, "--side-agents/--no-side-agents"),
) -> None:
    """Enable an opt-in Phase 23 pre-built specialist persona agent."""
    from nadia.agents.catalog import install_prebuilt_agent

    try:
        installed = install_prebuilt_agent(agent_id, include_side_agents=side_agents)
    except ValueError as exc:
        _console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    for a in installed:
        _console.print(
            f"Enabled [cyan]{a.id}[/cyan] ({a.name}) · mascot=[green]{a.mascot_id}[/green]"
        )


@agents_app.command("run")
def agents_run(
    agent_id: str = typer.Argument(...),
    prompt: str = typer.Option(..., "--prompt", "-p"),
    url: str = typer.Option("http://127.0.0.1:8080", "--url"),
) -> None:
    """Send a prompt to a persona agent on a running N.A.D.I.A. gateway."""
    r = httpx.post(
        f"{url.rstrip('/')}/v1/chat/completions",
        json={
            "model": "local",
            "nadia_agent": agent_id,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
        },
        timeout=120.0,
    )
    r.raise_for_status()
    msg = (r.json().get("choices") or [{}])[0].get("message", {}).get("content", "")
    _console.print(msg)


@schedule_app.command("list")
def schedule_list() -> None:
    """List proactive local schedules across all persona agents."""
    items = list_all_schedules()
    if not items:
        _console.print("No schedules configured. Use: nadia schedule add <agent-id> <id> ...")
        return
    tbl = Table(title="Agent Schedules")
    tbl.add_column("Agent", style="cyan")
    tbl.add_column("ID")
    tbl.add_column("Schedule")
    tbl.add_column("Prompt")
    tbl.add_column("Enabled")
    for s in items:
        tbl.add_row(
            s["agent_id"],
            s["id"],
            s["schedule"],
            s["prompt"][:60],
            "yes" if s["enabled"] else "no",
        )
    _console.print(tbl)


@schedule_app.command("add")
def schedule_add(
    agent_id: str = typer.Argument(...),
    schedule_id: str = typer.Argument(...),
    schedule: str = typer.Option("daily:07:30", "--schedule", help="daily:HH:MM or every:SECONDS"),
    prompt: str = typer.Option(..., "--prompt"),
    label: str = typer.Option("", "--label"),
) -> None:
    """Attach a recurring routine to a persona agent."""
    sch = AgentSchedule(
        id=schedule_id.strip().lower(),
        label=label.strip() or schedule_id,
        schedule=schedule.strip(),
        prompt=prompt.strip(),
    )
    add_agent_schedule(agent_id, sch)
    _console.print(f"Added schedule [cyan]{agent_id}:{sch.id}[/cyan] ({sch.schedule}).")


@agents_app.command("tasks")
def agents_tasks(
    status: str = typer.Option("all", "--status", "-s"),
    limit: int = typer.Option(20, "--limit", "-n"),
) -> None:
    """List background persona agent tasks."""
    from nadia.agents.tasks import AgentTaskStore

    items = AgentTaskStore().load_all()
    if status.lower() != "all":
        items = [t for t in items if t.status == status.lower()]
    tbl = Table(title="Background Agent Tasks")
    tbl.add_column("ID", style="cyan")
    tbl.add_column("Agent")
    tbl.add_column("Status")
    tbl.add_column("Source")
    tbl.add_column("Title")
    tbl.add_column("Artifacts", justify="right")
    for t in items[:limit]:
        tbl.add_row(
            t.id,
            t.persona_name or t.agent_id,
            t.status,
            t.source,
            t.title[:48],
            str(len(t.artifacts)),
        )
    _console.print(tbl)


@agents_app.command("dispatch")
def agents_dispatch(
    agent_id: str = typer.Argument(...),
    prompt: str = typer.Option(..., "--prompt", "-p"),
    title: str = typer.Option("", "--title"),
    url: str = typer.Option("http://127.0.0.1:8080", "--url"),
) -> None:
    """Queue a background task for a persona agent on a running N.A.D.I.A. gateway."""
    r = httpx.post(
        f"{url.rstrip('/')}/nadia/ui/agents/tasks",
        json={"agent_id": agent_id, "prompt": prompt, "title": title},
        timeout=30.0,
    )
    r.raise_for_status()
    t = r.json().get("task") or {}
    _console.print(
        f"Queued task [cyan]{t.get('id')}[/cyan] for "
        f"[green]{t.get('persona_name') or agent_id}[/green] ({t.get('status')})."
    )


@agents_app.command("artifacts")
def agents_artifacts(
    agent_id: str = typer.Option("", "--agent", "-a"),
    kind: str = typer.Option("", "--kind", "-k"),
) -> None:
    """List saved research reports and generated agent artifacts."""
    from nadia.tools.artifact_tools import list_artifact_records

    items = list_artifact_records(agent_id=agent_id, kind=kind, limit=50)
    tbl = Table(title="Saved Agent Reports & Artifacts")
    tbl.add_column("ID", style="cyan")
    tbl.add_column("Kind")
    tbl.add_column("Agent")
    tbl.add_column("Title")
    tbl.add_column("File")
    tbl.add_column("Bytes", justify="right")
    for r in items:
        tbl.add_row(
            r["id"],
            r["kind"],
            r.get("agent_id") or "-",
            r["title"][:44],
            r["filename"],
            str(r["size_bytes"]),
        )
    _console.print(tbl)


@schedule_app.command("remove")
def schedule_remove(
    agent_id: str = typer.Argument(...), schedule_id: str = typer.Argument(...)
) -> None:
    """Remove a schedule from a persona agent."""
    if remove_agent_schedule(agent_id, schedule_id):
        _console.print(f"Removed schedule [cyan]{agent_id}:{schedule_id}[/cyan].")
    else:
        _console.print("[red]Schedule not found.[/red]")
        raise typer.Exit(code=1)


@schedule_app.command("run")
def schedule_run(
    agent_id: str = typer.Argument(...),
    schedule_id: str = typer.Argument(...),
    url: str = typer.Option("http://127.0.0.1:8080", "--url"),
) -> None:
    """Trigger an existing agent schedule immediately on a running gateway."""
    r = httpx.post(
        f"{url.rstrip('/')}/nadia/ui/schedules/{agent_id}/{schedule_id}/run",
        timeout=30.0,
    )
    r.raise_for_status()
    t = r.json().get("task") or {}
    _console.print(
        f"Triggered schedule [cyan]{agent_id}:{schedule_id}[/cyan] -> task {t.get('id')}."
    )

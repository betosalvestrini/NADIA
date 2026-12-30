"""CLI subcommands for Phase 16 adaptive memory, web cache & offline N.A.D.I.A. handbook."""

from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table

from nadia.knowledge import NadiaHandbookIndex
from nadia.memory_learn import LearnedMemoryStore
from nadia.tools.web_knowledge_cache import get_web_knowledge_cache

memory_app = typer.Typer(
    help="Phase 16: Adaptive user memory, correction aliases, web cache & offline handbook.",
    no_args_is_help=True,
)
_console = Console()


@memory_app.command("list")
def memory_list(profile_id: str = typer.Option("admin", "--profile")) -> None:
    store = LearnedMemoryStore()
    core = store.get_core_card(profile_id)
    if core.text:
        _console.print(f"[bold]Core Card ({profile_id}):[/bold] {core.text}")
    items = store.list_memories(profile_id=profile_id)
    table = Table(title=f"Learned Memories ({profile_id})")
    table.add_column("ID", style="cyan")
    table.add_column("Kind")
    table.add_column("Pinned")
    table.add_column("Hits", justify="right")
    table.add_column("Text")
    for m in items:
        table.add_row(m.id, m.kind, "yes" if m.pinned else "no", str(m.hits), m.text)
    _console.print(table)


@memory_app.command("remember")
def memory_remember(
    text: str = typer.Argument(...),
    kind: str = typer.Option("preference", "--kind"),
    profile_id: str = typer.Option("admin", "--profile"),
    pinned: bool = typer.Option(False, "--pin"),
) -> None:
    mem = LearnedMemoryStore().add_memory(text, kind=kind, profile_id=profile_id, pinned=pinned)
    _console.print(f"[green]Saved[/green] {mem.id} ({mem.kind}): {mem.text}")


@memory_app.command("forget")
def memory_forget(memory_id: str = typer.Argument(...)) -> None:
    if LearnedMemoryStore().delete_memory(memory_id):
        _console.print(f"[green]Forgot[/green] {memory_id}.")
    else:
        _console.print(f"[yellow]Not found:[/yellow] {memory_id}")


@memory_app.command("rules")
def memory_rules(profile_id: str = typer.Option("admin", "--profile")) -> None:
    rules = LearnedMemoryStore().list_correction_rules(profile_id)
    table = Table(title=f"Correction Rules ({profile_id})")
    table.add_column("ID", style="cyan")
    table.add_column("Type")
    table.add_column("Trigger")
    table.add_column("Replacement")
    for r in rules:
        table.add_row(r.id, r.rule_type, r.trigger_phrase, r.replacement)
    _console.print(table)


@memory_app.command("web-cache")
def memory_web_cache(
    clear: bool = typer.Option(False, "--clear", help="Clear all cached web lookups."),
) -> None:
    cache = get_web_knowledge_cache()
    if clear:
        removed = cache.clear()
        _console.print(f"[green]Cleared {removed} cached web entries.[/green]")
        return
    st = cache.stats()
    _console.print(
        f"Web Knowledge Cache: hot={st['hot_entries']} · cold={st['cold_entries']} · "
        f"disk={st['db_size_kb']} KB (cap {st['max_mb']} MB, idle RAM 0.0 MB)"
    )


@memory_app.command("handbook")
def memory_handbook(query: str = typer.Argument(...)) -> None:
    hits = NadiaHandbookIndex().search(query, limit=3)
    if not hits:
        _console.print("[yellow]No offline handbook matches.[/yellow]")
        return
    for h in hits:
        _console.print(f"[bold cyan]{h.section}[/bold cyan] ({h.file})\n{h.content}\n")

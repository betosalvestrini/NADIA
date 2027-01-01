"""Unified N.A.D.I.A. command-line interface (orchestrator over 6 layer packages)."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import httpx
import typer
import uvicorn
from nadia_compute import run_qnn_prompt
from nadia_profiler import (
    HardwareProfile,
    compute_memory_budget,
    probe_hardware,
)
from nadia_vision import OpticalMemoryIndex
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from nadia import __version__
from nadia.catalog.recommender import find_model, load_catalog
from nadia.cli_agents import agents_app, schedule_app
from nadia.cli_appliance import installer_app, register_appliance_commands, service_app
from nadia.cli_apps import apps_app
from nadia.cli_calendar import calendar_app
from nadia.cli_connectors import connectors_app
from nadia.cli_docker import docker_app
from nadia.cli_docs import docs_app
from nadia.cli_ecosystem import pack_app, register_ecosystem_commands
from nadia.cli_forge import forge_app
from nadia.cli_frontier import frontier_app
from nadia.cli_mcp import mcp_app
from nadia.cli_memory import memory_app
from nadia.cli_models import (
    models_app,
    sidecars_app,
)
from nadia.cli_models import resolve_profile as _resolve_profile
from nadia.cli_ops import backend_app, register_ops_commands, sessions_app
from nadia.cli_peer import peer_app
from nadia.cli_pool import pool_app
from nadia.cli_privacy import backup_app, profiles_app
from nadia.cli_tools import tools_app
from nadia.cli_ui import ui_app
from nadia.cli_vision import vision_app
from nadia.cli_voice import voice_app
from nadia.deploy.downloader import ensure_model_downloaded
from nadia.deploy.planner import create_deployment_plan
from nadia.server.app import create_app
from nadia.tools.web_search import format_search_context, search_web_live

app = typer.Typer(
    name="nadia",
    help=(
        "N.A.D.I.A. - Hardware-aware local LLM inference orchestrator for 4-16 GB systems "
        "(Linux & Windows; macOS planned)."
    ),
    no_args_is_help=True,
)
app.add_typer(models_app, name="models")
app.add_typer(sidecars_app, name="sidecars")
app.add_typer(backend_app, name="backend")
app.add_typer(sessions_app, name="sessions")
app.add_typer(vision_app, name="vision")
app.add_typer(docs_app, name="docs")
app.add_typer(voice_app, name="voice")
app.add_typer(tools_app, name="tools")
app.add_typer(calendar_app, name="calendar")
app.add_typer(connectors_app, name="connectors")
app.add_typer(pool_app, name="pool")
app.add_typer(peer_app, name="peer")
app.add_typer(forge_app, name="forge")
app.add_typer(frontier_app, name="frontier")
app.add_typer(mcp_app, name="mcp")
app.add_typer(memory_app, name="memory")
app.add_typer(agents_app, name="agents")
app.add_typer(schedule_app, name="schedule")
app.add_typer(docker_app, name="docker")
app.add_typer(profiles_app, name="profiles")
app.add_typer(backup_app, name="backup")
app.add_typer(service_app, name="service")
app.add_typer(installer_app, name="installer")
app.add_typer(pack_app, name="pack")
app.add_typer(apps_app, name="apps")
app.add_typer(ui_app, name="ui")
register_ops_commands(app)
register_appliance_commands(app)
register_ecosystem_commands(app)

console = Console()

def _print_profile(profile: HardwareProfile) -> None:
    budget = compute_memory_budget(profile)
    title = "N.A.D.I.A. Hardware Profile" + (" (SIMULATED)" if profile.is_simulated else "")

    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column("Field", style="bold cyan")
    table.add_column("Value")
    table.add_row("OS / Arch", f"{profile.os_name} / {profile.arch}")
    table.add_row("CPU", profile.cpu_model)
    table.add_row("Cores", f"{profile.physical_cores} physical / {profile.logical_cores} logical")
    table.add_row("SIMD ISA", profile.simd.best_label())
    table.add_row(
        "RAM",
        f"{profile.total_ram_gb:.2f} GB total / {profile.available_ram_gb:.2f} GB available "
        f"(tier: {profile.ram_tier.value})",
    )
    ch_label = f"{profile.memory_channels}-ch" if profile.memory_channels else "unknown"
    spd_label = f" @ {profile.memory_speed_mhz} MT/s" if profile.memory_speed_mhz else ""
    table.add_row(
        "Memory Bandwidth",
        f"~{profile.est_bandwidth_gbps:.1f} GB/s est ({ch_label}{spd_label})",
    )
    if profile.measured_bandwidth_gbps is not None:
        table.add_row("Py Micro-Bench", f"{profile.measured_bandwidth_gbps:.2f} GB/s")
    table.add_row("Storage", f"{profile.storage_class.value} ({profile.free_disk_gb:.1f} GB free)")
    accel_text = (
        ", ".join(f"{a.name} [{a.kind.value}]" for a in profile.accelerators)
        if profile.accelerators
        else "none detected (CPU-only path)"
    )
    table.add_row("Accelerators", accel_text)
    table.add_row("Safe Model Budget", f"{budget.total_model_budget_gb:.2f} GB total")
    table.add_row(
        "  Weights / KV / Scratch",
        f"{budget.active_weights_gb:.2f} GB / {budget.kv_cache_gb:.2f} GB / "
        f"{budget.static_scratch_gb:.2f} GB",
    )
    table.add_row(
        "Default Context / KV",
        f"{budget.default_ctx_tokens} tokens / {budget.kv_quant_default}",
    )
    console.print(Panel(table, title=title, border_style="cyan"))
    for warn in budget.warnings:
        console.print(f"[yellow]WARN:[/yellow] {warn}")


def _wait_for_backend(url: str, timeout_s: float = 45.0) -> bool:
    deadline = time.monotonic() + timeout_s
    health_url = f"{url.rstrip('/')}/health"
    while time.monotonic() < deadline:
        try:
            r = httpx.get(health_url, timeout=2.0)
            if r.status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    return False


def _execute_serve(
    model_id: str,
    host: str = "127.0.0.1",
    port: int = 8080,
    backend_port: int = 8081,
    backend: str = "auto",
    ctx: int | None = None,
    offload: str = "auto",
    no_think: bool = True,
    dry_run: bool = False,
    web_search: bool = False,
    web_search_mode: str | None = None,
    assistant_tools: bool = True,
    allow_side_effects: bool = False,
    default_system_prompt: bool = True,
    optical_recall: bool = False,
    threads: int | None = None,
    gpu_layers: int | None = None,
    repack: str = "auto",
    spec_type: str = "none",
    draft_model: str | None = None,
    draft_max: int = 8,
    kv_quant: str = "auto",
    mmproj: str | None = None,
    api_key: str | None = None,
    allow_unauthenticated_lan: bool = False,
    pool: str | None = None,
    rpc_peers: str | None = None,
    cluster_token: str | None = None,
    serve_only: bool = False,
    node_name: str | None = None,
    mdns: bool = True,
) -> None:
    from nadia.deploy.pool import ModelPoolManager, parse_pool_spec

    profile = probe_hardware()
    budget = compute_memory_budget(profile)
    rpc_list = [p.strip() for p in (rpc_peers or "").split(",") if p.strip()]

    if pool:
        pool_specs = parse_pool_spec(pool)
        if dry_run:
            console.print(f"[green]Gateway:[/green] http://{host}:{port}")
            console.print("[green]Pool slots:[/green]")
            for mid, role in pool_specs:
                console.print(f"  - {mid} (role={role})")
            return
        from nadia.server.auth import is_loopback_host, load_or_create_gateway_token

        resolved_api_key: str | None = api_key.strip() if api_key else None
        if not is_loopback_host(host) and not allow_unauthenticated_lan:
            resolved_api_key = resolved_api_key or load_or_create_gateway_token()
        pool_mgr = ModelPoolManager(profile, budget)
        try:
            for idx, (mid, role) in enumerate(pool_specs):
                pool_mgr.load_slot(mid, role=role, pinned=(idx == 0))
            console.print(f"[bold green]Companion UI:[/bold green] http://{host}:{port}/ui")
            fastapi_app = create_app(
                profile=profile,
                web_search_mode=web_search_mode or "auto",
                assistant_tools_enabled=assistant_tools,
                allow_side_effects=allow_side_effects,
                default_system_prompt=default_system_prompt,
                optical_recall_enabled=optical_recall,
                api_key=resolved_api_key,
                model_pool=pool_mgr,
                cluster_token=cluster_token,
            )
            uvicorn.run(fastapi_app, host=host, port=port)
        finally:
            pool_mgr.shutdown_all()
        return

    spec = find_model(model_id)
    if spec is None:
        console.print(f"[red]Model '{model_id}' not found.[/red]")
        raise typer.Exit(code=1)

    resolved_ws_mode = web_search_mode
    if resolved_ws_mode is None:
        if web_search:
            resolved_ws_mode = "always"
        elif spec.active_params_b <= 4.0:
            # Small models benefit strongly from grounded live web search by default.
            resolved_ws_mode = "auto"
        else:
            resolved_ws_mode = "off"

    draft_spec = find_model(draft_model) if draft_model else None
    draft_path = ensure_model_downloaded(draft_spec, dry_run=dry_run) if draft_spec else None
    slot_dir = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "kv_slots"
    if not dry_run:
        slot_dir.mkdir(parents=True, exist_ok=True)

    model_path = ensure_model_downloaded(spec, dry_run=dry_run)
    plan = create_deployment_plan(
        model=spec,
        profile=profile,
        budget=budget,
        backend_override=backend,
        ctx_override=ctx,
        offload=offload,
        no_think=no_think,
        host="127.0.0.1",
        port=backend_port,
        mode="serve",
        model_path=model_path,
        threads=threads,
        gpu_layers=gpu_layers,
        repack=repack,  # type: ignore[arg-type]
        spec_type=spec_type,
        draft_model=draft_spec,
        draft_model_path=draft_path,
        draft_max=draft_max,
        slot_save_path=slot_dir,
        kv_quant=kv_quant,
        mmproj_path=mmproj,
        rpc_peers=rpc_list,
    )

    if dry_run:
        console.print(f"[green]Gateway:[/green] http://{host}:{port}")
        if rpc_list:
            console.print(f"[green]RPC peers:[/green] {', '.join(rpc_list)}")
        console.print(f"[green]Upstream backend cmd:[/green] {' '.join(plan.command)}")
        for warn in plan.warnings:
            console.print(f"[yellow]WARN:[/yellow] {warn}")
        return

    if plan.binary_path is None:
        console.print(
            f"[red]Backend '{plan.backend}' server binary not found.[/red] "
            f"Install via 'nadia backend install {plan.backend} --prebuilt' or register a binary."
        )
        raise typer.Exit(code=1)

    if plan.model.id.startswith("ajax-"):
        from nadia.tools.ajax_router import AjaxToolRouter, assess_ajax_router_eligibility
        from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER

        elig = assess_ajax_router_eligibility(profile, model_ram_gb=plan.est_ram_gb)
        if elig.eligible and elig.runtime_installed:
            DEFAULT_TOOL_MANAGER.set_neural_router(AjaxToolRouter())
            console.print(
                "[green]Ajax Router enabled alongside Ajax[/green] "
                f"({elig.reason})"
            )
        else:
            DEFAULT_TOOL_MANAGER.set_neural_router(None)
            console.print(f"[dim]Ajax Router skipped: {elig.reason}[/dim]")

    import threading

    from nadia.deploy.downloader import resolve_model_path

    switch_lock = threading.Lock()
    runtime_ctx: dict[str, object] = {
        "plan": plan,
        "upstream_url": None if plan.backend == "qnn" else f"http://127.0.0.1:{backend_port}",
        "backend_pid": os.getpid() if plan.backend == "qnn" else None,
        "in_process_qnn": plan.backend == "qnn",
    }
    proc_holder: dict[str, subprocess.Popen[bytes] | None] = {"proc": None}

    def _stop_current_proc() -> None:
        old = proc_holder.get("proc")
        if old is not None:
            try:
                old.terminate()
                old.wait(timeout=5)
            except Exception:
                try:
                    old.kill()
                except Exception:
                    pass
            proc_holder["proc"] = None

    def _switch_model(
        new_model_id: str,
        ctx_override: int | None = None,
        kv_quant_override: str | None = None,
    ) -> dict[str, object]:
        with switch_lock:
            new_spec = find_model(new_model_id)
            if new_spec is None:
                raise FileNotFoundError(f"Model '{new_model_id}' not found in catalog.")
            new_path = resolve_model_path(new_spec)
            exists = (
                (new_path.exists() and any(new_path.iterdir()))
                if new_spec.hf_filename == "*"
                else new_path.is_file()
            )
            if not exists:
                raise FileNotFoundError(
                    f"Model '{new_model_id}' is not downloaded yet. "
                    f"Run: nadia models download {new_model_id}"
                )
            override_ctx = ctx_override if ctx_override is not None else ctx
            override_kv = kv_quant_override if kv_quant_override is not None else kv_quant
            new_plan = create_deployment_plan(
                model=new_spec,
                profile=profile,
                budget=budget,
                backend_override="auto",
                ctx_override=override_ctx,
                offload=offload,
                no_think=no_think,
                host="127.0.0.1",
                port=backend_port,
                mode="serve",
                model_path=new_path,
                threads=threads,
                gpu_layers=gpu_layers,
                repack=repack,  # type: ignore[arg-type]
                slot_save_path=slot_dir,
                kv_quant=override_kv,
            )
            if new_plan.binary_path is None:
                raise RuntimeError(f"Backend '{new_plan.backend}' binary not installed.")
            _stop_current_proc()
            if new_plan.backend == "qnn":
                runtime_ctx.update(
                    {
                        "plan": new_plan,
                        "upstream_url": None,
                        "backend_pid": os.getpid(),
                        "in_process_qnn": True,
                    }
                )
            else:
                new_env = dict(os.environ)
                new_env.update(new_plan.env)
                new_proc = subprocess.Popen(new_plan.command, env=new_env)
                proc_holder["proc"] = new_proc
                new_upstream = f"http://127.0.0.1:{backend_port}"
                if not _wait_for_backend(new_upstream, timeout_s=90.0):
                    _stop_current_proc()
                    raise RuntimeError(f"Backend for '{new_model_id}' failed to become healthy.")
                runtime_ctx.update(
                    {
                        "plan": new_plan,
                        "upstream_url": new_upstream,
                        "backend_pid": new_proc.pid,
                        "in_process_qnn": False,
                    }
                )
            return {
                "status": "switched",
                "model_id": new_model_id,
                "backend": new_plan.backend,
            }

    from nadia.server.auth import is_loopback_host, load_or_create_gateway_token

    resolved_api_key: str | None = api_key.strip() if api_key else None
    if not is_loopback_host(host):
        if allow_unauthenticated_lan:
            console.print(
                "[yellow]WARN: --allow-unauthenticated-lan enabled on non-loopback bind; "
                "all gateway APIs & tools are exposed without auth.[/yellow]"
            )
        else:
            resolved_api_key = resolved_api_key or load_or_create_gateway_token()
            console.print(
                "[green]LAN auth enabled:[/green] Bearer token required for /v1/* & /nadia/* "
                "(stored in ~/.nadia/gateway_auth.json; override with NADIA_API_KEY)."
            )

    from nadia.server.mdns import NadiaMdnsBeacon
    from nadia.server.pairing import build_pairing_payload, render_pairing_terminal_box

    beacon: NadiaMdnsBeacon | None = None
    if serve_only:
        pair_payload = build_pairing_payload(
            host=host,
            port=port,
            token=resolved_api_key or "",
            device_name=node_name,
            serve_only=True,
            model_id=plan.model.id,
        )
        console.print(
            Panel(
                render_pairing_terminal_box(pair_payload),
                title="Serve-Only Mode — Thin-Client Pairing",
                border_style="cyan",
            )
        )
        if mdns and not is_loopback_host(host):
            beacon = NadiaMdnsBeacon(
                name=pair_payload.device_name,
                port=port,
                version=__version__,
                serve_only=True,
                model_id=plan.model.id,
            )
            beacon.start()

    if plan.backend == "qnn":
        if not serve_only:
            console.print(f"[bold green]Companion UI:[/bold green] http://{host}:{port}/ui")
        fastapi_app = create_app(
            plan=plan,
            profile=profile,
            upstream_url=None,
            backend_pid=os.getpid(),
            web_search_mode=resolved_ws_mode,
            assistant_tools_enabled=assistant_tools,
            allow_side_effects=allow_side_effects,
            default_system_prompt=default_system_prompt,
            optical_recall_enabled=optical_recall,
            model_switcher=_switch_model,
            runtime_ctx=runtime_ctx,
            api_key=resolved_api_key,
            cluster_token=cluster_token,
            serve_only=serve_only,
            node_name=node_name,
            advertised_host=host,
            advertised_port=port,
        )
        try:
            uvicorn.run(fastapi_app, host=host, port=port)
        finally:
            if beacon is not None:
                beacon.stop()
            _stop_current_proc()
        return

    env = dict(os.environ)
    env.update(plan.env)
    proc = subprocess.Popen(plan.command, env=env)
    proc_holder["proc"] = proc
    runtime_ctx["backend_pid"] = proc.pid
    upstream = f"http://127.0.0.1:{backend_port}"
    try:
        console.print(f"[cyan]Waiting for {plan.backend} backend on {upstream}...[/cyan]")
        _wait_for_backend(upstream, timeout_s=90.0)
        if not serve_only:
            console.print(f"[bold green]Companion UI:[/bold green] http://{host}:{port}/ui")
        fastapi_app = create_app(
            plan=plan,
            profile=profile,
            upstream_url=upstream,
            backend_pid=proc.pid,
            web_search_mode=resolved_ws_mode,
            assistant_tools_enabled=assistant_tools,
            allow_side_effects=allow_side_effects,
            default_system_prompt=default_system_prompt,
            optical_recall_enabled=optical_recall,
            model_switcher=_switch_model,
            runtime_ctx=runtime_ctx,
            api_key=resolved_api_key,
            cluster_token=cluster_token,
            serve_only=serve_only,
            node_name=node_name,
            advertised_host=host,
            advertised_port=port,
        )
        uvicorn.run(fastapi_app, host=host, port=port)
    finally:
        if beacon is not None:
            beacon.stop()
        _stop_current_proc()


def _execute_deploy(
    model_id: str,
    backend: str = "auto",
    ctx: int | None = None,
    offload: str = "auto",
    no_think: bool = True,
    dry_run: bool = False,
    serve_mode: bool = False,
    host: str = "127.0.0.1",
    port: int = 8080,
    backend_port: int = 8081,
    simulate_ram: float | None = None,
    simulate_storage: str | None = None,
    prompt: str | None = None,
    max_tokens: int | None = None,
    web_search: bool = False,
    optical_recall: bool = False,
    threads: int | None = None,
    gpu_layers: int | None = None,
    repack: str = "auto",
    kv_quant: str = "auto",
    mmproj: str | None = None,
) -> None:
    spec = find_model(model_id)
    if spec is None:
        console.print(f"[red]Model '{model_id}' not found. Run 'nadia models list --all'.[/red]")
        raise typer.Exit(code=1)

    search_ctx: str | None = None
    search_hits = []
    ctx_blocks: list[str] = []
    effective_prompt = prompt
    if optical_recall and prompt:
        recalled = OpticalMemoryIndex().search(prompt, limit=3)
        if recalled:
            lines = ["Archived context snippets (cite [page_id] when relevant):"]
            for p in recalled:
                lines.append(f"- [{p.page_id}] {p.summary}")
            ctx_blocks.append("\n".join(lines))
    if web_search and prompt:
        search_hits = search_web_live(prompt, max_results=4)
        search_ctx = format_search_context(prompt, search_hits)
        ctx_blocks.append(search_ctx)
    if ctx_blocks and prompt and spec.preferred_backend != "qnn":
        joined = "\n\n".join(ctx_blocks)
        effective_prompt = f"{joined}\n\nQuestion: {prompt}\nAnswer concisely:"
    elif ctx_blocks and spec.preferred_backend == "qnn":
        search_ctx = "\n\n".join(ctx_blocks)

    profile = _resolve_profile(simulate_ram=simulate_ram, simulate_storage=simulate_storage)
    budget = compute_memory_budget(profile)
    model_path = ensure_model_downloaded(spec, dry_run=dry_run)
    run_mode = "serve" if serve_mode else "chat"
    plan = create_deployment_plan(
        model=spec,
        profile=profile,
        budget=budget,
        backend_override=backend,
        ctx_override=ctx,
        offload=offload,
        no_think=no_think,
        host="127.0.0.1",
        port=backend_port if serve_mode else port,
        mode=run_mode,
        model_path=model_path,
        prompt=effective_prompt,
        max_tokens=max_tokens,
        threads=threads,
        gpu_layers=gpu_layers,
        repack=repack,  # type: ignore[arg-type]
        kv_quant=kv_quant,
        mmproj_path=mmproj,
    )

    console.print(
        Panel(
            f"[bold]Model:[/bold] {plan.model.name} ({plan.model.id})\n"
            f"[bold]Backend:[/bold] {plan.backend} ({plan.binary_path or 'not installed'})\n"
            f"[bold]Model Path:[/bold] {plan.model_path}\n"
            f"[bold]Context / KV:[/bold] {plan.ctx_tokens} / {plan.kv_quant}\n"
            f"[bold]Offload / gpu_layers / mlock:[/bold] "
            f"{plan.offload_mode} / {plan.gpu_layers} / {plan.allow_mlock}\n"
            f"[bold]Est RAM / Formula tok/s*:[/bold] "
            f"{plan.est_ram_gb:.2f} GB / ~{plan.est_tok_s:.1f} tok/s\n"
            f"[bold]Env:[/bold] {plan.env}\n"
            f"[bold]Command:[/bold] {' '.join(plan.command)}",
            title="N.A.D.I.A. Deployment Plan" + (" (DRY RUN)" if dry_run else ""),
            border_style="green",
        )
    )
    console.print("[dim]* Formula estimate (bandwidth / active weights), not measured.[/dim]")
    for warn in plan.warnings:
        console.print(f"[yellow]WARN:[/yellow] {warn}")

    if dry_run:
        return

    if plan.binary_path is None:
        console.print(
            f"[red]Cannot launch:[/red] backend '{plan.backend}' ({run_mode}) binary missing."
        )
        raise typer.Exit(code=1)

    if serve_mode:
        _execute_serve(
            model_id=model_id,
            host=host,
            port=port,
            backend_port=backend_port,
            backend=backend,
            ctx=ctx,
            offload=offload,
            no_think=no_think,
            dry_run=False,
            web_search=web_search,
            threads=threads,
            kv_quant=kv_quant,
        )
        return

    if plan.backend == "qnn":
        res = run_qnn_prompt(
            model_dir=plan.model_path,
            prompt=prompt or "Hello! Briefly introduce yourself.",
            max_tokens=max_tokens or 128,
            system_prompt=search_ctx,
        )
        console.print(
            Panel(res["text"], title=f"{plan.model.id} [NPU QNN HTP]", border_style="cyan")
        )
        console.print(
            f"[dim]Device: {res['device']} | Load: {res['load_s']}s | "
            f"Prompt: {res['prompt_tok_s']} tok/s | Decode: {res['decode_tok_s']} tok/s | "
            f"RSS: {res['rss_gb']} GB[/dim]"
        )
        for idx, hit in enumerate(search_hits, start=1):
            console.print(f"[dim][{idx}] {hit.title} - {hit.url}[/dim]")
        return

    env = dict(os.environ)
    env.update(plan.env)
    raise typer.Exit(code=subprocess.call(plan.command, env=env))


@app.command()
def version() -> None:
    """Print N.A.D.I.A. version."""
    console.print(f"nadia-ai {__version__}")


@app.command()
def probe(
    bench_bw: bool = typer.Option(False, "--bench-bw", help="Run copy micro-benchmark."),
    json_output: bool = typer.Option(False, "--json", help="Emit JSON output."),
) -> None:
    """Probe host hardware capabilities and deterministic memory budget."""
    profile = probe_hardware(bench_bw=bench_bw)
    budget = compute_memory_budget(profile)
    if json_output:
        console.print_json(
            json.dumps(
                {
                    "hardware": profile.model_dump(mode="json"),
                    "memory_budget": budget.model_dump(mode="json"),
                }
            )
        )
        return
    _print_profile(profile)


@app.command()
def deploy(
    model_id: str,
    backend: str = typer.Option("auto", "--backend"),
    ctx: int | None = typer.Option(None, "--ctx"),
    offload: str = typer.Option("auto", "--offload"),
    no_think: bool = typer.Option(True, "--no-think/--think"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    serve_mode: bool = typer.Option(False, "--serve"),
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8080, "--port"),
    backend_port: int = typer.Option(8081, "--backend-port"),
    simulate_ram: float | None = typer.Option(None, "--simulate-ram"),
    simulate_storage: str | None = typer.Option(None, "--simulate-storage"),
    gpu_layers: int | None = typer.Option(None, "--gpu-layers", help="Explicit GPU layer count."),
    kv_quant: str = typer.Option(
        "auto", "--kv-quant", help="KV cache quantization: auto|q8_0|q4_0|f16."
    ),
) -> None:
    """Resolve, download (optional), and plan/launch a model for this host."""
    _execute_deploy(
        model_id=model_id,
        backend=backend,
        ctx=ctx,
        offload=offload,
        no_think=no_think,
        dry_run=dry_run,
        serve_mode=serve_mode,
        host=host,
        port=port,
        backend_port=backend_port,
        simulate_ram=simulate_ram,
        simulate_storage=simulate_storage,
        gpu_layers=gpu_layers,
        kv_quant=kv_quant,
    )


@app.command()
def search(
    query: str,
    max_results: int = typer.Option(4, "--max-results"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Run live internet search used by --web-search augmented model turns."""
    results = search_web_live(query, max_results=max_results)
    if json_output:
        console.print_json(json.dumps([r.model_dump() for r in results]))
        return
    if not results:
        console.print("[yellow]No results found.[/yellow]")
        return
    for idx, res in enumerate(results, start=1):
        console.print(f"[bold cyan][{idx}] {res.title}[/bold cyan] ({res.source})")
        console.print(f"    {res.url}")
        if res.snippet:
            console.print(f"    [dim]{res.snippet}[/dim]")


@app.command()
def run(
    model_id: str,
    backend: str = typer.Option("auto", "--backend"),
    ctx: int | None = typer.Option(None, "--ctx"),
    offload: str = typer.Option("auto", "--offload"),
    no_think: bool = typer.Option(True, "--no-think/--think"),
    prompt: str | None = typer.Option(
        None, "--prompt", help="Single-shot prompt (non-interactive)."
    ),
    max_tokens: int | None = typer.Option(None, "--max-tokens", help="Max tokens for --prompt."),
    web_search: bool = typer.Option(
        False, "--web-search", help="Augment prompt with live web search."
    ),
    optical_recall: bool = typer.Option(
        False, "--optical-recall", help="Augment prompt with archived optical-recall snippets."
    ),
    threads: int | None = typer.Option(None, "--threads", help="Override CPU thread count."),
    gpu_layers: int | None = typer.Option(None, "--gpu-layers", help="Explicit GPU layer count."),
    repack: str = typer.Option("auto", "--repack", help="Weight repacking: auto|on|off."),
    kv_quant: str = typer.Option(
        "auto", "--kv-quant", help="KV cache quantization: auto|q8_0|q4_0|f16."
    ),
    mmproj: str | None = typer.Option(
        None, "--mmproj", help="Optional vision projector GGUF path for native multimodal chat."
    ),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Launch an interactive chat session or single-shot prompt."""
    _execute_deploy(
        model_id=model_id,
        backend=backend,
        ctx=ctx,
        offload=offload,
        no_think=no_think,
        dry_run=dry_run,
        serve_mode=False,
        prompt=prompt,
        max_tokens=max_tokens,
        web_search=web_search,
        optical_recall=optical_recall,
        threads=threads,
        gpu_layers=gpu_layers,
        repack=repack,
        kv_quant=kv_quant,
        mmproj=mmproj,
    )


@app.command()
def serve(
    model_id: str,
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8080, "--port"),
    backend_port: int = typer.Option(8081, "--backend-port"),
    backend: str = typer.Option("auto", "--backend"),
    ctx: int | None = typer.Option(None, "--ctx"),
    offload: str = typer.Option("auto", "--offload"),
    no_think: bool = typer.Option(True, "--no-think/--think"),
    web_search: bool = typer.Option(
        False, "--web-search", help="Always run web search on every turn."
    ),
    web_search_mode: str | None = typer.Option(
        None,
        "--web-search-mode",
        help="Web search mode: auto|always|off (defaults to 'auto' for <=4B models).",
    ),
    assistant_tools: bool = typer.Option(
        True,
        "--assistant-tools/--no-assistant-tools",
        help="Enable guardrailed everyday assistant tools (weather, files, calc, web, notes).",
    ),
    allow_side_effects: bool = typer.Option(
        False,
        "--allow-side-effects/--no-side-effects",
        help="Opt in to side-effect tools like open_url (default: blocked).",
    ),
    default_prompt: bool = typer.Option(
        True,
        "--default-prompt/--no-default-prompt",
        help="Inject default N.A.D.I.A. everyday assistant system prompt when none is sent.",
    ),
    optical_recall: bool = typer.Option(
        False, "--optical-recall", help="Enable archived optical recall by default."
    ),
    threads: int | None = typer.Option(None, "--threads", help="Override CPU thread count."),
    gpu_layers: int | None = typer.Option(None, "--gpu-layers", help="Explicit GPU layer count."),
    repack: str = typer.Option("auto", "--repack", help="Weight repacking: auto|on|off."),
    spec_type: str = typer.Option(
        "none",
        "--spec-type",
        help=(
            "Speculation: none (default for chat) | ngram-mod (best for code/editing) "
            "| ngram-cache | ngram-simple | draft-simple | draft-mtp."
        ),
    ),
    kv_quant: str = typer.Option(
        "auto", "--kv-quant", help="KV cache quantization: auto|q8_0|q4_0|f16."
    ),
    mmproj: str | None = typer.Option(
        None, "--mmproj", help="Optional vision projector GGUF path for native multimodal chat."
    ),
    draft_model: str | None = typer.Option(
        None, "--draft-model", help="Draft model ID for --spec-type draft-simple."
    ),
    draft_max: int = typer.Option(8, "--draft-max", help="Max draft tokens per step."),
    api_key: str | None = typer.Option(
        None,
        "--api-key",
        help="Optional Bearer token for API auth (auto-generated on non-loopback binds).",
    ),
    allow_unauthenticated_lan: bool = typer.Option(
        False,
        "--allow-unauthenticated-lan",
        help="Explicitly disable Bearer auth on non-loopback binds (unsafe on shared networks).",
    ),
    pool: str | None = typer.Option(
        None,
        "--pool",
        help="Multi-model pool spec, e.g. 'gemma-4-e2b:general,qwen3-14b-q4:coding'.",
    ),
    rpc_peers: str | None = typer.Option(
        None,
        "--rpc-peers",
        help="Comma-separated Mode 2 RPC peer host:port list (llama-server --rpc).",
    ),
    cluster_token: str | None = typer.Option(
        None,
        "--cluster-token",
        help="Optional Phase 6B cluster pairing token protecting /nadia/peer/*.",
    ),
    serve_only: bool = typer.Option(
        False,
        "--serve-only",
        help="Headless LLM + tools appliance mode (skips mounting UI routes & widget polling).",
    ),
    node_name: str | None = typer.Option(
        None,
        "--node-name",
        help="Friendly device name advertised in /nadia/node/info, QR pairing & mDNS.",
    ),
    mdns: bool = typer.Option(
        True,
        "--mdns/--no-mdns",
        help="Advertise _nadia._tcp.local. on LAN when running non-loopback --serve-only.",
    ),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Start the OpenAI-compatible N.A.D.I.A. gateway supervising a native backend."""
    _execute_serve(
        model_id=model_id,
        host=host,
        port=port,
        backend_port=backend_port,
        backend=backend,
        ctx=ctx,
        offload=offload,
        no_think=no_think,
        dry_run=dry_run,
        web_search=web_search,
        web_search_mode=web_search_mode,
        assistant_tools=assistant_tools,
        allow_side_effects=allow_side_effects,
        default_system_prompt=default_prompt,
        optical_recall=optical_recall,
        threads=threads,
        gpu_layers=gpu_layers,
        repack=repack,
        spec_type=spec_type,
        draft_model=draft_model,
        draft_max=draft_max,
        kv_quant=kv_quant,
        mmproj=mmproj,
        api_key=api_key,
        allow_unauthenticated_lan=allow_unauthenticated_lan,
        pool=pool,
        rpc_peers=rpc_peers,
        cluster_token=cluster_token,
        serve_only=serve_only,
        node_name=node_name,
        mdns=mdns,
    )


@app.command("pair")
def pair_cmd(
    host: str = typer.Option("0.0.0.0", "--host", help="Bind/LAN host to embed in pairing URI."),
    port: int = typer.Option(8080, "--port", help="Gateway port."),
    name: str | None = typer.Option(None, "--name", help="Friendly node name."),
    model_id: str = typer.Option("local", "--model", help="Model ID label."),
    serve_only: bool = typer.Option(True, "--serve-only/--full"),
    save_svg: str | None = typer.Option(None, "--save-svg", help="Optional path to save QR SVG."),
) -> None:
    """Print a 5-second pairing URI & token for Android/iOS or Desktop thin clients."""
    from pathlib import Path

    from nadia.server.auth import load_or_create_gateway_token
    from nadia.server.pairing import (
        build_pairing_payload,
        render_pairing_svg,
        render_pairing_terminal_box,
    )

    tok = load_or_create_gateway_token()
    payload = build_pairing_payload(
        host=host,
        port=port,
        token=tok,
        device_name=name,
        serve_only=serve_only,
        model_id=model_id,
    )
    console.print(
        Panel(
            render_pairing_terminal_box(payload),
            title="N.A.D.I.A. Thin-Client Pairing (5-Second Setup)",
            border_style="cyan",
        )
    )
    if save_svg:
        out = Path(save_svg)
        out.write_text(render_pairing_svg(payload), encoding="utf-8")
        console.print(f"[green]Saved pairing SVG:[/green] {out}")



__all__ = ["app", "load_catalog"]

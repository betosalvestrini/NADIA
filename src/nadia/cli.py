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
from nadia_compute import BackendManager, run_qnn_prompt, verify_qnn_htp_ep
from nadia_memory import KvSessionStore
from nadia_profiler import (
    AcceleratorKind,
    HardwareProfile,
    RamTier,
    StorageClass,
    apply_linux_tuning,
    audit_os_tuning,
    compute_memory_budget,
    probe_hardware,
    simulate_profile,
)
from nadia_vision import (
    OpticalMemoryIndex,
    SubprocessOcrWorker,
    archive_conversation_turns,
    evaluate_optical_recall_gate,
)
from nadia_voice import (
    LocalVoiceOrchestrator,
    PiperOnnxTts,
    SileroVadGatekeeper,
    SubprocessSttWorker,
    VoiceSidecarManager,
)
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from nadia import __version__
from nadia.bench.quality import run_quality_suite, save_quality_report
from nadia.bench.runner import run_server_benchmark
from nadia.catalog.recommender import (
    add_custom_model,
    evaluate_model,
    find_model,
    load_catalog,
    recommend_models,
)
from nadia.catalog.schema import (
    CompatibilityStatus,
    ModelArch,
    ModelSpec,
    QuantTier,
)
from nadia.catalog.sidecars import (
    SidecarKind,
    recommend_full_stack,
    recommend_sidecars,
)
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
models_app = typer.Typer(
    help="List, inspect, and register deployable models.", no_args_is_help=True
)
sidecars_app = typer.Typer(
    help="List hardware-matched OCR and Voice (VAD/STT/TTS) sidecars.", no_args_is_help=True
)
backend_app = typer.Typer(
    help="Inspect, install, or register native runtimes.", no_args_is_help=True
)
sessions_app = typer.Typer(
    help="Inspect saved compressed KV-cache sessions.", no_args_is_help=True
)
vision_app = typer.Typer(
    help="Layer 5: Archive chat pages to PNG and run transient OCR recall.",
    no_args_is_help=True,
)
voice_app = typer.Typer(
    help="Layer 6: On-demand CPU-first VAD, STT, and streaming TTS voice I/O.",
    no_args_is_help=True,
)

app.add_typer(models_app, name="models")
app.add_typer(sidecars_app, name="sidecars")
app.add_typer(backend_app, name="backend")
app.add_typer(sessions_app, name="sessions")
app.add_typer(vision_app, name="vision")
app.add_typer(voice_app, name="voice")

console = Console()

_STATUS_STYLE = {
    CompatibilityStatus.OPTIMAL: "[bold green][OPTIMAL][/bold green]",
    CompatibilityStatus.COMPATIBLE: "[green][COMPATIBLE][/green]",
    CompatibilityStatus.TIGHT: "[yellow][TIGHT][/yellow]",
    CompatibilityStatus.INCOMPATIBLE: "[red][INCOMPATIBLE][/red]",
}


def _resolve_profile(
    simulate_ram: float | None = None,
    simulate_storage: str | None = None,
    simulate_channels: int | None = None,
    simulate_simd: str | None = None,
    bench_bw: bool = False,
) -> HardwareProfile:
    if simulate_ram is not None:
        storage = StorageClass.NVME
        if simulate_storage:
            storage = StorageClass(simulate_storage.strip().lower())
        return simulate_profile(
            ram_gb=simulate_ram,
            storage=storage,
            channels=simulate_channels if simulate_channels is not None else 2,
            simd_level=simulate_simd or "avx2",
        )
    return probe_hardware(bench_bw=bench_bw)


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
    optical_recall: bool = False,
    threads: int | None = None,
    gpu_layers: int | None = None,
    repack: str = "auto",
    spec_type: str = "none",
    draft_model: str | None = None,
    draft_max: int = 8,
    kv_quant: str = "auto",
) -> None:
    spec = find_model(model_id)
    if spec is None:
        console.print(f"[red]Model '{model_id}' not found.[/red]")
        raise typer.Exit(code=1)

    draft_spec = find_model(draft_model) if draft_model else None
    draft_path = ensure_model_downloaded(draft_spec, dry_run=dry_run) if draft_spec else None
    slot_dir = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "kv_slots"
    if not dry_run:
        slot_dir.mkdir(parents=True, exist_ok=True)

    profile = probe_hardware()
    budget = compute_memory_budget(profile)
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
    )

    if dry_run:
        console.print(f"[green]Gateway:[/green] http://{host}:{port}")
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

    if plan.backend == "qnn":
        fastapi_app = create_app(
            plan=plan,
            profile=profile,
            upstream_url=None,
            backend_pid=os.getpid(),
            web_search_enabled=web_search,
            optical_recall_enabled=optical_recall,
        )
        uvicorn.run(fastapi_app, host=host, port=port)
        return

    env = dict(os.environ)
    env.update(plan.env)
    proc = subprocess.Popen(plan.command, env=env)
    upstream = f"http://127.0.0.1:{backend_port}"
    try:
        console.print(f"[cyan]Waiting for {plan.backend} backend on {upstream}...[/cyan]")
        _wait_for_backend(upstream, timeout_s=90.0)
        fastapi_app = create_app(
            plan=plan,
            profile=profile,
            upstream_url=upstream,
            backend_pid=proc.pid,
            web_search_enabled=web_search,
            optical_recall_enabled=optical_recall,
        )
        uvicorn.run(fastapi_app, host=host, port=port)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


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


@models_app.command("list")
def models_list(
    task: str | None = typer.Option(None, "--task", help="Filter by task."),
    tier: str | None = typer.Option(None, "--tier", help="Filter by quant tier (A, B, C)."),
    arch: str | None = typer.Option(
        None, "--arch", help="Filter by arch (ternary, dense, sparse_moe)."
    ),
    show_all: bool = typer.Option(False, "--all", help="Include incompatible models."),
    json_output: bool = typer.Option(False, "--json", help="Emit JSON output."),
    simulate_ram: float | None = typer.Option(None, "--simulate-ram"),
    simulate_storage: str | None = typer.Option(None, "--simulate-storage"),
    simulate_channels: int | None = typer.Option(None, "--simulate-channels"),
    simulate_simd: str | None = typer.Option(None, "--simulate-simd"),
) -> None:
    """List deployable models ranked for this machine (or a simulated profile)."""
    profile = _resolve_profile(
        simulate_ram=simulate_ram,
        simulate_storage=simulate_storage,
        simulate_channels=simulate_channels,
        simulate_simd=simulate_simd,
    )
    budget = compute_memory_budget(profile)
    tier_enum = QuantTier(tier.strip().upper()) if tier else None
    arch_enum = ModelArch(arch.strip().lower()) if arch else None
    recs = recommend_models(
        profile, task=task, tier=tier_enum, arch=arch_enum, include_incompatible=show_all
    )
    if json_output:
        console.print_json(
            json.dumps(
                {
                    "hardware": profile.model_dump(mode="json"),
                    "memory_budget": budget.model_dump(mode="json"),
                    "estimate_note": "est_tok_s values are formula estimates, not measurements.",
                    "recommendations": [r.model_dump(mode="json") for r in recs],
                }
            )
        )
        return

    sim_note = " (SIMULATED)" if profile.is_simulated else ""
    console.print(
        f"[bold cyan]Host:[/bold cyan] {profile.total_ram_gb:.1f} GB RAM "
        f"(tier={profile.ram_tier.value}, budget={budget.total_model_budget_gb:.2f} GB) | "
        f"~{profile.est_bandwidth_gbps:.1f} GB/s | {profile.storage_class.value} | "
        f"{profile.simd.best_label()}{sim_note}"
    )
    table = Table(title="Deployable Models for Hardware Profile", show_lines=False, pad_edge=False)
    table.add_column("Status", no_wrap=True)
    table.add_column("Model ID", style="bold", no_wrap=True)
    table.add_column("Src", no_wrap=True)
    table.add_column("Disk", justify="right", no_wrap=True)
    table.add_column("RAM*", justify="right", no_wrap=True)
    table.add_column("Est tok/s**", justify="right", no_wrap=True)
    table.add_column("Backend")
    table.add_column("Ctx", justify="right", no_wrap=True)
    for rec in recs:
        m = rec.model
        src_label = (
            "HF" if (m.hf_repo and m.hf_filename) else ("local" if m.local_path else "manual")
        )
        table.add_row(
            _STATUS_STYLE[rec.status],
            m.id,
            src_label,
            f"{m.disk_gb:.2f}G",
            f"{m.active_ram_gb:.2f}G",
            f"{rec.est_tok_s:.1f}",
            rec.recommended_backend,
            str(rec.recommended_ctx),
        )
    console.print(table)
    console.print(
        "[dim]* Active RAM before KV cache. ** Formula estimate (bandwidth / active size), "
        "not a measured benchmark.[/dim]"
    )


@models_app.command("info")
def models_info(
    model_id: str,
    simulate_ram: float | None = typer.Option(None, "--simulate-ram"),
    simulate_storage: str | None = typer.Option(None, "--simulate-storage"),
    simulate_channels: int | None = typer.Option(None, "--simulate-channels"),
) -> None:
    """Show detailed specs and deployment recommendation for a model."""
    spec = find_model(model_id)
    if spec is None:
        console.print(f"[red]Model '{model_id}' not found in catalog.[/red]")
        raise typer.Exit(code=1)

    profile = _resolve_profile(
        simulate_ram=simulate_ram,
        simulate_storage=simulate_storage,
        simulate_channels=simulate_channels,
    )
    budget = compute_memory_budget(profile)
    rec = evaluate_model(spec, profile, budget)
    plan = create_deployment_plan(spec, profile, budget)

    body = Table(show_header=False, box=None, padding=(0, 2))
    body.add_column("Field", style="bold cyan")
    body.add_column("Value")
    body.add_row("Model", f"{spec.name} ({spec.id})")
    body.add_row("Status", _STATUS_STYLE[rec.status])
    body.add_row("Architecture", f"{spec.arch.value} / Tier {spec.quant_tier.value}")
    body.add_row("Format", spec.quant_format)
    body.add_row("Parameters", f"{spec.total_params_b}B total / {spec.active_params_b}B active")
    body.add_row(
        "Footprint", f"{spec.disk_gb:.2f} GB disk / {spec.active_ram_gb:.2f} GB active RAM"
    )
    body.add_row("Formula Est. Speed", f"~{rec.est_tok_s:.1f} tok/s (not measured)")
    body.add_row("Recommended Backend", f"{plan.backend} (offload={plan.offload_mode})")
    body.add_row("Context / KV", f"{plan.ctx_tokens} tokens / {plan.kv_quant}")
    body.add_row(
        "Source",
        f"{spec.hf_repo} :: {spec.hf_filename}" if spec.hf_repo else "manual/local",
    )
    body.add_row("Notes", spec.notes or "-")
    body.add_row("Planned Command", " ".join(plan.command))
    console.print(Panel(body, title=spec.id, border_style="cyan"))
    for reason in rec.reasons:
        console.print(f"[green]NOTE:[/green] {reason}")
    for warn in plan.warnings:
        console.print(f"[yellow]WARN:[/yellow] {warn}")


@models_app.command("add")
def models_add(
    model_id: str,
    name: str = typer.Option(..., "--name"),
    path: str = typer.Option(..., "--path"),
    disk_gb: float = typer.Option(..., "--disk-gb"),
    active_ram_gb: float = typer.Option(..., "--active-ram-gb"),
    params: float = typer.Option(..., "--params"),
    active_params: float | None = typer.Option(None, "--active-params"),
    arch: str = typer.Option(ModelArch.DENSE.value, "--arch"),
    quant_format: str = typer.Option("Q4_K_M", "--quant"),
    backend: str = typer.Option("ik_llama", "--backend"),
    tasks: str = typer.Option("chat", "--tasks"),
) -> None:
    """Register a custom local GGUF model in ~/.nadia/custom_models.yaml."""
    min_tier = (
        RamTier.TIER_4GB
        if active_ram_gb <= 2.5
        else (RamTier.TIER_8GB if active_ram_gb <= 5.0 else RamTier.TIER_12_16GB)
    )
    arch_enum = ModelArch(arch.strip().lower())
    spec = ModelSpec(
        id=model_id,
        name=name,
        arch=arch_enum,
        quant_tier=QuantTier.A if arch_enum == ModelArch.TERNARY else QuantTier.B,
        quant_format=quant_format,
        min_tier=min_tier,
        disk_gb=disk_gb,
        active_ram_gb=active_ram_gb,
        total_params_b=params,
        active_params_b=active_params if active_params is not None else params,
        preferred_backend=backend,
        fallback_backends=["beebit"],
        requires_mmap=True,
        requires_moe_streaming=(arch_enum == ModelArch.SPARSE_MOE),
        local_path=path,
        tasks=[t.strip() for t in tasks.split(",") if t.strip()],
        notes="User-registered custom GGUF model.",
    )
    stored, warnings = add_custom_model(spec)
    console.print(f"[green]Registered custom model:[/green] {stored.id} -> {stored.local_path}")
    for warn in warnings:
        console.print(f"[yellow]WARN:[/yellow] {warn}")


@sidecars_app.command("list")
def sidecars_list(
    kind: str | None = typer.Option(None, "--kind"),
    show_all: bool = typer.Option(False, "--all"),
    json_output: bool = typer.Option(False, "--json"),
    simulate_ram: float | None = typer.Option(None, "--simulate-ram"),
    simulate_storage: str | None = typer.Option(None, "--simulate-storage"),
    simulate_channels: int | None = typer.Option(None, "--simulate-channels"),
) -> None:
    """List hardware-matched OCR and Voice (VAD/STT/TTS) sidecars."""
    profile = _resolve_profile(
        simulate_ram=simulate_ram,
        simulate_storage=simulate_storage,
        simulate_channels=simulate_channels,
    )
    kind_enum = SidecarKind(kind.strip().lower()) if kind else None
    recs = recommend_sidecars(profile, kind=kind_enum, include_incompatible=show_all)
    if json_output:
        console.print_json(
            json.dumps(
                {
                    "hardware": profile.model_dump(mode="json"),
                    "sidecars": [r.model_dump(mode="json") for r in recs],
                }
            )
        )
        return

    sim_note = " (SIMULATED)" if profile.is_simulated else ""
    console.print(
        f"[bold cyan]Host:[/bold cyan] {profile.total_ram_gb:.1f} GB RAM "
        f"(tier={profile.ram_tier.value}){sim_note}"
    )
    table = Table(title="Multimodal Sidecars (OCR & Voice)", show_lines=False, pad_edge=False)
    table.add_column("Status", no_wrap=True)
    table.add_column("Sidecar ID", style="bold", no_wrap=True)
    table.add_column("Kind", no_wrap=True)
    table.add_column("Disk", justify="right", no_wrap=True)
    table.add_column("RAM", justify="right", no_wrap=True)
    table.add_column("Policy")
    table.add_column("Runtime")
    for rec in recs:
        sc = rec.sidecar
        disk_label = f"{sc.disk_gb * 1024:.0f}M" if sc.disk_gb < 1.0 else f"{sc.disk_gb:.2f}G"
        ram_label = f"{sc.ram_gb * 1024:.0f}M" if sc.ram_gb < 1.0 else f"{sc.ram_gb:.2f}G"
        table.add_row(
            _STATUS_STYLE[rec.status], sc.id, sc.kind.value,
            disk_label, ram_label, rec.execution_policy, sc.runtime,
        )
    console.print(table)


@sidecars_app.command("stack")
def sidecars_stack(
    task: str | None = typer.Option(None, "--task"),
    json_output: bool = typer.Option(False, "--json"),
    simulate_ram: float | None = typer.Option(None, "--simulate-ram"),
    simulate_storage: str | None = typer.Option(None, "--simulate-storage"),
    simulate_channels: int | None = typer.Option(None, "--simulate-channels"),
) -> None:
    """Recommend a complete 6-layer local stack (LLM + OCR + VAD + STT + TTS)."""
    profile = _resolve_profile(
        simulate_ram=simulate_ram,
        simulate_storage=simulate_storage,
        simulate_channels=simulate_channels,
    )
    stack = recommend_full_stack(profile, task=task)
    if json_output:
        console.print_json(json.dumps(stack.model_dump(mode="json")))
        return

    body = Table(show_header=False, box=None, padding=(0, 2))
    body.add_column("Layer", style="bold cyan")
    body.add_column("Selection")
    body.add_row(
        "LLM Core",
        f"{stack.llm.model.id} (~{stack.llm.est_tok_s:.1f} tok/s est)" if stack.llm else "none",
    )
    body.add_row(
        "OCR Recall (L5)",
        f"{stack.ocr.sidecar.id} ({stack.ocr.execution_policy})" if stack.ocr else "none",
    )
    body.add_row(
        "VAD (L6)",
        f"{stack.vad.sidecar.id} ({stack.vad.execution_policy})" if stack.vad else "none",
    )
    body.add_row(
        "STT (L6)",
        f"{stack.stt.sidecar.id} ({stack.stt.execution_policy})" if stack.stt else "none",
    )
    body.add_row(
        "TTS (L6)",
        f"{stack.tts.sidecar.id} ({stack.tts.execution_policy})" if stack.tts else "none",
    )
    body.add_row("Total Disk", f"{stack.total_disk_gb:.2f} GB")
    body.add_row(
        "Steady-State RAM",
        f"{stack.steady_state_ram_gb:.2f} GB / {stack.budget_gb:.2f} GB",
    )
    body.add_row("Peak Transient RAM", f"{stack.peak_transient_ram_gb:.2f} GB (with STT/OCR)")
    fit_label = "[green]YES[/green]" if stack.fits_steady_state_budget else "[yellow]TIGHT[/yellow]"
    body.add_row("Fits Steady Budget", fit_label)

    title = f"N.A.D.I.A. Recommended 6-Layer Stack ({stack.ram_tier.value})"
    if profile.is_simulated:
        title += " (SIMULATED)"
    console.print(Panel(body, title=title, border_style="cyan"))
    for warn in stack.warnings:
        console.print(f"[yellow]WARN:[/yellow] {warn}")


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
    web_search: bool = typer.Option(False, "--web-search", help="Enable web search by default."),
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
    draft_model: str | None = typer.Option(
        None, "--draft-model", help="Draft model ID for --spec-type draft-simple."
    ),
    draft_max: int = typer.Option(8, "--draft-max", help="Max draft tokens per step."),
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
        optical_recall=optical_recall,
        threads=threads,
        gpu_layers=gpu_layers,
        repack=repack,
        spec_type=spec_type,
        draft_model=draft_model,
        draft_max=draft_max,
        kv_quant=kv_quant,
    )


@sessions_app.command("list")
def sessions_list() -> None:
    """List saved compressed KV-cache sessions."""
    kv_dir = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "kv_sessions"
    store = KvSessionStore(kv_dir)
    sessions = store.list_sessions()
    if not sessions:
        console.print("[dim]No saved KV-cache sessions yet.[/dim]")
        return
    table = Table(title="N.A.D.I.A. Saved KV Sessions (.nkv)")
    table.add_column("Session ID", style="bold cyan", no_wrap=True)
    table.add_column("Method")
    table.add_column("Raw (MiB)", justify="right")
    table.add_column("Compressed (MiB)", justify="right")
    table.add_column("Ratio", justify="right")
    for s in sessions:
        table.add_row(
            s.session_id,
            s.method,
            f"{s.raw_bytes / (1024**2):.2f}",
            f"{s.compressed_bytes / (1024**2):.2f}",
            f"{s.compression_ratio:.2f}x",
        )
    console.print(table)


@sessions_app.command("delete")
def sessions_delete(session_id: str) -> None:
    """Delete a saved compressed KV-cache session (.nkv)."""
    kv_dir = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "kv_sessions"
    store = KvSessionStore(kv_dir)
    if not store.delete_session(session_id):
        console.print(f"[red]Saved KV session not found:[/red] {session_id}")
        raise typer.Exit(code=1)
    console.print(f"[green]Deleted saved KV session:[/green] {session_id}")


@app.command()
def setup(
    model: str = typer.Option("auto", "--model", help="Model ID or 'auto' to pick best fit."),
    gpu_backend: str = typer.Option(
        "auto", "--gpu-backend", help="Prebuilt llama.cpp variant: auto|cpu|opencl-adreno|vulkan."
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show plan without downloading."),
) -> None:
    """Zero-config setup: probe host, install optimal runtime, download best model & audit OS."""
    profile = probe_hardware()
    budget = compute_memory_budget(profile)
    manager = BackendManager()

    has_npu = any(a.kind == AcceleratorKind.SNAPDRAGON_NPU for a in profile.accelerators)
    has_igpu = any(a.kind == AcceleratorKind.VULKAN_IGPU for a in profile.accelerators)
    qnn_ready = False
    if has_npu:
        try:
            qnn_ready = bool(verify_qnn_htp_ep().get("htp_ready"))
        except Exception:
            qnn_ready = False

    if model.strip().lower() == "auto":
        recs = recommend_models(profile, include_incompatible=False)
        candidates = [
            r.model
            for r in recs
            if r.model.hf_repo
            and r.model.id != "llama-3.2-3b-qnn"
            and r.status in {CompatibilityStatus.OPTIMAL, CompatibilityStatus.COMPATIBLE}
        ]
        # Prefer verified QNN NPU model when HTP is live, else best dense Q4 GGUF fitting RAM.
        if qnn_ready:
            chosen = next((m for m in candidates if m.preferred_backend == "qnn"), None)
        else:
            chosen = None
        if chosen is None:
            chosen = next(
                (m for m in candidates if m.preferred_backend == "ik_llama"),
                candidates[0] if candidates else None,
            )
        if chosen is None:
            # Extreme low free-RAM fallback: pick the smallest downloadable model and warn.
            all_recs = recommend_models(profile, include_incompatible=True)
            downloadable = [
                r.model
                for r in all_recs
                if r.model.hf_repo and r.model.id != "llama-3.2-3b-qnn"
            ]
            chosen = min(downloadable, key=lambda m: m.active_ram_gb) if downloadable else None
    else:
        chosen = find_model(model)

    if chosen is None:
        console.print("[red]No compatible downloadable model found for this host.[/red]")
        raise typer.Exit(code=1)

    chosen_gpu = gpu_backend.strip().lower()
    if chosen_gpu == "auto":
        if profile.os_name == "windows" and profile.arch.lower() in {"arm64", "aarch64"}:
            chosen_gpu = "opencl-adreno" if has_igpu else "cpu"
        else:
            chosen_gpu = "cpu"

    actions: list[str] = []
    if chosen.preferred_backend == "qnn" and qnn_ready:
        actions.append("Runtime: Qualcomm Hexagon NPU (QNN HTP) already ready.")
    else:
        need_gpu = chosen_gpu != "cpu"
        if manager.resolve_binary("ik_llama", mode="serve", prefer_gpu=need_gpu) is None:
            if dry_run:
                actions.append(
                    f"Would install prebuilt llama.cpp (gpu_variant={chosen_gpu})."
                )
            else:
                info = manager.install_prebuilt_llama_cpp(profile, gpu_variant=chosen_gpu)
                actions.append(f"Installed llama.cpp {info['tag']} ({info['asset']}).")
        else:
            actions.append(f"Runtime: ik_llama ({chosen_gpu}) already installed.")

    model_path = ensure_model_downloaded(chosen, dry_run=dry_run)
    actions.append(f"Model: {chosen.id} -> {model_path}")

    report = audit_os_tuning(profile)
    warns = [i.name for i in report.items if i.status == "warn"]
    if warns:
        actions.append(f"OS tuning warnings: {', '.join(warns)} (run 'nadia tune --check').")

    console.print(
        Panel(
            f"[bold]Host:[/bold] {profile.os_name}/{profile.arch} | "
            f"{profile.total_ram_gb:.1f} GB RAM ({profile.available_ram_gb:.1f} GB free) | "
            f"budget={budget.total_model_budget_gb:.2f} GB\n"
            f"[bold]Selected Model:[/bold] {chosen.name} ({chosen.id})\n"
            f"[bold]Backend:[/bold] {chosen.preferred_backend} "
            f"(qnn_ready={qnn_ready}, gpu_variant={chosen_gpu})\n"
            + "\n".join(f"- {a}" for a in actions)
            + f"\n\n[bold green]Next steps:[/bold green]\n"
            f"  nadia run {chosen.id} --prompt \"Hello!\"\n"
            f"  nadia serve {chosen.id} --web-search --optical-recall",
            title="N.A.D.I.A. Zero-Config Setup" + (" (DRY RUN)" if dry_run else ""),
            border_style="green",
        )
    )


@app.command()
def tune(
    check: bool = typer.Option(True, "--check"),
    apply: bool = typer.Option(False, "--apply"),
) -> None:
    """Audit or apply OS-level memory governance settings."""
    profile = probe_hardware()
    if check:
        report = audit_os_tuning(profile)
        table = Table(title=f"N.A.D.I.A. OS Tuning Audit ({report.os_name})")
        table.add_column("Check", style="bold")
        table.add_column("Status")
        table.add_column("Current")
        table.add_column("Recommended")
        table.add_column("Action")
        for item in report.items:
            style = {"ok": "[green]OK[/green]", "warn": "[yellow]WARN[/yellow]"}.get(
                item.status, "[cyan]INFO[/cyan]"
            )
            table.add_row(item.name, style, item.current, item.recommended, item.action or "-")
        console.print(table)
    if apply:
        if profile.os_name != "linux":
            console.print("[yellow]Automated --apply is currently Linux-only.[/yellow]")
            return
        for line in apply_linux_tuning(dry_run=False):
            console.print(line)


@backend_app.command("list")
def backend_list() -> None:
    """List supported native backend adapters and local availability."""
    manager = BackendManager()
    table = Table(title="N.A.D.I.A. Native Backends")
    table.add_column("Name", style="bold cyan", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Server Binary")
    table.add_column("CLI Binary")
    table.add_column("Upstream Repo")
    for st in manager.status_all():
        badge = "[green]READY[/green]" if st.available else "[yellow]MISSING[/yellow]"
        table.add_row(
            st.name,
            badge,
            st.server_binary_path or "-",
            st.cli_binary_path or "-",
            st.upstream_repo,
        )
    console.print(table)


@backend_app.command("register")
def backend_register(name: str, binary_path: Path) -> None:
    """Register an existing local backend binary path or directory."""
    manager = BackendManager()
    try:
        st = manager.register_binary(name, str(binary_path))
    except (KeyError, FileNotFoundError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    console.print(
        f"[green]Registered {st.name}:[/green] "
        f"server={st.server_binary_path} cli={st.cli_binary_path}"
    )


@backend_app.command("install")
def backend_install(
    name: str,
    prebuilt: bool = typer.Option(
        True, "--prebuilt/--from-source", help="Install prebuilt release when supported."
    ),
    prefer_vulkan: bool = typer.Option(False, "--vulkan", help="Prefer Vulkan build if available."),
    gpu_backend: str = typer.Option(
        "cpu", "--gpu-backend", help="Prebuilt variant: cpu|vulkan|opencl-adreno."
    ),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Install a native backend via prebuilt release or source compilation."""
    manager = BackendManager()
    profile = probe_hardware()
    try:
        if prebuilt and name.strip().lower() == "ik_llama":
            info = manager.install_prebuilt_llama_cpp(
                profile,
                prefer_vulkan=prefer_vulkan,
                gpu_variant=gpu_backend,
                dry_run=dry_run,
            )
            console.print(f"[green]llama.cpp {info['tag']} ({info['asset']})[/green]")
            for k, v in info.items():
                if k not in {"tag", "asset"}:
                    console.print(f"  {k}: {v}")
            return
        cmds = manager.install_from_source(name, profile, dry_run=dry_run)
    except (KeyError, RuntimeError, httpx.HTTPError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    for cmd in cmds:
        console.print(f"[cyan]>[/cyan] {cmd}")


@app.command()
def bench(
    model_id: str,
    url: str = typer.Option("http://127.0.0.1:8080", "--url"),
    duration_min: float = typer.Option(0.0, "--duration-min"),
    max_tokens: int = typer.Option(64, "--max-tokens"),
) -> None:
    """Run falsifiability gate benchmark against a live N.A.D.I.A. server."""
    profile = probe_hardware()
    budget = compute_memory_budget(profile)
    result = run_server_benchmark(
        base_url=url,
        model_id=model_id,
        budget_gb=budget.total_model_budget_gb,
        duration_min=duration_min,
        max_tokens=max_tokens,
    )
    badge = "[bold green]PASS[/bold green]" if result.overall_pass else "[bold red]FAIL[/bold red]"
    console.print(
        Panel(
            f"[bold]Overall:[/bold] {badge}\n"
            f"[bold]Throughput:[/bold] {result.tok_per_sec:.2f} tok/s "
            f"(floor >= 6.0 -> {'PASS' if result.passed_speed_floor else 'FAIL'})\n"
            f"[bold]Peak RSS ({result.rss_source}):[/bold] {result.peak_rss_gb:.2f} GB "
            f"(budget <= {result.budget_gb:.2f} GB -> "
            f"{'PASS' if result.passed_memory_budget else 'FAIL'})\n"
            f"[bold]Swap Delta:[/bold] {result.swap_delta_mb:.1f} MB "
            f"(zero-swap gate -> {'PASS' if result.passed_zero_swap else 'FAIL'})\n"
            f"[bold]Iterations:[/bold] {result.iterations}",
            title=f"Benchmark Scorecard: {model_id}",
            border_style="green" if result.overall_pass else "red",
        )
    )
    for note in result.notes:
        console.print(f"[yellow]NOTE:[/yellow] {note}")
    if not result.overall_pass:
        raise typer.Exit(code=1)


@app.command()
def quality(
    model_id: str,
    url: str = typer.Option("http://127.0.0.1:8080", "--url"),
    min_pass_rate: float = typer.Option(0.65, "--min-pass-rate"),
    max_tokens: int = typer.Option(256, "--max-tokens"),
    config_label: str = typer.Option("default", "--label"),
    json_out: str | None = typer.Option(None, "--json-out"),
) -> None:
    """Run the 12-prompt, 7-category quality & loop-detection suite against a live server."""
    result = run_quality_suite(
        base_url=url,
        model_id=model_id,
        max_tokens=max_tokens,
        min_pass_rate=min_pass_rate,
        config_label=config_label,
    )
    table = Table(title=f"Quality Suite: {model_id} ({config_label})")
    table.add_column("ID", style="bold")
    table.add_column("Category")
    table.add_column("Status")
    table.add_column("tok/s", justify="right")
    table.add_column("Detail")
    for item in result.items:
        if item.degenerate_loop:
            badge = "[bold red]LOOP[/bold red]"
        elif item.passed:
            badge = "[green]PASS[/green]"
        else:
            badge = "[yellow]FAIL[/yellow]"
        table.add_row(item.id, item.category, badge, f"{item.tg_tok_s:.1f}", item.detail)
    console.print(table)

    overall = "[bold green]PASS[/bold green]" if result.passed else "[bold red]FAIL[/bold red]"
    tg_txt = f"{result.tg_tok_s_median:.2f} tok/s" if result.tg_tok_s_median else "n/a"
    rss_txt = f"{result.rss_gib:.3f} GiB" if result.rss_gib is not None else "n/a"
    console.print(
        Panel(
            f"[bold]Overall:[/bold] {overall}\n"
            f"[bold]Score:[/bold] {result.score}/{result.total} ({result.pass_rate * 100:.1f}%)\n"
            f"[bold]Degenerate Loops:[/bold] {result.degenerate_count}\n"
            f"[bold]Median Speed / RSS:[/bold] {tg_txt} / {rss_txt}",
            title=f"Quality Scorecard: {model_id}",
            border_style="green" if result.passed else "red",
        )
    )
    if json_out is not None:
        out_path = Path(json_out)
        save_quality_report(result, out_path)
        console.print(f"[dim]Saved JSON report to {out_path}[/dim]")
    if not result.passed:
        raise typer.Exit(code=1)


def _maybe_play_wav(wav_path: Path) -> None:
    try:
        import winsound

        winsound.PlaySound(str(wav_path), winsound.SND_FILENAME)
    except Exception:
        console.print(f"[dim]Audio saved to {wav_path} (playback unavailable on this host).[/dim]")


@vision_app.command("archive")
def vision_archive(
    session: str = typer.Option("default", "--session"),
    turns: str = typer.Option(..., "--turns", help="Text or conversation turns to render to PNG."),
    turn_range: str = typer.Option("0-0", "--turn-range"),
    summary: str = typer.Option("", "--summary"),
    tag: list[str] | None = typer.Option(None, "--tag"),  # noqa: B008
) -> None:
    """Render conversation turns into compact grayscale PNG page(s) and index them."""
    idx = OpticalMemoryIndex()
    pages = archive_conversation_turns(
        idx,
        session_id=session,
        turns=turns,
        turn_range=turn_range,
        tags=list(tag or []),
        summary=summary,
    )
    for p in pages:
        console.print(f"[green]Archived[/green] {p.page_id} -> {p.image_path}")


@vision_app.command("ocr")
def vision_ocr(
    page_id: str | None = typer.Option(None, "--page-id"),
    image_path: str | None = typer.Option(None, "--image"),
    engine: str = typer.Option("auto", "--engine"),
) -> None:
    """Extract text from an archived PNG using a transient zero-residency OCR subprocess."""
    idx = OpticalMemoryIndex()
    target = Path(image_path) if image_path else None
    pid = page_id or "ad-hoc"
    if target is None and page_id:
        matches = [p for p in idx.list_pages() if p.page_id == page_id]
        if not matches:
            console.print(f"[red]Page not found:[/red] {page_id}")
            raise typer.Exit(code=1)
        target = Path(matches[0].image_path)
    if target is None:
        console.print("[red]Specify --page-id or --image.[/red]")
        raise typer.Exit(code=1)

    worker = SubprocessOcrWorker(engine=engine)
    rec = worker.extract_text(target, pid)
    gate = evaluate_optical_recall_gate(
        worker.last_engine or engine, rec.transient_ram_mb, worker.last_leaked_ram_mb
    )
    console.print(
        Panel(rec.extracted_text, title=f"OCR [{worker.last_engine}] {pid}", border_style="cyan")
    )
    console.print(
        f"[dim]Transient RAM: {rec.transient_ram_mb:.1f} MB | "
        f"Leaked: {worker.last_leaked_ram_mb:.1f} MB | "
        f"Elapsed: {worker.last_elapsed_ms:.1f} ms | "
        f"Gate 5: {'PASS' if gate.overall_pass else 'FAIL'}[/dim]"
    )


@vision_app.command("recall")
def vision_recall(
    query: str,
    run_ocr: bool = typer.Option(False, "--run-ocr"),
    limit: int = typer.Option(3, "--limit"),
    engine: str = typer.Option("auto", "--engine"),
) -> None:
    """Search archived pages, optionally invoking transient OCR on matched PNGs."""
    idx = OpticalMemoryIndex()
    worker = SubprocessOcrWorker(engine=engine) if run_ocr else None
    pairs = idx.recall_with_ocr(query, worker=worker, limit=limit)
    if not pairs:
        console.print("[yellow]No archived pages matched.[/yellow]")
        return
    for page, rec in pairs:
        body = rec.extracted_text if rec is not None else (page.summary or "(no summary)")
        console.print(
            Panel(body, title=f"{page.page_id} ({page.image_path})", border_style="green")
        )


@voice_app.command("setup")
def voice_setup(
    stt: str = typer.Option("moonshine-tiny", "--stt", help="moonshine-tiny or whisper-tiny"),
) -> None:
    """Download compact ONNX voice sidecars (Silero VAD, STT, Piper TTS) into ~/.nadia/sidecars."""
    mgr = VoiceSidecarManager()
    console.print("[cyan]Downloading voice sidecars (silero-vad, STT, piper-lessac)...[/cyan]")
    paths = mgr.ensure_default_stack(stt=stt)
    for role, path in paths.items():
        console.print(f"  [green]{role}[/green]: {path}")


@voice_app.command("transcribe")
def voice_transcribe(
    wav_path: str,
    engine: str = typer.Option("moonshine", "--engine"),
) -> None:
    """Run Silero VAD + transient STT subprocess on a WAV file."""
    mgr = VoiceSidecarManager()
    stt_dir = mgr.resolve_stt_dir(engine)
    if stt_dir is None:
        console.print("[red]STT sidecar missing. Run 'nadia voice setup'.[/red]")
        raise typer.Exit(code=1)
    vad = SileroVadGatekeeper(model_path=mgr.resolve_vad_path())
    vad_info = vad.detect_speech_wav(Path(wav_path))
    if not vad_info["has_speech"]:
        console.print("[yellow]No speech detected (VAD gated).[/yellow]")
        return
    worker = SubprocessSttWorker(model_dir=stt_dir, engine=engine)
    text, metrics = worker.transcribe_with_metrics(Path(wav_path))
    console.print(Panel(text, title=f"Transcript [{engine}]", border_style="cyan"))
    console.print(
        f"[dim]RTF: {metrics['stt_rtf']} | Transient RAM: {metrics['transient_ram_mb']} MB | "
        f"Leaked: {metrics['leaked_ram_mb']} MB[/dim]"
    )


@voice_app.command("speak")
def voice_speak(
    text: str,
    out: str = typer.Option("nadia_speech.wav", "--out"),
    play: bool = typer.Option(False, "--play"),
) -> None:
    """Synthesize speech locally using Piper VITS ONNX."""
    mgr = VoiceSidecarManager()
    tts_dir = mgr.resolve_tts_dir()
    if tts_dir is None:
        console.print("[red]TTS sidecar missing. Run 'nadia voice setup'.[/red]")
        raise typer.Exit(code=1)
    tts = PiperOnnxTts(model_dir=tts_dir)
    path, synth_ms, audio_s, rtf = tts.synthesize_with_metrics(text, Path(out))
    console.print(
        f"[green]Saved[/green] {path} ({audio_s:.2f}s audio, {synth_ms:.0f} ms, RTF={rtf})"
    )
    if play:
        _maybe_play_wav(path)


@voice_app.command("turn")
def voice_turn(
    wav_path: str,
    url: str = typer.Option("http://127.0.0.1:8080", "--url"),
    out: str = typer.Option("nadia_reply.wav", "--out"),
    engine: str = typer.Option("moonshine", "--engine"),
    play: bool = typer.Option(False, "--play"),
) -> None:
    """Run one full Voice-to-Voice turn: VAD -> transient STT -> LLM stream -> streaming TTS."""
    mgr = VoiceSidecarManager()
    stt_dir = mgr.resolve_stt_dir(engine)
    tts_dir = mgr.resolve_tts_dir()
    if stt_dir is None or tts_dir is None:
        console.print("[red]Voice sidecars missing. Run 'nadia voice setup'.[/red]")
        raise typer.Exit(code=1)
    profile = probe_hardware()
    budget = compute_memory_budget(profile)
    orch = LocalVoiceOrchestrator(
        vad=SileroVadGatekeeper(model_path=mgr.resolve_vad_path()),
        stt=SubprocessSttWorker(model_dir=stt_dir, engine=engine),
        tts=PiperOnnxTts(model_dir=tts_dir),
        llm_base_url=url,
        budget_gb=budget.total_model_budget_gb,
    )
    res = orch.run_turn_detailed(Path(wav_path), Path(out))
    if not res["speech_detected"]:
        console.print("[yellow]No speech detected (VAD gated).[/yellow]")
        return
    m = res["metrics"]
    console.print(Panel(f"You: {res['transcript']}\nAI: {res['reply']}", title="Voice Turn"))
    console.print(
        f"[dim]First audio: {m['first_audio_ms']} ms | STT RTF: {m['stt_rtf']} | "
        f"TTS RTF: {m['tts_rtf']} | Peak RAM: {m['peak_total_ram_gb']} GiB[/dim]"
    )
    if play and res["output_wav"]:
        _maybe_play_wav(Path(res["output_wav"]))


__all__ = ["app", "load_catalog"]

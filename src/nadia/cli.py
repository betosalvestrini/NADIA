"""Unified N.A.D.I.A. command-line interface."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from nadia import __version__
from nadia.backends.manager import BackendManager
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
from nadia.hardware.governor import (
    apply_linux_tuning,
    audit_os_tuning,
    compute_memory_budget,
)
from nadia.hardware.models import HardwareProfile, RamTier, StorageClass
from nadia.hardware.probe import probe_hardware, simulate_profile
from nadia.server.app import create_app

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

app.add_typer(models_app, name="models")
app.add_typer(sidecars_app, name="sidecars")
app.add_typer(backend_app, name="backend")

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
    title = "N.A.D.I.A. Hardware Profile"
    if profile.is_simulated:
        title += " (SIMULATED)"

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
        table.add_row(
            "Py Micro-Bench",
            f"{profile.measured_bandwidth_gbps:.2f} GB/s (Python sequential copy baseline)",
        )
    table.add_row(
        "Storage",
        f"{profile.storage_class.value} ({profile.free_disk_gb:.1f} GB free)",
    )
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


@app.command()
def version() -> None:
    """Print N.A.D.I.A. version."""
    console.print(f"nadia-ai {__version__}")


@app.command()
def probe(
    bench_bw: bool = typer.Option(
        False, "--bench-bw", help="Run a short sequential memory copy micro-benchmark."
    ),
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
    task: str | None = typer.Option(None, "--task", help="Filter by task (chat, coding, ...)."),
    tier: str | None = typer.Option(None, "--tier", help="Filter by quantization tier (A, B, C)."),
    arch: str | None = typer.Option(
        None, "--arch", help="Filter by architecture (ternary, dense, sparse_moe)."
    ),
    show_all: bool = typer.Option(False, "--all", help="Include incompatible models."),
    json_output: bool = typer.Option(False, "--json", help="Emit JSON output."),
    simulate_ram: float | None = typer.Option(
        None, "--simulate-ram", help="Simulate host total RAM in GB (e.g. 4, 8, 16)."
    ),
    simulate_storage: str | None = typer.Option(
        None, "--simulate-storage", help="Simulate storage class (nvme, sata_ssd, hdd)."
    ),
    simulate_channels: int | None = typer.Option(
        None, "--simulate-channels", help="Simulate RAM channel count (1 or 2)."
    ),
    simulate_simd: str | None = typer.Option(
        None, "--simulate-simd", help="Simulate SIMD level (avx512, avx2, neon)."
    ),
) -> None:
    """List deployable models ranked for this machine (or a simulated hardware profile)."""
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
        profile,
        task=task,
        tier=tier_enum,
        arch=arch_enum,
        include_incompatible=show_all,
    )

    if json_output:
        console.print_json(
            json.dumps(
                {
                    "hardware": profile.model_dump(mode="json"),
                    "memory_budget": budget.model_dump(mode="json"),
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
    table.add_column("Arch")
    table.add_column("Tier", justify="center")
    table.add_column("Disk", justify="right", no_wrap=True)
    table.add_column("RAM*", justify="right", no_wrap=True)
    table.add_column("tok/s", justify="right", no_wrap=True)
    table.add_column("Backend")
    table.add_column("Dev")
    table.add_column("Ctx", justify="right", no_wrap=True)

    for rec in recs:
        m = rec.model
        table.add_row(
            _STATUS_STYLE[rec.status],
            m.id,
            m.arch.value,
            m.quant_tier.value,
            f"{m.disk_gb:.2f}G",
            f"{m.active_ram_gb:.2f}G",
            f"{rec.est_tok_s:.1f}",
            rec.recommended_backend,
            rec.recommended_offload,
            str(rec.recommended_ctx),
        )

    console.print(table)
    console.print("[dim]* RAM column shows estimated active working set before KV cache.[/dim]")
    if not recs:
        console.print("[yellow]No models match the current filter. Try --all.[/yellow]")


@models_app.command("info")
def models_info(
    model_id: str,
    simulate_ram: float | None = typer.Option(
        None, "--simulate-ram", help="Simulate host total RAM in GB."
    ),
    simulate_storage: str | None = typer.Option(
        None, "--simulate-storage", help="Simulate storage class (nvme, sata_ssd, hdd)."
    ),
    simulate_channels: int | None = typer.Option(
        None, "--simulate-channels", help="Simulate RAM channel count (1 or 2)."
    ),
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
    body.add_row("Estimated Speed", f"~{rec.est_tok_s:.1f} tok/s")
    body.add_row("Recommended Backend", f"{plan.backend} (offload={plan.offload_mode})")
    body.add_row("Context / KV", f"{plan.ctx_tokens} tokens / {plan.kv_quant}")
    body.add_row("Tasks", ", ".join(spec.tasks) or "-")
    if spec.hf_repo:
        body.add_row("Hugging Face", f"{spec.hf_repo} :: {spec.hf_filename}")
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
    name: str = typer.Option(..., "--name", help="Human-readable display name."),
    path: str = typer.Option(..., "--path", help="Local GGUF file path."),
    disk_gb: float = typer.Option(..., "--disk-gb", help="Model file size on disk in GB."),
    active_ram_gb: float = typer.Option(
        ..., "--active-ram-gb", help="Estimated active RAM footprint in GB."
    ),
    params: float = typer.Option(..., "--params", help="Total parameters (billions)."),
    active_params: float | None = typer.Option(
        None, "--active-params", help="Active parameters per token (for MoE)."
    ),
    arch: str = typer.Option(
        ModelArch.DENSE.value,
        "--arch",
        help="Model architecture (ternary, dense, sparse_moe).",
    ),
    quant_format: str = typer.Option("Q4_K_M", "--quant", help="Quantization label."),
    backend: str = typer.Option("ik_llama", "--backend", help="Preferred backend."),
    tasks: str = typer.Option("chat", "--tasks", help="Comma-separated task labels."),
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
    kind: str | None = typer.Option(
        None, "--kind", help="Filter by kind (ocr, vad, stt, tts, voice_suite)."
    ),
    show_all: bool = typer.Option(False, "--all", help="Include incompatible sidecars."),
    json_output: bool = typer.Option(False, "--json", help="Emit JSON output."),
    simulate_ram: float | None = typer.Option(
        None, "--simulate-ram", help="Simulate host total RAM in GB (e.g. 4, 8, 16)."
    ),
    simulate_storage: str | None = typer.Option(
        None, "--simulate-storage", help="Simulate storage class (nvme, sata_ssd, hdd)."
    ),
    simulate_channels: int | None = typer.Option(
        None, "--simulate-channels", help="Simulate RAM channel count (1 or 2)."
    ),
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
            _STATUS_STYLE[rec.status],
            sc.id,
            sc.kind.value,
            disk_label,
            ram_label,
            rec.execution_policy,
            sc.runtime,
        )
    console.print(table)


@sidecars_app.command("stack")
def sidecars_stack(
    task: str | None = typer.Option(None, "--task", help="Optional LLM task filter."),
    json_output: bool = typer.Option(False, "--json", help="Emit JSON output."),
    simulate_ram: float | None = typer.Option(
        None, "--simulate-ram", help="Simulate host total RAM in GB (e.g. 4, 8, 16)."
    ),
    simulate_storage: str | None = typer.Option(
        None, "--simulate-storage", help="Simulate storage class (nvme, sata_ssd, hdd)."
    ),
    simulate_channels: int | None = typer.Option(
        None, "--simulate-channels", help="Simulate RAM channel count (1 or 2)."
    ),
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
        f"{stack.llm.model.id} (~{stack.llm.est_tok_s:.1f} tok/s)" if stack.llm else "none",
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
    backend: str = typer.Option("auto", "--backend", help="Backend override."),
    ctx: int | None = typer.Option(None, "--ctx", help="Context window cap."),
    offload: str = typer.Option("auto", "--offload", help="Offload mode: auto|cpu|igpu|npu."),
    no_think: bool = typer.Option(
        True, "--no-think/--think", help="Disable verbose reasoning traces in interactive mode."
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print plan without downloading or launching."
    ),
    serve_mode: bool = typer.Option(False, "--serve", help="Launch OpenAI-compatible server."),
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host for --serve."),
    port: int = typer.Option(8080, "--port", help="Bind port for --serve."),
    simulate_ram: float | None = typer.Option(
        None, "--simulate-ram", help="Simulate host total RAM in GB."
    ),
    simulate_storage: str | None = typer.Option(
        None, "--simulate-storage", help="Simulate storage class (nvme, sata_ssd, hdd)."
    ),
) -> None:
    """Resolve, download (optional), and plan/launch a model for this host."""
    spec = find_model(model_id)
    if spec is None:
        console.print(f"[red]Model '{model_id}' not found. Run 'nadia models list --all'.[/red]")
        raise typer.Exit(code=1)

    profile = _resolve_profile(simulate_ram=simulate_ram, simulate_storage=simulate_storage)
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
        host=host,
        port=port,
        mode="serve" if serve_mode else "chat",
        model_path=model_path,
    )

    console.print(
        Panel(
            f"[bold]Model:[/bold] {plan.model.name} ({plan.model.id})\n"
            f"[bold]Backend:[/bold] {plan.backend} ({plan.binary_path or 'not installed'})\n"
            f"[bold]Model Path:[/bold] {plan.model_path}\n"
            f"[bold]Context / KV:[/bold] {plan.ctx_tokens} / {plan.kv_quant}\n"
            f"[bold]Offload / mlock:[/bold] {plan.offload_mode} / {plan.allow_mlock}\n"
            f"[bold]Est RAM / Speed:[/bold] "
            f"{plan.est_ram_gb:.2f} GB / ~{plan.est_tok_s:.1f} tok/s\n"
            f"[bold]Env:[/bold] {plan.env}\n"
            f"[bold]Command:[/bold] {' '.join(plan.command)}",
            title="N.A.D.I.A. Deployment Plan" + (" (DRY RUN)" if dry_run else ""),
            border_style="green",
        )
    )
    for warn in plan.warnings:
        console.print(f"[yellow]WARN:[/yellow] {warn}")

    if dry_run:
        return

    if plan.binary_path is None:
        console.print(
            f"[red]Cannot launch:[/red] backend '{plan.backend}' binary is not installed."
        )
        raise typer.Exit(code=1)

    if serve_mode:
        serve(
            model_id=model_id,
            host=host,
            port=port,
            backend=backend,
            ctx=ctx,
            offload=offload,
            no_think=no_think,
            dry_run=False,
        )
        return

    env = dict(os.environ)
    env.update(plan.env)
    raise typer.Exit(code=subprocess.call(plan.command, env=env))


@app.command()
def run(
    model_id: str,
    backend: str = typer.Option("auto", "--backend", help="Backend override."),
    ctx: int | None = typer.Option(None, "--ctx", help="Context window cap."),
    no_think: bool = typer.Option(True, "--no-think/--think"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Launch an interactive local terminal chat session."""
    deploy(
        model_id=model_id,
        backend=backend,
        ctx=ctx,
        offload="auto",
        no_think=no_think,
        dry_run=dry_run,
        serve_mode=False,
    )


@app.command()
def serve(
    model_id: str,
    host: str = typer.Option("127.0.0.1", "--host", help="Gateway bind host."),
    port: int = typer.Option(8080, "--port", help="Gateway bind port."),
    backend_port: int = typer.Option(8081, "--backend-port", help="Internal backend port."),
    backend: str = typer.Option("auto", "--backend", help="Backend override."),
    ctx: int | None = typer.Option(None, "--ctx", help="Context window cap."),
    offload: str = typer.Option("auto", "--offload", help="Offload mode: auto|cpu|igpu|npu."),
    no_think: bool = typer.Option(True, "--no-think/--think"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Start the OpenAI-compatible N.A.D.I.A. gateway supervising a native backend."""
    spec = find_model(model_id)
    if spec is None:
        console.print(f"[red]Model '{model_id}' not found.[/red]")
        raise typer.Exit(code=1)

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
    )

    if dry_run:
        console.print(f"[green]Gateway:[/green] http://{host}:{port}")
        console.print(f"[green]Upstream backend cmd:[/green] {' '.join(plan.command)}")
        for warn in plan.warnings:
            console.print(f"[yellow]WARN:[/yellow] {warn}")
        return

    if plan.binary_path is None:
        console.print(
            f"[red]Backend '{plan.backend}' binary not found.[/red] "
            f"Install via 'nadia backend install {plan.backend}' or register a binary."
        )
        raise typer.Exit(code=1)

    env = dict(os.environ)
    env.update(plan.env)
    proc = subprocess.Popen(plan.command, env=env)
    try:
        time.sleep(0.5)
        fastapi_app = create_app(
            plan=plan,
            profile=profile,
            upstream_url=f"http://127.0.0.1:{backend_port}",
        )
        uvicorn.run(fastapi_app, host=host, port=port)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


@app.command()
def tune(
    check: bool = typer.Option(True, "--check", help="Audit OS memory/swap settings."),
    apply: bool = typer.Option(False, "--apply", help="Apply safe Linux tuning (requires root)."),
) -> None:
    """Audit or apply OS-level memory governance settings (swappiness/memlock/pagefile)."""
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
            console.print(
                "[yellow]Automated --apply is currently Linux-only. "
                "Follow the recommendations above on Windows.[/yellow]"
            )
            return
        results = apply_linux_tuning(dry_run=False)
        for line in results:
            console.print(line)


@backend_app.command("list")
def backend_list() -> None:
    """List supported native backend adapters and local availability."""
    manager = BackendManager()
    table = Table(title="N.A.D.I.A. Native Backends")
    table.add_column("Name", style="bold cyan")
    table.add_column("Status")
    table.add_column("Binary Path")
    table.add_column("Build Requires")
    table.add_column("Upstream Repo")
    for st in manager.status_all():
        badge = "[green]READY[/green]" if st.available else "[yellow]MISSING[/yellow]"
        table.add_row(
            st.name,
            badge,
            st.binary_path or "-",
            ", ".join(st.build_requires),
            st.upstream_repo,
        )
    console.print(table)


@backend_app.command("register")
def backend_register(name: str, binary_path: Path) -> None:
    """Register an existing local backend binary path."""
    manager = BackendManager()
    try:
        st = manager.register_binary(name, str(binary_path))
    except (KeyError, FileNotFoundError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]Registered {st.name}:[/green] {st.binary_path}")


@backend_app.command("install")
def backend_install(
    name: str,
    from_source: bool = typer.Option(
        True, "--from-source/--no-from-source", help="Compile natively with -DGGML_NATIVE=ON."
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print build commands only."),
) -> None:
    """Clone and compile a native backend tuned for this CPU's SIMD ISA."""
    if not from_source:
        console.print(
            "[yellow]Automated prebuilt download is not yet enabled. "
            "Use --from-source or 'nadia backend register <name> <path>'.[/yellow]"
        )
        raise typer.Exit(code=1)

    manager = BackendManager()
    profile = probe_hardware()
    try:
        cmds = manager.install_from_source(name, profile, dry_run=dry_run)
    except (KeyError, RuntimeError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    for cmd in cmds:
        console.print(f"[cyan]>[/cyan] {cmd}")


@app.command()
def bench(
    model_id: str,
    url: str = typer.Option("http://127.0.0.1:8080", "--url", help="Running N.A.D.I.A. URL."),
    duration_min: float = typer.Option(
        0.0, "--duration-min", help="Soak duration in minutes (e.g. 30 for thermal check)."
    ),
) -> None:
    """Run falsifiability gate benchmark against a live N.A.D.I.A. server."""
    profile = probe_hardware()
    budget = compute_memory_budget(profile)
    result = run_server_benchmark(
        base_url=url,
        model_id=model_id,
        budget_gb=budget.total_model_budget_gb,
        duration_min=duration_min,
    )
    badge = "[bold green]PASS[/bold green]" if result.overall_pass else "[bold red]FAIL[/bold red]"
    console.print(
        Panel(
            f"[bold]Overall:[/bold] {badge}\n"
            f"[bold]Throughput:[/bold] {result.tok_per_sec:.2f} tok/s "
            f"(floor >= 6.0 -> {'PASS' if result.passed_speed_floor else 'FAIL'})\n"
            f"[bold]Peak Delta RAM:[/bold] {result.peak_rss_gb:.2f} GB "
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


# Export load_catalog for convenience
__all__ = ["app", "load_catalog"]

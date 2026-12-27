"""CLI subcommand groups for model catalog and multimodal sidecars."""

from __future__ import annotations

import json

import typer
from nadia_profiler import (
    HardwareProfile,
    RamTier,
    StorageClass,
    compute_memory_budget,
    probe_hardware,
    simulate_profile,
)
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from nadia.catalog.recommender import (
    add_custom_model,
    evaluate_model,
    find_model,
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
from nadia.deploy.planner import create_deployment_plan

models_app = typer.Typer(
    help="List, inspect, and register deployable models.", no_args_is_help=True
)
sidecars_app = typer.Typer(
    help="List hardware-matched OCR and Voice (VAD/STT/TTS) sidecars.", no_args_is_help=True
)

console = Console()

STATUS_STYLE = {
    CompatibilityStatus.OPTIMAL: "[bold green][OPTIMAL][/bold green]",
    CompatibilityStatus.COMPATIBLE: "[green][COMPATIBLE][/green]",
    CompatibilityStatus.TIGHT: "[yellow][TIGHT][/yellow]",
    CompatibilityStatus.INCOMPATIBLE: "[red][INCOMPATIBLE][/red]",
}


def resolve_profile(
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
    profile = resolve_profile(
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
            STATUS_STYLE[rec.status],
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

    profile = resolve_profile(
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
    body.add_row("Status", STATUS_STYLE[rec.status])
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
    profile = resolve_profile(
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
            STATUS_STYLE[rec.status], sc.id, sc.kind.value,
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
    profile = resolve_profile(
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

"""Interactive initial setup wizard shared by `nadia setup --interactive` and scripts/."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import typer
from nadia_compute import BackendManager, verify_qnn_htp_ep
from nadia_profiler import (
    AcceleratorKind,
    HardwareProfile,
    compute_memory_budget,
    probe_hardware,
)
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from nadia.catalog.recommender import (
    compute_optimal_context,
    find_model,
    recommend_models,
)
from nadia.catalog.schema import CompatibilityStatus, ModelSpec
from nadia.deploy.downloader import ensure_model_downloaded, resolve_model_path
from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER
from nadia.ui.mascots import (
    BUILTIN_THEMES,
    discover_mascot_packs,
    load_ui_prefs,
    save_ui_prefs,
)

console = Console()

SKILL_PACKS: dict[str, dict[str, Any]] = {
    "core": {
        "label": "Core & Web",
        "desc": "Live web search, weather + 5-day forecast, calculator, date/time (HOT prompt).",
        "default": True,
        "tools": ["web_search", "get_weather", "calculate", "get_datetime"],
    },
    "calendar": {
        "label": "Calendar & Schedule",
        "desc": "Local, ICS, Google OAuth & CalDAV events, free slots, duplicate merging.",
        "default": True,
        "tools": [
            "list_calendar_events",
            "create_calendar_event",
            "update_calendar_event",
            "delete_calendar_event",
            "merge_calendar_events",
            "find_free_slots",
            "list_calendar_sources",
        ],
    },
    "productivity": {
        "label": "Productivity, Tasks & Recipes",
        "desc": "Notes, recipes, reminders, timers, checklists, briefing, timezone, bill split.",
        "default": True,
        "tools": [
            "save_note",
            "list_notes",
            "update_note",
            "delete_note",
            "set_reminder",
            "list_reminders",
            "update_reminder",
            "delete_reminder",
            "set_timer",
            "cancel_timer",
            "manage_checklist",
            "save_recipe",
            "morning_briefing",
            "convert_timezone",
            "split_bill",
            "random_pick",
        ],
    },
    "files_memory": {
        "label": "Files & Optical Memory",
        "desc": "Sandboxed Desktop/Documents/Downloads lookup, optical PNG recall, memory search.",
        "default": True,
        "tools": [
            "list_files",
            "read_text_file",
            "recall_archived_context",
            "search_personal_memory",
        ],
    },
    "system_web": {
        "label": "System, Knowledge & Setup Guides",
        "desc": "System status, currency, dictionary, news, SSRF-safe fetch & setup walkthroughs.",
        "default": True,
        "tools": [
            "system_status",
            "convert_currency",
            "define_word",
            "get_news",
            "fetch_webpage",
            "integration_setup_guide",
            "open_url",
        ],
    },
}


def _is_model_downloaded(spec: ModelSpec) -> bool:
    path = resolve_model_path(spec)
    if spec.hf_filename == "*":
        return path.exists() and any(path.iterdir())
    return path.is_file()


def build_setup_evaluation(profile: HardwareProfile) -> list[dict[str, Any]]:
    """Evaluate all compatible downloadable models with auto-computed optimal context."""
    budget = compute_memory_budget(profile)
    recs = recommend_models(profile, include_incompatible=False)
    rows: list[dict[str, Any]] = []
    for r in recs:
        m = r.model
        if not m.hf_repo or m.id == "llama-3.2-3b-qnn":
            continue
        opt_ctx, opt_kv, reason = compute_optimal_context(m, profile, budget)
        rows.append(
            {
                "id": m.id,
                "name": m.name,
                "status": r.status.value,
                "backend": m.preferred_backend,
                "disk_gb": m.disk_gb,
                "active_ram_gb": m.active_ram_gb,
                "est_tok_s": r.est_tok_s,
                "optimal_ctx": opt_ctx,
                "optimal_kv": opt_kv,
                "max_context": m.max_context,
                "downloaded": _is_model_downloaded(m),
                "reason": reason,
            }
        )
    if not rows:
        all_recs = recommend_models(profile, include_incompatible=True)
        for r in all_recs:
            m = r.model
            if not m.hf_repo or m.id == "llama-3.2-3b-qnn":
                continue
            opt_ctx, opt_kv, reason = compute_optimal_context(m, profile, budget)
            rows.append(
                {
                    "id": m.id,
                    "name": m.name,
                    "status": r.status.value,
                    "backend": m.preferred_backend,
                    "disk_gb": m.disk_gb,
                    "active_ram_gb": m.active_ram_gb,
                    "est_tok_s": r.est_tok_s,
                    "optimal_ctx": opt_ctx,
                    "optimal_kv": opt_kv,
                    "max_context": m.max_context,
                    "downloaded": _is_model_downloaded(m),
                    "reason": reason,
                }
            )
    return rows


def apply_setup_choices(
    *,
    selected_model: str,
    optimal_ctx: int,
    optimal_kv: str,
    enabled_skill_packs: list[str],
    ui_tier: str = "auto",
    mascot_id: str = "shiba-default",
    theme_id: str = "pumpkin-spice-mochi",
    persona_name: str = "Mochi",
    widget_location: str = "",
    learning_mode: str = "ask",
    capture_local_feedback: bool = False,
    adaptive_tool_promotion: bool = False,
    allow_idle_consolidation: bool = False,
    nadia_home: Path | None = None,
) -> dict[str, Any]:
    """Persist selected tool/skill packs, UI preferences, and setup_profile.json."""
    base = (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )
    base.mkdir(parents=True, exist_ok=True)

    enabled_set = set(enabled_skill_packs)
    known_tools = {
        t["name"] for t in DEFAULT_TOOL_MANAGER.status_snapshot(include_disabled=True)
    }
    disabled_tools: list[str] = []
    for pack_key, meta in SKILL_PACKS.items():
        if pack_key not in enabled_set:
            for tname in meta["tools"]:
                if not known_tools or tname in known_tools:
                    disabled_tools.append(tname)

    prefs = load_ui_prefs(nadia_home=base)
    tier_norm = ui_tier if ui_tier in {"auto", "lite", "full"} else "auto"
    learn_norm = learning_mode if learning_mode in {"ask", "auto", "off"} else "ask"
    updated = prefs.model_copy(
        update={
            "mascot_id": mascot_id,
            "theme_id": theme_id,
            "persona_name": persona_name,
            "ui_tier": tier_norm,
            "widget_location": widget_location.strip(),
            "disabled_tools": sorted(set(disabled_tools)),
            "learning_mode": learn_norm,
            "capture_local_feedback": bool(capture_local_feedback),
            "adaptive_tool_promotion": bool(adaptive_tool_promotion),
            "allow_idle_consolidation": bool(allow_idle_consolidation),
        }
    )
    save_ui_prefs(updated, nadia_home=base)

    profile_data: dict[str, Any] = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "selected_model": selected_model,
        "optimal_ctx": optimal_ctx,
        "optimal_kv_quant": optimal_kv,
        "enabled_skill_packs": sorted(enabled_set),
        "disabled_tools": sorted(set(disabled_tools)),
        "ui_tier": tier_norm,
        "mascot_id": mascot_id,
        "theme_id": theme_id,
        "widget_location": widget_location.strip(),
        "learning_mode": learn_norm,
        "capture_local_feedback": bool(capture_local_feedback),
        "adaptive_tool_promotion": bool(adaptive_tool_promotion),
        "allow_idle_consolidation": bool(allow_idle_consolidation),
    }
    setup_file = base / "setup_profile.json"
    setup_file.write_text(json.dumps(profile_data, indent=2), encoding="utf-8")
    return profile_data


def _pick_default_model_row(rows: list[dict[str, Any]], qnn_ready: bool) -> dict[str, Any]:
    compat = [r for r in rows if r["status"] in {
        CompatibilityStatus.OPTIMAL.value,
        CompatibilityStatus.COMPATIBLE.value,
    }]
    if qnn_ready:
        q = next((r for r in compat if r["backend"] == "qnn"), None)
        if q:
            return q
    dl = next((r for r in compat if r["downloaded"]), None)
    if dl:
        return dl
    llama = next((r for r in compat if r["backend"] == "ik_llama"), None)
    return llama or (compat[0] if compat else rows[0])


def run_interactive_setup(
    *,
    dry_run: bool = False,
    yes: bool = False,
    gpu_backend: str = "auto",
    nadia_home: Path | None = None,
) -> dict[str, Any]:
    """Run the guided interactive initial setup wizard."""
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

    console.print(
        Panel(
            f"[bold]OS / Arch:[/bold] {profile.os_name}/{profile.arch}  |  "
            f"[bold]RAM:[/bold] {profile.total_ram_gb:.1f} GB "
            f"({profile.available_ram_gb:.1f} GB free, tier={profile.ram_tier.value})\n"
            f"[bold]Safe Model Budget:[/bold] {budget.total_model_budget_gb:.2f} GB  |  "
            f"[bold]Storage:[/bold] {profile.storage_class.value} "
            f"({profile.free_disk_gb:.0f} GB free)\n"
            f"[bold]Accelerators:[/bold] iGPU={has_igpu} · NPU={has_npu} (qnn_ready={qnn_ready})",
            title="N.A.D.I.A. Initial Setup Wizard",
            border_style="cyan",
        )
    )

    rows = build_setup_evaluation(profile)
    if not rows:
        console.print("[red]No compatible downloadable models found for this machine.[/red]")
        raise typer.Exit(code=1)

    default_row = _pick_default_model_row(rows, qnn_ready)
    table = Table(title="Evaluated Models & Auto-Selected Context Window")
    table.add_column("#", justify="right")
    table.add_column("Model ID", style="bold")
    table.add_column("Status")
    table.add_column("Disk", justify="right")
    table.add_column("RAM", justify="right")
    table.add_column("Auto Ctx / KV", justify="center")
    table.add_column("Local")
    for idx, r in enumerate(rows, start=1):
        dl_lbl = "[green]Ready[/green]" if r["downloaded"] else "Download"
        marker = " *" if r["id"] == default_row["id"] else ""
        table.add_row(
            str(idx),
            f"{r['id']}{marker}",
            r["status"],
            f"{r['disk_gb']:.2f}G",
            f"{r['active_ram_gb']:.2f}G",
            f"{r['optimal_ctx']:,} / {r['optimal_kv']}",
            dl_lbl,
        )
    console.print(table)

    if yes:
        chosen_row = default_row
    else:
        raw_choice = typer.prompt(
            "Select model (# or ID, * = recommended)",
            default=default_row["id"],
        ).strip()
        if raw_choice.isdigit() and 1 <= int(raw_choice) <= len(rows):
            chosen_row = rows[int(raw_choice) - 1]
        else:
            chosen_row = next(
                (r for r in rows if r["id"].lower() == raw_choice.lower()),
                default_row,
            )

    chosen_spec = find_model(chosen_row["id"])
    assert chosen_spec is not None
    console.print(
        f"[green]Selected:[/green] {chosen_spec.id} -> "
        f"[bold]{chosen_row['optimal_ctx']:,} tokens ({chosen_row['optimal_kv']} KV)[/bold]"
    )

    # Tool / Skill pack selection
    enabled_packs: list[str] = []
    console.print("\n[bold]Tools & Skills Selection[/bold] (COLD packs use 0 prompt tokens idle):")
    for key, meta in SKILL_PACKS.items():
        if yes:
            if meta["default"]:
                enabled_packs.append(key)
        else:
            keep = typer.confirm(
                f"  Enable '{meta['label']}' ({len(meta['tools'])} tools) — {meta['desc']}",
                default=bool(meta["default"]),
            )
            if keep:
                enabled_packs.append(key)

    # Optional sidecars
    install_voice = False if yes else typer.confirm(
        "\nInstall hardware-matched Voice sidecars (STT/TTS) now?", default=False
    )
    install_ocr = False if yes else typer.confirm(
        "Install lightweight Optical OCR sidecar (nadia-vision) now?", default=False
    )

    # UI Tier, Mascot & Theme
    mascots = discover_mascot_packs(nadia_home=nadia_home)
    if yes:
        ui_tier = "auto"
        selected_mascot = mascots[0]
        selected_theme = selected_mascot.default_theme
        city = ""
    else:
        ui_tier = typer.prompt(
            "\nUI deployment tier (auto|lite|full)", default="auto"
        ).strip().lower()
        if ui_tier not in {"auto", "lite", "full"}:
            ui_tier = "auto"

        console.print("\n[bold]Available Animated Mascots:[/bold]")
        for i, m in enumerate(mascots, start=1):
            console.print(f"  {i:>2}. {m.id:<16} — {m.name} (theme: {m.default_theme})")
        m_raw = typer.prompt("Pick mascot (# or ID)", default=mascots[0].id).strip()
        if m_raw.isdigit() and 1 <= int(m_raw) <= len(mascots):
            selected_mascot = mascots[int(m_raw) - 1]
        else:
            selected_mascot = next(
                (m for m in mascots if m.id.lower() == m_raw.lower()),
                mascots[0],
            )

        theme_ids = [t.id for t in BUILTIN_THEMES]
        console.print(f"\n[bold]Themes:[/bold] {', '.join(theme_ids)}")
        selected_theme = typer.prompt(
            "Pick theme ID", default=selected_mascot.default_theme
        ).strip()
        if selected_theme not in theme_ids:
            selected_theme = selected_mascot.default_theme

        city = typer.prompt(
            "Optional weather/location city (Enter to skip)", default=""
        ).strip()

    # Phase 16 transparency & adaptive learning opt-ins (zero hidden telemetry!)
    if yes:
        learning_mode = "ask"
        capture_local_feedback = False
        adaptive_tool_promotion = False
        allow_idle_consolidation = False
    else:
        console.print(
            "\n[bold]Privacy & Personalization (100% Local — Zero Cloud Telemetry)[/bold]"
        )
        learning_mode = typer.prompt(
            "Adaptive learning mode (ask=Ask First [default] | auto | off)",
            default="ask",
        ).strip().lower()
        if learning_mode not in {"ask", "auto", "off"}:
            learning_mode = "ask"
        capture_local_feedback = typer.confirm(
            "Optional: Save local thumbs-up/down feedback on disk for future tuning?",
            default=False,
        )
        adaptive_tool_promotion = typer.confirm(
            "Optional: Promote your most-used COLD tools automatically from local history?",
            default=False,
        )
        allow_idle_consolidation = typer.confirm(
            "Optional: Prune expired memories while idle on AC power & cool thermals?",
            default=False,
        )

    # Runtime & model setup
    chosen_gpu = gpu_backend.strip().lower()
    if chosen_gpu == "auto":
        if profile.os_name == "windows" and profile.arch.lower() in {"arm64", "aarch64"}:
            chosen_gpu = "opencl-adreno" if has_igpu else "cpu"
        else:
            chosen_gpu = "cpu"

    actions: list[str] = []
    if chosen_spec.preferred_backend == "qnn" and qnn_ready:
        actions.append("Runtime: Qualcomm Hexagon NPU (QNN HTP) ready.")
    else:
        need_gpu = chosen_gpu != "cpu"
        if manager.resolve_binary("ik_llama", mode="serve", prefer_gpu=need_gpu) is None:
            if dry_run:
                actions.append(f"Would install prebuilt llama.cpp (gpu_variant={chosen_gpu}).")
            else:
                info = manager.install_prebuilt_llama_cpp(profile, gpu_variant=chosen_gpu)
                actions.append(f"Installed llama.cpp {info['tag']} ({info['asset']}).")
        else:
            actions.append(f"Runtime: ik_llama ({chosen_gpu}) ready.")

    model_path = ensure_model_downloaded(chosen_spec, dry_run=dry_run)
    actions.append(f"Model: {chosen_spec.id} -> {model_path}")

    chosen_ctx = int(chosen_row["optimal_ctx"])
    if (
        not yes
        and not dry_run
        and chosen_spec.preferred_backend != "qnn"
        and typer.confirm(
            "Run context-window scaling benchmark to tune max lossless ctx?",
            default=False,
        )
    ):
        from nadia.bench.context_bench import save_ctx_bench_result, sweep_context_window

        report = sweep_context_window(chosen_spec, profile)
        save_ctx_bench_result(chosen_spec.id, report)
        chosen_ctx = int(report["recommended_ctx"])
        actions.append(
            f"Benchmarked optimal context: {chosen_ctx:,} tokens ({report['stop_reason']})."
        )

    if install_voice and not dry_run:
        from nadia_voice import VoiceSidecarManager

        VoiceSidecarManager().setup_tier(profile.ram_tier.value)
        actions.append(f"Installed voice sidecars for tier {profile.ram_tier.value}.")
    elif install_voice:
        actions.append("Would install hardware-matched voice sidecars.")

    if install_ocr and not dry_run:
        from nadia_vision import OnnxPpOcrEngine

        OnnxPpOcrEngine.download_default_models()
        actions.append("Installed cross-platform onnx-ppocr OCR model.")
    elif install_ocr:
        actions.append("Would install optical OCR sidecar model.")

    saved = apply_setup_choices(
        selected_model=chosen_spec.id,
        optimal_ctx=chosen_ctx,
        optimal_kv=str(chosen_row["optimal_kv"]),
        enabled_skill_packs=enabled_packs,
        ui_tier=ui_tier,
        mascot_id=selected_mascot.id,
        theme_id=selected_theme,
        persona_name=selected_mascot.persona_name,
        widget_location=city,
        learning_mode=learning_mode,
        capture_local_feedback=capture_local_feedback,
        adaptive_tool_promotion=adaptive_tool_promotion,
        allow_idle_consolidation=allow_idle_consolidation,
        nadia_home=nadia_home,
    )

    console.print(
        Panel(
            "\n".join(f"- {a}" for a in actions)
            + f"\n- Enabled skill packs: {', '.join(saved['enabled_skill_packs'])}"
            + f"\n- UI: tier={saved['ui_tier']} · mascot={saved['mascot_id']} · "
            f"theme={saved['theme_id']}"
            + f"\n- Optimal Context: {saved['optimal_ctx']:,} / {saved['optimal_kv_quant']}"
            + "\n\n[bold green]Start N.A.D.I.A.:[/bold green]\n"
            + f"  nadia serve {chosen_spec.id} --web-search-mode auto\n"
            + "  Open http://127.0.0.1:8080/ui",
            title="Setup Complete" + (" (DRY RUN)" if dry_run else ""),
            border_style="green",
        )
    )
    return saved

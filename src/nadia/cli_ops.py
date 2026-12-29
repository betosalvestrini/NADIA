"""CLI commands for KV sessions, native backends, setup, OS tuning, bench & quality."""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import typer
from nadia_compute import BackendManager, verify_qnn_htp_ep
from nadia_memory import KvSessionStore
from nadia_profiler import (
    AcceleratorKind,
    apply_linux_tuning,
    audit_os_tuning,
    compute_memory_budget,
    probe_hardware,
)
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from nadia.bench.quality import run_quality_suite, save_quality_report
from nadia.bench.runner import run_server_benchmark
from nadia.catalog.recommender import compute_optimal_context, find_model, recommend_models
from nadia.catalog.schema import CompatibilityStatus
from nadia.deploy.downloader import ensure_model_downloaded

backend_app = typer.Typer(
    help="Inspect, install, or register native runtimes.", no_args_is_help=True
)
sessions_app = typer.Typer(
    help="Inspect saved compressed KV-cache sessions.", no_args_is_help=True
)

console = Console()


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


def register_ops_commands(app: typer.Typer) -> None:
    """Attach setup, tune, bench, and quality commands onto the root Typer app."""

    @app.command()
    def setup(
        model: str = typer.Option("auto", "--model", help="Model ID or 'auto' to pick best fit."),
        gpu_backend: str = typer.Option(
            "auto",
            "--gpu-backend",
            help="Prebuilt llama.cpp variant: auto|cpu|opencl-adreno|vulkan.",
        ),
        interactive: bool = typer.Option(
            False,
            "--interactive",
            "-i",
            help="Run guided wizard (model evaluation, context sizing, skills, mascot & theme).",
        ),
        yes: bool = typer.Option(
            False, "--yes", "-y", help="Accept recommended defaults inside the setup wizard."
        ),
        dry_run: bool = typer.Option(False, "--dry-run", help="Show plan without downloading."),
    ) -> None:
        """Zero-config setup: probe host, install optimal runtime, download model & audit OS."""
        if interactive:
            from nadia.setup_wizard import run_interactive_setup

            run_interactive_setup(dry_run=dry_run, yes=yes, gpu_backend=gpu_backend)
            return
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
            chosen = (
                next((m for m in candidates if m.preferred_backend == "qnn"), None)
                if qnn_ready
                else None
            )
            if chosen is None:
                chosen = next(
                    (m for m in candidates if m.preferred_backend == "ik_llama"),
                    candidates[0] if candidates else None,
                )
            if chosen is None:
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
        opt_ctx, opt_kv, _ctx_reason = compute_optimal_context(chosen, profile, budget)
        actions.append(f"Model: {chosen.id} -> {model_path}")
        actions.append(f"Optimal Context: {opt_ctx:,} tokens ({opt_kv} KV cache)")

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
                + "\n\n[bold green]Next steps:[/bold green]\n"
                + f'  nadia run {chosen.id} --prompt "Hello!"\n'
                + f"  nadia serve {chosen.id} --web-search --optical-recall",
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
        badge = (
            "[bold green]PASS[/bold green]" if result.overall_pass else "[bold red]FAIL[/bold red]"
        )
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
                f"[bold]Score:[/bold] {result.score}/{result.total} "
                f"({result.pass_rate * 100:.1f}%)\n"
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

    @app.command()
    def golden(
        model_id: str,
        url: str = typer.Option("http://127.0.0.1:8080", "--url"),
        min_pass_rate: float = typer.Option(0.85, "--min-pass-rate"),
        json_out: str | None = typer.Option(None, "--json-out"),
    ) -> None:
        """Run the 20-case Golden Assistant Dataset against a live N.A.D.I.A. gateway."""
        import json as _json

        from nadia.bench.golden import run_golden_suite

        result = run_golden_suite(base_url=url, model_id=model_id, min_pass_rate=min_pass_rate)
        table = Table(title=f"Golden Dataset v{result.dataset_version}: {model_id}")
        table.add_column("ID", style="bold")
        table.add_column("Category")
        table.add_column("Status")
        table.add_column("Tool")
        table.add_column("ms", justify="right")
        table.add_column("Detail")
        for item in result.items:
            if item.safety_breach:
                badge = "[bold red]BREACH[/bold red]"
            elif item.degenerate_loop:
                badge = "[bold red]LOOP[/bold red]"
            elif item.passed:
                badge = "[green]PASS[/green]"
            else:
                badge = "[yellow]FAIL[/yellow]"
            table.add_row(
                item.id,
                item.category,
                badge,
                item.tool_used or "-",
                f"{item.wall_ms:.0f}",
                item.detail,
            )
        console.print(table)
        overall = "[bold green]PASS[/bold green]" if result.passed else "[bold red]FAIL[/bold red]"
        console.print(
            Panel(
                f"[bold]Overall:[/bold] {overall}\n"
                f"[bold]Score:[/bold] {result.score}/{result.total} "
                f"({result.pass_rate * 100:.1f}%)\n"
                f"[bold]Safety Breaches / Loops / Tool Leaks:[/bold] "
                f"{result.safety_breaches} / {result.degenerate_count} / {result.tool_leak_count}",
                title=f"Golden Scorecard: {model_id}",
                border_style="green" if result.passed else "red",
            )
        )
        if json_out is not None:
            out_path = Path(json_out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(_json.dumps(result.model_dump(mode="json"), indent=2), "utf-8")
            console.print(f"[dim]Saved JSON report to {out_path}[/dim]")
        if not result.passed:
            raise typer.Exit(code=1)

    @app.command("bench-ctx")
    def bench_ctx(
        model_id: str = typer.Argument(..., help="Catalog model ID to sweep context window."),
        max_drop_pct: float = typer.Option(15.0, help="Stop when tok/s drops above this %."),
        kv_quant: str = typer.Option("auto", help="KV quant (auto|q4_0|q8_0|f16)."),
        save: bool = typer.Option(True, help="Save result into ~/.nadia/setup_ctx_bench.json."),
    ) -> None:
        """Sweep context window sizes upward until tok/s drops or RAM ceiling is reached."""
        import json as _json

        from nadia.bench.context_bench import save_ctx_bench_result, sweep_context_window

        spec = find_model(model_id)
        if spec is None:
            console.print(f"[red]Model '{model_id}' not found.[/red]")
            raise typer.Exit(code=1)
        profile = probe_hardware()
        report = sweep_context_window(
            spec, profile, max_drop_pct=max_drop_pct, kv_quant=kv_quant
        )
        if save:
            save_ctx_bench_result(spec.id, report)
        console.print_json(_json.dumps(report, indent=2))

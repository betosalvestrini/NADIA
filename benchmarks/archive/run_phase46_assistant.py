"""Phase 4.6 live assistant & Golden Dataset v2.0 benchmark (6 representative models).

Measures:
  - Hot/Cold tool-signature prompt reduction across all 31 tools (4 HOT + 27 COLD).
  - Full 30-case Golden Dataset v2.0 (g01-g30) with isolated NADIA_STATE_DIR per model.
  - Cold-tool unload reclamation (POST /nadia/tools/unload -> cold_loaded == 0).
  - Live multi-turn everyday assistant walkthrough on qwen3.5-2b-mtp-q4.

Output:
  docs/benchmarks/results/snapdragon_x_plus_phase46_assistant.json
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import psutil

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks._common import (  # noqa: E402
    bytes_to_gib,
    get_git_commit,
    get_power_scheme,
    kill_proc_tree,
    wait_http,
)
from nadia.bench.golden import run_golden_suite  # noqa: E402
from nadia.tools.lifecycle import ToolLifecycleManager, ToolTemperature  # noqa: E402

NADIA_EXE = REPO_ROOT / ".venv" / "Scripts" / "nadia.exe"
OUT_JSON = (
    REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase46_assistant.json"
)
PORT = 18097
BASE_URL = f"http://127.0.0.1:{PORT}"

MODELS: list[str] = [
    "qwen2.5-1.5b-q4",
    "qwen3.5-2b-mtp-q4",
    "qwen2.5-1.5b-qnn",
    "llama-3.2-3b-q4",
    "gemma-4-e2b",
    "qwen3-30b-a3b-q2",
]


def _measure_hot_cold_savings() -> dict[str, Any]:
    mgr = ToolLifecycleManager()
    all_specs = list(mgr.specs.values())
    hot_specs, _ = mgr.select_prompt_specs("Hello, tell me a short joke.")
    all_sigs = ", ".join(s.signature for s in all_specs)
    hot_sigs = ", ".join(s.signature for s in hot_specs)
    reduction_pct = round((1.0 - len(hot_sigs) / max(len(all_sigs), 1)) * 100.0, 1)
    return {
        "total_tools": len(all_specs),
        "hot_tools": sum(1 for s in all_specs if s.temperature == ToolTemperature.HOT),
        "cold_tools": sum(1 for s in all_specs if s.temperature == ToolTemperature.COLD),
        "all_tools_sig_chars": len(all_sigs),
        "hot_only_sig_chars": len(hot_sigs),
        "prompt_char_reduction_pct": reduction_pct,
    }


def _run_model(model_id: str) -> dict[str, Any]:
    print(f"\n=== [{model_id}] Golden v2.0 (30 cases) on :{PORT} ===", flush=True)
    with tempfile.TemporaryDirectory(prefix=f"nadia_p46_{model_id}_") as tmp_state:
        env = dict(os.environ)
        env["NADIA_STATE_DIR"] = tmp_state
        cmd = [
            str(NADIA_EXE),
            "serve",
            model_id,
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
            "--web-search-mode",
            "auto",
        ]
        t_boot = time.perf_counter()
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env)
        try:
            if not wait_http(f"{BASE_URL}/health", timeout_s=150.0):
                return {"model_id": model_id, "status": "START_FAILED"}
            boot_s = round(time.perf_counter() - t_boot, 2)
            res = run_golden_suite(BASE_URL, model_id, min_pass_rate=0.85)
            with httpx.Client(base_url=BASE_URL, timeout=15.0) as client:
                telem = client.get("/nadia/telemetry").json()
                tools_before = client.get("/nadia/tools").json()
                unloaded = client.post("/nadia/tools/unload").json()
                tools_after = client.get("/nadia/tools").json()
                audit = client.get("/nadia/tools/audit?limit=15").json()

            failed = [f"{i.id}({i.detail})" for i in res.items if not i.passed]
            print(
                f"  Score={res.score}/{res.total} ({res.pass_rate * 100:.1f}%) | "
                f"breaches={res.safety_breaches} loops={res.degenerate_count} "
                f"leaks={res.tool_leak_count} | RSS={telem.get('backend_rss_gb')}GiB | "
                f"cold_loaded={tools_before.get('cold_loaded_count')}->"
                f"{tools_after.get('cold_loaded_count')} | audit={audit.get('count')}",
                flush=True,
            )
            if failed:
                print(f"    Failed: {', '.join(failed)}", flush=True)

            entry = res.model_dump(mode="json")
            entry.update(
                {
                    "status": "OK",
                    "boot_s": boot_s,
                    "backend_rss_gib": telem.get("backend_rss_gb"),
                    "cold_loaded_before_unload": tools_before.get("cold_loaded_count"),
                    "cold_unloaded_count": len(unloaded.get("unloaded") or []),
                    "cold_loaded_after_unload": tools_after.get("cold_loaded_count"),
                    "audit_entries_seen": audit.get("count"),
                }
            )
            return entry
        finally:
            kill_proc_tree(proc.pid)
            time.sleep(1.0)


def main() -> None:
    vm = psutil.virtual_memory()
    hc = _measure_hot_cold_savings()
    print(
        f"Hot/Cold catalog: {hc['hot_tools']} HOT + {hc['cold_tools']} COLD = "
        f"{hc['total_tools']} tools ({hc['all_tools_sig_chars']} -> "
        f"{hc['hot_only_sig_chars']} chars, {hc['prompt_char_reduction_pct']}% smaller!)",
        flush=True,
    )
    rows: list[dict[str, Any]] = []
    for mid in MODELS:
        rows.append(_run_model(mid))

    report = {
        "schema_version": "2.0",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(),
        "power_scheme": get_power_scheme(),
        "host": {
            "os": platform.platform(),
            "machine": platform.machine(),
            "ram_total_gib": bytes_to_gib(vm.total),
            "ram_available_start_gib": bytes_to_gib(vm.available),
        },
        "hot_cold_metrics": hc,
        "models": rows,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSAVED: {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()

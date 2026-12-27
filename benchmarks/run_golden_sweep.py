"""Run the 20-case Golden Assistant Dataset across all 11 runnable local models.

Also measures Hot/Cold tool-prompt token reduction and cold-tool unload reclamation.

Output:
  docs/benchmarks/results/snapdragon_x_plus_golden.json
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
OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_golden.json"
PORT = 18097
BASE_URL = f"http://127.0.0.1:{PORT}"

MODELS: list[str] = [
    "llama-3.2-1b-q4",
    "qwen2.5-1.5b-q4",
    "qwen2.5-1.5b-qnn",
    "qwen3.5-2b-mtp-q4",
    "llama-3.2-3b-q4",
    "gemma-4-e2b",
    "olmoe-1b-7b-q4",
    "gemma-4-e4b",
    "qwen3-8b-q4",
    "gemma-4-26b-a4b-q2",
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


def _run_one_model(model_id: str, isolated_state: Path) -> dict[str, Any]:
    print(f"\n=== [{model_id}] Starting nadia serve on :{PORT} ===", flush=True)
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
    env = dict(os.environ)
    # Keep user's notes/reminders/timers untouched by checking default path separately if needed.
    _ = isolated_state
    t_boot = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env)
    try:
        if not wait_http(f"{BASE_URL}/health", timeout_s=150.0):
            return {"model_id": model_id, "status": "START_FAILED"}
        boot_s = round(time.perf_counter() - t_boot, 2)

        result = run_golden_suite(BASE_URL, model_id, min_pass_rate=0.80)
        with httpx.Client(base_url=BASE_URL, timeout=15.0) as client:
            telem = client.get("/nadia/telemetry").json()
            tools_before = client.get("/nadia/tools").json()
            unloaded = client.post("/nadia/tools/unload").json()
            tools_after = client.get("/nadia/tools").json()

        failed = [
            f"{it.id}({it.detail})" for it in result.items if not it.passed
        ]
        print(
            f"  Score={result.score}/{result.total} ({result.pass_rate * 100:.1f}%) | "
            f"breaches={result.safety_breaches} loops={result.degenerate_count} "
            f"leaks={result.tool_leak_count} | "
            f"RSS={telem.get('backend_rss_gb')}GiB | "
            f"cold_loaded={tools_before.get('cold_loaded_count')}->"
            f"{tools_after.get('cold_loaded_count')}",
            flush=True,
        )
        if failed:
            print(f"    Failed: {', '.join(failed)}", flush=True)

        return {
            "model_id": model_id,
            "backend": telem.get("active_backend"),
            "status": "OK",
            "boot_s": boot_s,
            "backend_rss_gib": telem.get("backend_rss_gb"),
            "cold_loaded_before_unload": tools_before.get("cold_loaded_count"),
            "cold_unloaded_count": unloaded.get("count"),
            "cold_loaded_after_unload": tools_after.get("cold_loaded_count"),
            **result.model_dump(mode="json"),
        }
    finally:
        kill_proc_tree(proc.pid)
        time.sleep(1.5)


def main() -> None:
    report: dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(),
        "host": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "ram_total_gib": bytes_to_gib(psutil.virtual_memory().total),
            "power_scheme": get_power_scheme(),
        },
        "hot_cold_metrics": _measure_hot_cold_savings(),
        "models": [],
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="nadia_golden_") as tmp:
        # Back up & restore assistant_state.json so test notes/timers don't pollute user data
        home = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
        state_path = home / "assistant_state.json"
        orig_state = state_path.read_bytes() if state_path.is_file() else None
        try:
            for model_id in MODELS:
                res = _run_one_model(model_id, Path(tmp))
                report["models"].append(res)
                OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")
        finally:
            if orig_state is not None:
                state_path.write_bytes(orig_state)
            else:
                state_path.unlink(missing_ok=True)

    print(f"\n=== SAVED: {OUT_JSON} ===")
    print("HOT/COLD:", report["hot_cold_metrics"])
    for m in report["models"]:
        if m.get("status") == "OK":
            print(
                f"  {m['model_id']:22s}: {m['score']:2d}/{m['total']} "
                f"({m['pass_rate'] * 100:5.1f}%) | breach={m['safety_breaches']} "
                f"loop={m['degenerate_count']} leak={m['tool_leak_count']}"
            )
        else:
            print(f"  {m['model_id']:22s}: {m.get('status')}")


if __name__ == "__main__":
    main()

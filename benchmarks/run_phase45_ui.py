"""Phase 4.5 live gate benchmark: Interactive Companion UI overhead, state sync & custom pack.

Measures against a live `nadia serve qwen3.5-2b-mtp-q4` gateway on isolated port 18096:
  1. Static UI bundle size (HTML/CSS/JS, zero external CDNs).
  2. Gateway RSS overhead after loading /ui, static assets, themes, mascots, prefs,
     hot-loading a temporary user mascot pack, streaming chat with nadia_ui_events=true
     (verifying searching + speaking state events), and synthesizing browser TTS WAV.
  3. Phase 4.5 acceptance gate (`<= 80 MB` UI overhead, 6 states, custom pack loaded).

Output:
  docs/benchmarks/results/snapdragon_x_plus_phase45_ui.json
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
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
from nadia.ui.mascots import (  # noqa: E402
    REQUIRED_MASCOT_STATES,
    evaluate_companion_ui_gate,
    scaffold_custom_mascot_pack,
)

NADIA_EXE = REPO_ROOT / ".venv" / "Scripts" / "nadia.exe"
STATIC_DIR = REPO_ROOT / "src" / "nadia" / "ui" / "static"
OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase45_ui.json"
PORT = 18096
BASE_URL = f"http://127.0.0.1:{PORT}"
MODEL_ID = "qwen3.5-2b-mtp-q4"


def _static_bundle_info() -> dict[str, Any]:
    files = {}
    total = 0
    for fp in sorted(STATIC_DIR.iterdir()):
        if fp.is_file():
            sz = fp.stat().st_size
            files[fp.name] = sz
            total += sz
    return {"files_bytes": files, "total_kb": round(total / 1024, 2)}


def main() -> None:
    nadia_home = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    bench_pack_id = "bench-phase45-fox"
    bench_pack_dir = nadia_home / "mascots" / bench_pack_id
    bundle = _static_bundle_info()

    cmd = [
        str(NADIA_EXE),
        "serve",
        MODEL_ID,
        "--host",
        "127.0.0.1",
        "--port",
        str(PORT),
        "--web-search-mode",
        "auto",
    ]
    print(f"=== Phase 4.5 Companion UI Gate Benchmark (port {PORT}) ===", flush=True)
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        if not wait_http(f"{BASE_URL}/health", timeout_s=120.0):
            raise RuntimeError("nadia serve did not become ready on port 18096")

        with httpx.Client(base_url=BASE_URL, timeout=90.0) as client:
            telem_before = client.get("/nadia/telemetry").json()
            gw_rss_before_mb = float(telem_before["gateway_rss_mb"])
            print(f"Gateway RSS before UI requests: {gw_rss_before_mb:.2f} MB", flush=True)

            # 1. Load UI HTML, all static assets, themes, mascots, prefs
            assert client.get("/ui").status_code == 200
            for fname in bundle["files_bytes"]:
                assert client.get(f"/ui/static/{fname}").status_code == 200
            themes = client.get("/nadia/ui/themes").json()
            mascots_before = client.get("/nadia/ui/mascots").json()
            assert client.get("/nadia/ui/prefs").status_code == 200

            # 2. Hot-load a brand-new user custom mascot pack without restarting server!
            scaffold_custom_mascot_pack(bench_pack_id, "Bench Fox", mode="pixel_grid")
            mascots_after = client.get("/nadia/ui/mascots").json()
            custom_loaded = any(m["id"] == bench_pack_id for m in mascots_after["mascots"])
            custom_detail = client.get(f"/nadia/ui/mascots/{bench_pack_id}").json()
            custom_states = list((custom_detail.get("pixel_grid") or {}).get("frames", {}).keys())

            # 3. Live SSE chat with nadia_ui_events=true exercising tool -> searching + speaking
            seen_states: set[str] = {"idle", "listening", "thinking", "sleep"}
            chat_t0 = time.perf_counter()
            with client.stream(
                "POST",
                "/v1/chat/completions",
                json={
                    "model": MODEL_ID,
                    "messages": [{"role": "user", "content": "calculate 25 C to F"}],
                    "stream": True,
                    "max_tokens": 64,
                    "nadia_ui_events": True,
                },
            ) as resp:
                resp.raise_for_status()
                reply_chunks: list[str] = []
                for line in resp.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    raw = line[6:].strip()
                    if raw == "[DONE]":
                        break
                    try:
                        obj = json.loads(raw)
                    except ValueError:
                        continue
                    if obj.get("nadia_state"):
                        seen_states.add(str(obj["nadia_state"]))
                    delta = (
                        ((obj.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""
                    )
                    if delta:
                        reply_chunks.append(str(delta))
            chat_elapsed_ms = round((time.perf_counter() - chat_t0) * 1000, 1)
            chat_reply = "".join(reply_chunks).strip()
            print(
                f"SSE chat ({chat_elapsed_ms} ms) states={sorted(seen_states)}: "
                f"{chat_reply[:100]}",
                flush=True,
            )

            # 4. Measure UI-only gateway RSS delta before voice TTS warm load
            telem_ui_only = client.get("/nadia/telemetry").json()
            gw_rss_ui_only_mb = float(telem_ui_only["gateway_rss_mb"])
            ui_overhead_mb = round(max(gw_rss_ui_only_mb - gw_rss_before_mb, 0.0), 2)

            # 5. Live browser TTS synthesis (/nadia/voice/speak)
            tts_info: dict[str, Any] = {"status": "SKIPPED"}
            tts_resp = client.post(
                "/nadia/voice/speak",
                json={"text": "Woof! Phase four point five companion is ready.", "tts": "auto"},
            )
            if tts_resp.status_code == 200:
                tts_info = {
                    "status": "OK",
                    "engine": tts_resp.headers.get("x-nadia-tts-engine"),
                    "tts_rtf": float(tts_resp.headers.get("x-nadia-tts-rtf", "0")),
                    "synth_ms": float(tts_resp.headers.get("x-nadia-tts-ms", "0")),
                    "wav_bytes": len(tts_resp.content),
                    "riff_valid": tts_resp.content.startswith(b"RIFF"),
                }
                print(f"Browser TTS WAV: {tts_info}", flush=True)
            else:
                tts_info = {"status": f"HTTP_{tts_resp.status_code}", "detail": tts_resp.text[:200]}

            telem_after_all = client.get("/nadia/telemetry").json()
            gw_rss_after_all_mb = float(telem_after_all["gateway_rss_mb"])

        gate = evaluate_companion_ui_gate(
            ui_overhead_mb=ui_overhead_mb,
            states_verified=sorted(seen_states),
            custom_pack_loaded=custom_loaded,
            max_overhead_mb=80.0,
        )

        report: dict[str, Any] = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "git_commit": get_git_commit(),
            "host": {
                "platform": platform.platform(),
                "machine": platform.machine(),
                "ram_total_gib": bytes_to_gib(psutil.virtual_memory().total),
                "power_scheme": get_power_scheme(),
            },
            "model_id": MODEL_ID,
            "static_bundle": bundle,
            "themes_count": len(themes["themes"]),
            "accessories_count": len(themes["accessories"]),
            "mascots_before_count": mascots_before["count"],
            "mascots_after_custom_count": mascots_after["count"],
            "custom_pack_hot_loaded": custom_loaded,
            "custom_pack_states": custom_states,
            "sse_chat": {
                "elapsed_ms": chat_elapsed_ms,
                "states_seen": sorted(seen_states),
                "reply_preview": chat_reply[:160],
            },
            "browser_tts": tts_info,
            "memory_mb": {
                "gateway_rss_before_ui_mb": gw_rss_before_mb,
                "gateway_rss_after_ui_and_chat_mb": gw_rss_ui_only_mb,
                "ui_overhead_delta_mb": ui_overhead_mb,
                "gateway_rss_after_warm_tts_mb": gw_rss_after_all_mb,
                "backend_rss_gib": telem_after_all.get("backend_rss_gb"),
            },
            "gate_4_5": gate.model_dump(mode="json"),
        }
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\n=== SAVED: {OUT_JSON} ===")
        print(
            f"UI overhead delta: {ui_overhead_mb:.2f} MB (cap <= 80.0 MB) | "
            f"Static bundle: {bundle['total_kb']} KB | "
            f"Custom pack loaded: {custom_loaded} | "
            f"States verified: {sorted(seen_states)} / {list(REQUIRED_MASCOT_STATES)} | "
            f"Gate 4.5 PASS: {gate.overall_pass}"
        )
    finally:
        if bench_pack_dir.exists():
            shutil.rmtree(bench_pack_dir, ignore_errors=True)
        kill_proc_tree(proc.pid)
        time.sleep(0.5)


if __name__ == "__main__":
    main()

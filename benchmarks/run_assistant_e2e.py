"""Live E2E everyday assistant test on qwen3.5-2b-mtp-q4 (default prompt, tools & auto search)."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
OUT_JSON = ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_assistant_e2e.json"
NADIA_EXE = ROOT / ".venv" / "Scripts" / "nadia.exe"
MODEL_ID = "qwen3.5-2b-mtp-q4"

TEST_QUERIES = [
    ("weather_madrid", "What is the current weather in Madrid?"),
    ("pugh_mcu", "What are Florence Pugh's MCU appearances?"),
    ("capabilities", "What can you do?"),
    ("time_now", "What time is it right now?"),
    ("unit_conv", "Convert 25 Celsius to Fahrenheit"),
    ("reminder_add", "Remind me to call mom tomorrow"),
    ("reminder_list", "List my reminders"),
    ("timer_set", "Set a timer for 5 minutes for tea"),
]


def _wait_health(url: str, timeout_s: float = 90.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    return False


def main() -> None:
    proc = subprocess.Popen(
        [
            str(NADIA_EXE), "serve", MODEL_ID,
            "--host", "127.0.0.1", "--port", "8080", "--backend-port", "8081",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    results: list[dict[str, Any]] = []
    try:
        if not _wait_health("http://127.0.0.1:8080/health", 90):
            raise RuntimeError("NADIA server did not become healthy")
        with httpx.Client(timeout=120.0) as client:
            health = client.get("http://127.0.0.1:8080/health").json()
            for key, prompt in TEST_QUERIES:
                t0 = time.perf_counter()
                resp = client.post(
                    "http://127.0.0.1:8080/v1/chat/completions",
                    json={
                        "model": MODEL_ID,
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": 192,
                        "temperature": 0.2,
                        "voice_mode": True,
                    },
                )
                resp.raise_for_status()
                body = resp.json()
                wall_ms = round((time.perf_counter() - t0) * 1000, 1)
                answer = str(
                    ((body.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                ).strip()
                tool_used = (body.get("nadia_tool_result") or {}).get("tool")
                sources = [s.get("title") for s in (body.get("nadia_sources") or [])]
                results.append({
                    "id": key,
                    "prompt": prompt,
                    "tool_used": tool_used,
                    "sources": sources,
                    "wall_ms": wall_ms,
                    "answer": answer,
                })
                print(
                    f"[{key}] tool={tool_used} sources={len(sources)} "
                    f"({wall_ms} ms): {answer[:140]}"
                )
        out = {"model_id": MODEL_ID, "health": health, "queries": results}
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(json.dumps(out, indent=2), encoding="utf-8")
        print(f"SAVED: {OUT_JSON}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main() or 0)

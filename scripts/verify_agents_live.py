"""Live verification harness for N.A.D.I.A. Phase 26 Autonomous Persona Agents.

Usage:
    python scripts/verify_agents_live.py --url http://127.0.0.1:8080
"""

from __future__ import annotations

import argparse
import sys
import time
from typing import Any

import httpx


def _wait_task(client: httpx.Client, task_id: str, timeout_s: float = 120.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        r = client.get(f"/nadia/ui/agents/tasks/{task_id}")
        r.raise_for_status()
        task = r.json().get("task") or {}
        if task.get("status") in {"completed", "failed", "cancelled"}:
            return task
        time.sleep(2.0)
    return {"id": task_id, "status": "timeout"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Live verify N.A.D.I.A. autonomous agents.")
    parser.add_argument("--url", default="http://127.0.0.1:8080", help="Gateway base URL.")
    parser.add_argument("--timeout", type=float, default=120.0, help="Per-task timeout seconds.")
    args = parser.parse_args()

    results: list[tuple[str, bool, str]] = []
    with httpx.Client(base_url=args.url.rstrip("/"), timeout=60.0) as client:
        # 1. Ensure core test specialists are enabled
        for spec_id in ("research-expert", "docker-expert", "nadia-dev", "teaching-assistant"):
            client.post(
                f"/nadia/ui/agents/catalog/{spec_id}/install",
                json={"include_side_agents": False},
            )

        # 2. Research Expert (Scout) background report generation
        r_scout = client.post(
            "/nadia/ui/agents/tasks",
            json={
                "agent_id": "research-expert",
                "title": "Live Quantization Brief",
                "prompt": (
                    "Summarize why Q4_K_M quantization and q8_0 KV cache help 8 GB laptops "
                    "run local LLMs, and save a structured research report."
                ),
            },
        )
        t_scout = _wait_task(client, r_scout.json()["task"]["id"], timeout_s=args.timeout)
        has_report = any(a.get("kind") == "report" for a in (t_scout.get("artifacts") or []))
        results.append((
            "Scout (research-expert) report",
            t_scout.get("status") == "completed" and has_report,
            f"status={t_scout.get('status')} artifacts={len(t_scout.get('artifacts') or [])}",
        ))

        # 3. Docker Expert (Docky) compose draft
        r_dock = client.post(
            "/nadia/ui/agents/tasks",
            json={
                "agent_id": "docker-expert",
                "title": "Live Mealie Compose",
                "prompt": "Draft a safe loopback Docker Compose file for mealie using your tool.",
            },
        )
        t_dock = _wait_task(client, r_dock.json()["task"]["id"], timeout_s=args.timeout)
        results.append((
            "Docky (docker-expert) compose",
            t_dock.get("status") == "completed"
            and "docker_draft_compose" in (t_dock.get("tool_calls") or []),
            f"status={t_dock.get('status')} tools={t_dock.get('tool_calls')}",
        ))

        # 4. N.A.D.I.A. Developer (Byte) custom tool creation
        r_byte = client.post(
            "/nadia/ui/agents/tasks",
            json={
                "agent_id": "nadia-dev",
                "title": "Live Widget Check",
                "prompt": "List the available dashboard widgets using list_dashboard_widgets.",
            },
        )
        t_byte = _wait_task(client, r_byte.json()["task"]["id"], timeout_s=args.timeout)
        results.append((
            "Byte (nadia-dev) widgets",
            t_byte.get("status") == "completed"
            and "list_dashboard_widgets" in (t_byte.get("tool_calls") or []),
            f"status={t_byte.get('status')} tools={t_byte.get('tool_calls')}",
        ))

        # 5. Teaching Assistant (Pebble) interactive quiz
        r_peb = client.post(
            "/nadia/ui/agents/tasks",
            json={
                "agent_id": "teaching-assistant",
                "title": "Live Flash Quiz",
                "prompt": "Use ask_user_question to quiz me on what RAM stands for.",
            },
        )
        t_peb = _wait_task(client, r_peb.json()["task"]["id"], timeout_s=args.timeout)
        results.append((
            "Pebble (teaching-assistant) quiz",
            t_peb.get("status") == "completed",
            f"status={t_peb.get('status')} tools={t_peb.get('tool_calls')}",
        ))

    failed = 0
    for name, ok, detail in results:
        tag = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        print(f"[{tag}] {name}: {detail}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

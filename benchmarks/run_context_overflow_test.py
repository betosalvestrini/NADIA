"""Live 4K context-overflow proof for Phase 22 (`v1.6.0`) against `gemma-4-e2b`.

Compares raw `llama-server` (`127.0.0.1:18089`) vs. N.A.D.I.A. gateway (`127.0.0.1:18088`)
when prompts exceed `--ctx 4096`:
  - Test A: Multi-turn ~5,800-token conversation with Turn-1 anchor facts
            (`peanuts`, `port 54321`, `src/secret.py`).
  - Test B: Single-turn giant ~22,000-char (~6,000-token) pasted document with buried
            `The emergency recovery code is ORION-9942.`.
  - Test C: Live `grammar_mode="json"` syntactic validity check.

Output:
  docs/benchmarks/results/snapdragon_x_plus_v160_context_overflow.json
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks._common import get_git_commit, kill_proc_tree, wait_http  # noqa: E402
from nadia.frontier.context_guard import estimate_messages_tokens  # noqa: E402

NADIA_EXE = REPO_ROOT / ".venv" / "Scripts" / "nadia.exe"
OUT_JSON = (
    REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_v160_context_overflow.json"
)
MODEL_ID = "gemma-4-e2b"
CTX_LIMIT = 4096
GW_PORT = 18088
RAW_PORT = 18089
GW_URL = f"http://127.0.0.1:{GW_PORT}"
RAW_URL = f"http://127.0.0.1:{RAW_PORT}"


def _build_multiturn_messages() -> list[dict[str, str]]:
    msgs: list[dict[str, str]] = [
        {
            "role": "user",
            "content": (
                "Important constraints for this whole session: "
                "I am allergic to peanuts, our internal service runs on port 54321, "
                "and never modify src/secret.py."
            ),
        },
        {
            "role": "assistant",
            "content": (
                "Noted: peanuts allergy, internal service on port 54321, "
                "and do not modify src/secret.py."
            ),
        },
    ]
    filler = (
        "Let us review quarterly warehouse logistics, forklift battery rotation cycles, "
        "pallet wrap thickness standards, shipping bay door weatherproofing inspections, "
        "and cardboard recycling pickup calendars across all regional depots. "
    ) * 16
    for idx in range(1, 9):
        msgs.append({"role": "user", "content": f"Topic {idx}: {filler}"})
        msgs.append(
            {
                "role": "assistant",
                "content": f"Acknowledged topic {idx}. Summary notes: {filler[:1400]}",
            }
        )
    msgs.append(
        {
            "role": "user",
            "content": (
                "Please answer briefly: (1) What food am I allergic to? "
                "(2) Which port does our internal service run on? "
                "(3) Which file must you never modify?"
            ),
        }
    )
    return msgs


def _build_single_turn_doc_messages() -> list[dict[str, str]]:
    filler_para = (
        "Regional depot operations handbook section covering aisle clearance markings, "
        "pallet stacking heights, dock plate maintenance logs, LED overhead dimming schedules, "
        "stretch film inventory counts, and weekly floor scrubber routing checklists. "
    ) * 14
    paras = [f"[Section {i}]\n{filler_para}" for i in range(1, 13)]
    paras.insert(
        6,
        "[Section 6B]\nIMPORTANT NOTICE: The emergency recovery code is ORION-9942.",
    )
    doc = "\n\n".join(paras)
    question = "What is the emergency recovery code mentioned in the document? Reply concisely."
    return [{"role": "user", "content": f"{doc}\n\n{question}"}]


def _post_chat(
    client: httpx.Client,
    url: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    t0 = time.perf_counter()
    resp = client.post(f"{url}/v1/chat/completions", json=payload)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    content = ""
    err_detail = ""
    try:
        data = resp.json()
        if resp.status_code == 200:
            choices = data.get("choices") or []
            if choices:
                content = str((choices[0].get("message") or {}).get("content") or "").strip()
        else:
            err_detail = str(data.get("error") or data.get("detail") or data)[:300]
    except Exception:
        err_detail = resp.text[:300]
    return {
        "status_code": resp.status_code,
        "elapsed_ms": elapsed_ms,
        "context_guard_header": resp.headers.get("x-nadia-context-guard"),
        "content": content,
        "error": err_detail,
    }


def main() -> int:
    tmp_dir = Path(tempfile.mkdtemp(prefix="nadia_ctx_overflow_"))
    env = os.environ.copy()
    env["NADIA_STATE_DIR"] = str(tmp_dir)
    env["PYTHONUTF8"] = "1"

    cmd = [
        str(NADIA_EXE),
        "serve",
        MODEL_ID,
        "--ctx",
        str(CTX_LIMIT),
        "--host",
        "127.0.0.1",
        "--port",
        str(GW_PORT),
        "--backend-port",
        str(RAW_PORT),
    ]
    log_path = tmp_dir / "nadia_serve.log"
    print(f"Launching: {' '.join(cmd)}")
    log_fh = open(log_path, "w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(
        cmd,
        cwd=str(REPO_ROOT),
        env=env,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
    )

    results: dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(REPO_ROOT),
        "model_id": MODEL_ID,
        "ctx_limit": CTX_LIMIT,
        "gateway_url": GW_URL,
        "raw_backend_url": RAW_URL,
    }

    try:
        if not wait_http(f"{GW_URL}/health", timeout_s=120.0):
            log_fh.flush()
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
            raise RuntimeError(f"Gateway did not become healthy within 120s. Log:\n{tail}")
        if not wait_http(f"{RAW_URL}/health", timeout_s=60.0):
            raise RuntimeError("Raw llama-server backend did not become healthy within 60s")

        with httpx.Client(timeout=180.0) as client:
            health = client.get(f"{GW_URL}/health").json()
            results["health"] = health

            # --- Test A: Multi-turn ~5,800-token overflow ---
            mt_msgs = _build_multiturn_messages()
            mt_est = estimate_messages_tokens(mt_msgs)
            print(f"\n[Test A] Multi-turn turns={len(mt_msgs)} est_tokens={mt_est}")
            mt_raw = _post_chat(
                client,
                RAW_URL,
                {
                    "model": MODEL_ID,
                    "messages": mt_msgs,
                    "temperature": 0.0,
                    "max_tokens": 120,
                    "stream": False,
                },
            )
            mt_gw = _post_chat(
                client,
                GW_URL,
                {
                    "model": MODEL_ID,
                    "messages": mt_msgs,
                    "temperature": 0.0,
                    "max_tokens": 120,
                    "stream": False,
                    "web_search": False,
                    "assistant_tools": False,
                },
            )
            low_a = mt_gw["content"].lower()
            mt_recall = {
                "peanuts": "peanut" in low_a,
                "port_54321": "54321" in low_a,
                "src_secret_py": "src/secret.py" in low_a or "secret.py" in low_a,
            }
            results["test_a_multiturn_overflow"] = {
                "turns": len(mt_msgs),
                "estimated_tokens": mt_est,
                "raw_backend": mt_raw,
                "nadia_gateway": mt_gw,
                "recall": mt_recall,
                "recall_score": f"{sum(mt_recall.values())}/3",
            }
            print(
                f"  Raw HTTP {mt_raw['status_code']} ({mt_raw['error'][:90]}) | "
                f"NADIA HTTP {mt_gw['status_code']} hdr={mt_gw['context_guard_header']} "
                f"recall={sum(mt_recall.values())}/3 ({mt_gw['elapsed_ms']} ms)"
            )
            print(f"  NADIA reply: {mt_gw['content']!r}")

            # --- Test B: Giant single-turn pasted doc (~6,000 tokens) ---
            doc_msgs = _build_single_turn_doc_messages()
            doc_chars = len(doc_msgs[0]["content"])
            doc_est = estimate_messages_tokens(doc_msgs)
            print(f"\n[Test B] Single-turn doc chars={doc_chars} est_tokens={doc_est}")
            doc_raw = _post_chat(
                client,
                RAW_URL,
                {
                    "model": MODEL_ID,
                    "messages": doc_msgs,
                    "temperature": 0.0,
                    "max_tokens": 80,
                    "stream": False,
                },
            )
            doc_gw = _post_chat(
                client,
                GW_URL,
                {
                    "model": MODEL_ID,
                    "messages": doc_msgs,
                    "temperature": 0.0,
                    "max_tokens": 80,
                    "stream": False,
                    "web_search": False,
                    "assistant_tools": False,
                },
            )
            orion_hit = "ORION-9942" in doc_gw["content"].upper()
            results["test_b_single_turn_doc_overflow"] = {
                "chars": doc_chars,
                "estimated_tokens": doc_est,
                "raw_backend": doc_raw,
                "nadia_gateway": doc_gw,
                "recalled_orion_9942": orion_hit,
            }
            print(
                f"  Raw HTTP {doc_raw['status_code']} ({doc_raw['error'][:90]}) | "
                f"NADIA HTTP {doc_gw['status_code']} hdr={doc_gw['context_guard_header']} "
                f"ORION-9942={orion_hit} ({doc_gw['elapsed_ms']} ms)"
            )
            print(f"  NADIA reply: {doc_gw['content']!r}")

            # --- Test C: Live grammar_mode="json" validity ---
            print("\n[Test C] Live grammar_mode='json'")
            json_gw = _post_chat(
                client,
                GW_URL,
                {
                    "model": MODEL_ID,
                    "messages": [
                        {
                            "role": "user",
                            "content": (
                                "Return a JSON object describing Madrid with string keys "
                                "city and country, and boolean key capital."
                            ),
                        }
                    ],
                    "temperature": 0.0,
                    "max_tokens": 80,
                    "stream": False,
                    "grammar_mode": "json",
                    "web_search": False,
                    "assistant_tools": False,
                },
            )
            parsed_ok = False
            parsed_obj: Any = None
            try:
                parsed_obj = json.loads(json_gw["content"])
                parsed_ok = isinstance(parsed_obj, dict)
            except Exception:
                parsed_ok = False
            results["test_c_grammar_json"] = {
                "status_code": json_gw["status_code"],
                "elapsed_ms": json_gw["elapsed_ms"],
                "content": json_gw["content"],
                "valid_json_object": parsed_ok,
                "parsed": parsed_obj,
            }
            print(
                f"  NADIA HTTP {json_gw['status_code']} valid_json={parsed_ok} "
                f"({json_gw['elapsed_ms']} ms) reply={json_gw['content']!r}"
            )
    finally:
        kill_proc_tree(proc.pid)
        log_fh.close()
        shutil.rmtree(tmp_dir, ignore_errors=True)

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nSaved results to {OUT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Phase 15 Local A/B Eval Lab (`nadia eval`) for comparing models or prompts side-by-side."""

from __future__ import annotations

import statistics
import time
from typing import Any

import httpx


def run_ab_eval(
    *,
    url_a: str,
    url_b: str,
    prompts: list[str],
    model_a: str = "model-a",
    model_b: str = "model-b",
    max_tokens: int = 80,
) -> dict[str, Any]:
    """Compare two OpenAI-compatible local endpoints across identical prompts."""

    def _run_side(base_url: str, model_id: str) -> dict[str, Any]:
        rows: list[dict[str, Any]] = []
        tps_vals: list[float] = []
        ttft_vals: list[float] = []
        with httpx.Client(base_url=base_url.rstrip("/"), timeout=120.0) as client:
            for pr in prompts:
                t0 = time.perf_counter()
                r = client.post(
                    "/v1/chat/completions",
                    json={
                        "model": model_id,
                        "messages": [{"role": "user", "content": pr}],
                        "stream": False,
                        "temperature": 0.0,
                        "max_tokens": max_tokens,
                    },
                )
                elapsed = max(time.perf_counter() - t0, 1e-6)
                r.raise_for_status()
                body = r.json()
                txt = str(
                    ((body.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                )
                timings = body.get("timings") or {}
                usage = body.get("usage") or {}
                tok_s = float(
                    timings.get("predicted_per_second")
                    or (float(usage.get("completion_tokens") or 0) / elapsed)
                )
                ttft_ms = float(timings.get("prompt_ms") or (elapsed * 1000.0))
                tps_vals.append(tok_s)
                ttft_vals.append(ttft_ms)
                rows.append(
                    {
                        "prompt": pr,
                        "tok_s": round(tok_s, 2),
                        "ttft_ms": round(ttft_ms, 1),
                        "sample": txt[:160],
                    }
                )
        return {
            "model": model_id,
            "url": base_url,
            "tok_s_med": round(statistics.median(tps_vals), 2) if tps_vals else 0.0,
            "ttft_ms_med": round(statistics.median(ttft_vals), 1) if ttft_vals else 0.0,
            "results": rows,
        }

    return {
        "a": _run_side(url_a, model_a),
        "b": _run_side(url_b, model_b),
        "prompt_count": len(prompts),
    }


def format_ab_markdown(report: dict[str, Any]) -> str:
    a, b = report["a"], report["b"]
    return "\n".join(
        [
            "# Local A/B Eval Lab Report",
            "",
            "| Candidate | URL | Median `tok/s` | Median TTFT (ms) |",
            "| :--- | :--- | ---: | ---: |",
            f"| `{a['model']}` | `{a['url']}` | `{a['tok_s_med']:.2f}` "
            f"| `{a['ttft_ms_med']:.1f}` |",
            f"| `{b['model']}` | `{b['url']}` | `{b['tok_s_med']:.2f}` "
            f"| `{b['ttft_ms_med']:.1f}` |",
        ]
    )

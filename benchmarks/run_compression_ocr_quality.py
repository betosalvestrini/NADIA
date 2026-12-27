"""Compare quality, recall & RAM across raw llama.cpp, Ollama, NADIA KV compression & OCR."""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx
import psutil
from nadia_vision import OpticalMemoryIndex, SubprocessOcrWorker, archive_conversation_turns

from nadia.bench.quality import run_quality_suite

ROOT = Path(__file__).resolve().parent.parent
OUT_JSON = (
    ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_compression_ocr_quality.json"
)
OLLAMA_EXE = Path.home() / ".nadia" / "tools" / "ollama" / "ollama.exe"
NADIA_EXE = ROOT / ".venv" / "Scripts" / "nadia.exe"
LLAMA_SERVER = (
    Path.home() / ".nadia" / "bin" / "ik_llama_opencl_adreno" / "llama-server.exe"
)
# Fall back to cpu llama-server if opencl path differs
LLAMA_CPU_CANDIDATES = [
    Path.home() / ".nadia" / "bin" / "ik_llama_cpu" / "llama-server.exe",
    Path.home() / ".nadia" / "bin" / "llama_cpp_cpu" / "llama-server.exe",
    LLAMA_SERVER,
]

MODEL_ID = "qwen3.5-2b-mtp-q4"
MODEL_GGUF = (
    Path.home() / ".nadia" / "models" / "Qwen3.5-2B-Q4_K_M.gguf"
)

TEN_FACTS = [
    ("early", "fact-1", "Project Atlas launch code is ATLAS-4821."),
    ("early", "fact-2", "Lead architect email is elena.ross@nadia.local."),
    ("early", "fact-3", "Primary database port is 5439."),
    ("early", "fact-4", "Quarterly budget cap is 48500 euros."),
    ("mid", "fact-5", "Backup vault region is eu-central-2."),
    ("mid", "fact-6", "Firmware version required is 3.14.7."),
    ("mid", "fact-7", "Warehouse locker number is B-204."),
    ("late", "fact-8", "Canary rollout percentage is 17 percent."),
    ("late", "fact-9", "On-call pager alias is ops-shiba."),
    ("late", "fact-10", "Client renewal date is October 19, 2027."),
]

RECALL_QUESTIONS = [
    ("ATLAS-4821", "What is the Project Atlas launch code?"),
    ("elena.ross@nadia.local", "What is the lead architect email?"),
    ("5439", "What is the primary database port?"),
    ("48500", "What is the quarterly budget cap?"),
    ("eu-central-2", "What is the backup vault region?"),
    ("3.14.7", "What firmware version is required?"),
    ("B-204", "What is the warehouse locker number?"),
    ("17", "What is the canary rollout percentage?"),
    ("ops-shiba", "What is the on-call pager alias?"),
    ("October 19", "What is the client renewal date?"),
]


def _find_model_gguf() -> Path:
    if MODEL_GGUF.is_file():
        return MODEL_GGUF
    for p in (Path.home() / ".nadia" / "models").rglob("*.gguf"):
        if "qwen3.5" in p.name.lower() or "qwen3_5" in p.name.lower():
            return p
    raise FileNotFoundError("Could not locate Qwen3.5-2B GGUF under ~/.nadia/models/")


def _find_llama_server() -> Path:
    for c in LLAMA_CPU_CANDIDATES:
        if c.is_file():
            return c
    for p in (Path.home() / ".nadia" / "bin").rglob("llama-server.exe"):
        return p
    raise FileNotFoundError("Could not locate llama-server.exe under ~/.nadia/bin/")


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


def _rss_gib(pid: int) -> float:
    try:
        proc = psutil.Process(pid)
        total = proc.memory_info().rss
        for child in proc.children(recursive=True):
            try:
                total += child.memory_info().rss
            except psutil.Error:
                pass
        return round(total / (1024**3), 3)
    except psutil.Error:
        return 0.0


def _build_filler_doc() -> str:
    filler = (
        "Routine engineering log entry: CPU temperature nominal, disk I/O steady, "
        "memory allocator operating within expected bounds on local laptop hardware. "
    )
    parts: list[str] = []
    for i, (_pos, _fid, fact) in enumerate(TEN_FACTS):
        parts.append(f"Note {i + 1}: {fact}")
        parts.append(filler * 2)
    return "\n".join(parts)


def _run_10fact_recall(base_url: str, model_id: str, doc: str) -> dict[str, Any]:
    prompt = (
        f"Memorize the following log entries:\n\n{doc}\n\n"
        "Answer each question briefly in one line each:\n"
        + "\n".join(f"{i+1}. {q}" for i, (_, q) in enumerate(RECALL_QUESTIONS))
    )
    t0 = time.perf_counter()
    with httpx.Client(timeout=180.0) as client:
        r = client.post(
            f"{base_url.rstrip('/')}/v1/chat/completions",
            json={
                "model": model_id,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 256,
                "temperature": 0.0,
                "web_search": False,
                "assistant_tools": False,
                "use_default_prompt": False,
            },
        )
        r.raise_for_status()
        body = r.json()
    wall_ms = round((time.perf_counter() - t0) * 1000, 1)
    text = str(((body.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    hits = [needle for needle, _ in RECALL_QUESTIONS if needle.lower() in text.lower()]
    return {
        "score": len(hits),
        "total": len(RECALL_QUESTIONS),
        "wall_ms": wall_ms,
        "missed": [n for n, _ in RECALL_QUESTIONS if n not in hits],
    }


def _run_optical_ocr_recall(base_url: str, model_id: str) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="nadia_ocr_q_") as td:
        idx = OpticalMemoryIndex(Path(td))
        page_bytes = []
        for _pos, fid, fact in TEN_FACTS:
            pages = archive_conversation_turns(
                idx,
                session_id="ocr-qbench",
                turns=f"Record {fid}: {fact}",
                turn_range="0-1",
                tags=[fid, "atlas", "log"],
                summary="",  # Deliberately blank summary -> forces real OCR extraction!
            )
            for p in pages:
                page_bytes.append(Path(p.image_path).stat().st_size)

        worker = SubprocessOcrWorker(engine="auto")
        ocr_hits = 0
        llm_hits = 0
        ocr_ms_vals: list[float] = []
        peak_ram_mb = 0.0
        max_leak_mb = 0.0
        with httpx.Client(timeout=120.0) as client:
            for (needle, question), (_pos, fid, _fact) in zip(
                RECALL_QUESTIONS, TEN_FACTS, strict=True
            ):
                pairs = idx.recall_with_ocr(fid, worker=worker, session_id="ocr-qbench", limit=1)
                extracted = pairs[0][1].extracted_text if pairs and pairs[0][1] else ""
                ocr_ms_vals.append(worker.last_elapsed_ms)
                t_mb = pairs[0][1].transient_ram_mb if pairs and pairs[0][1] else 0.0
                peak_ram_mb = max(peak_ram_mb, t_mb)
                max_leak_mb = max(max_leak_mb, worker.last_leaked_ram_mb)
                if needle.lower() in extracted.lower():
                    ocr_hits += 1
                resp = client.post(
                    f"{base_url.rstrip('/')}/v1/chat/completions",
                    json={
                        "model": model_id,
                        "messages": [
                            {
                                "role": "user",
                                "content": (
                                    f"Archived OCR snippet:\n{extracted}\n\n"
                                    f"Question: {question}\nGive only the exact value."
                                ),
                            }
                        ],
                        "max_tokens": 48,
                        "temperature": 0.0,
                        "web_search": False,
                        "assistant_tools": False,
                        "use_default_prompt": False,
                    },
                )
                resp.raise_for_status()
                ans = str(
                    ((resp.json().get("choices") or [{}])[0].get("message") or {}).get("content")
                    or ""
                )
                if needle.lower() in ans.lower():
                    llm_hits += 1
        return {
            "ocr_extraction_score": f"{ocr_hits}/{len(TEN_FACTS)}",
            "llm_qa_score": f"{llm_hits}/{len(TEN_FACTS)}",
            "avg_kb_per_page": round((sum(page_bytes) / max(len(page_bytes), 1)) / 1024, 2),
            "median_ocr_ms": round(statistics.median(ocr_ms_vals), 1) if ocr_ms_vals else 0.0,
            "peak_transient_ocr_ram_mb": round(peak_ram_mb, 2),
            "max_leaked_ram_mb": round(max_leak_mb, 2),
        }


def _stop_proc(proc: subprocess.Popen[Any] | None) -> None:
    if proc is None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=8)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def main() -> None:
    gguf = _find_model_gguf()
    llama_bin = _find_llama_server()
    doc = _build_filler_doc()
    report: dict[str, Any] = {
        "host": "Snapdragon X Plus (16 GB Win ARM64)",
        "model_id": MODEL_ID,
        "gguf": gguf.name,
        "results": {},
    }

    # 1. Raw llama.cpp baseline (f16 KV)
    print("[1/4] Raw llama.cpp (f16 KV)...")
    p_raw = subprocess.Popen(
        [
            str(llama_bin), "-m", str(gguf), "-c", "4096",
            "-ctk", "f16", "-ctv", "f16", "--host", "127.0.0.1", "--port", "8091",
            "--no-webui",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not _wait_health("http://127.0.0.1:8091/health", 90):
            raise RuntimeError("Raw llama-server did not start")
        raw_rss = _rss_gib(p_raw.pid)
        raw_q = run_quality_suite(
            "http://127.0.0.1:8091", MODEL_ID, config_label="raw_llama_f16", rss_gib=raw_rss
        )
        raw_rec = _run_10fact_recall("http://127.0.0.1:8091", MODEL_ID, doc)
        report["results"]["raw_llama_f16"] = {
            "quality": f"{raw_q.score}/{raw_q.total}",
            "loops": raw_q.degenerate_count,
            "tg_tok_s": raw_q.tg_tok_s_median,
            "rss_gib": raw_rss,
            "recall_10fact": raw_rec,
        }
        print("  raw_llama_f16:", report["results"]["raw_llama_f16"])
    finally:
        _stop_proc(p_raw)

    # 2. Ollama (same GGUF)
    print("[2/4] Ollama (same local GGUF)...")
    if OLLAMA_EXE.is_file():
        env = dict(os.environ)
        env["OLLAMA_HOST"] = "127.0.0.1:11434"
        p_ol = subprocess.Popen(
            [str(OLLAMA_EXE), "serve"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            if _wait_health("http://127.0.0.1:11434/api/tags", 30):
                with tempfile.NamedTemporaryFile("w", suffix=".Modelfile", delete=False) as mf:
                    mf.write(f"FROM {gguf}\nPARAMETER num_ctx 4096\n")
                    mf_path = Path(mf.name)
                try:
                    c_res = subprocess.run(
                        [str(OLLAMA_EXE), "create", "nadia-qbench", "-f", str(mf_path)],
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=180,
                        check=False,
                    )
                    if c_res.returncode == 0:
                        ol_q = run_quality_suite(
                            "http://127.0.0.1:11434",
                            "nadia-qbench",
                            config_label="ollama_same_gguf",
                        )
                        ol_rec = _run_10fact_recall("http://127.0.0.1:11434", "nadia-qbench", doc)
                        ol_rss = _rss_gib(p_ol.pid)
                        report["results"]["ollama_same_gguf"] = {
                            "quality": f"{ol_q.score}/{ol_q.total}",
                            "loops": ol_q.degenerate_count,
                            "tg_tok_s": ol_q.tg_tok_s_median,
                            "rss_gib": ol_rss,
                            "recall_10fact": ol_rec,
                        }
                    else:
                        report["results"]["ollama_same_gguf"] = {
                            "status": "create_failed",
                            "error": (c_res.stderr or c_res.stdout)[:300],
                        }
                finally:
                    mf_path.unlink(missing_ok=True)
                    subprocess.run(
                        [str(OLLAMA_EXE), "rm", "nadia-qbench"],
                        env=env,
                        capture_output=True,
                        check=False,
                    )
            else:
                report["results"]["ollama_same_gguf"] = {"status": "serve_timeout"}
        finally:
            _stop_proc(p_ol)
    else:
        report["results"]["ollama_same_gguf"] = {"status": "ollama_missing"}
    print("  ollama:", report["results"]["ollama_same_gguf"])

    # 3. NADIA (q4_0 KV + NKV3 zstd save/restore + Optical OCR recall)
    print("[3/4] NADIA (q4_0 KV + NKV3 zstd + Optical OCR)...")
    p_nd = subprocess.Popen(
        [
            str(NADIA_EXE), "serve", MODEL_ID,
            "--host", "127.0.0.1", "--port", "8080", "--backend-port", "8081",
            "--ctx", "4096", "--kv-quant", "q4_0",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not _wait_health("http://127.0.0.1:8080/health", 90):
            raise RuntimeError("NADIA gateway did not start")
        with httpx.Client(timeout=60.0) as client:
            telem = client.get("http://127.0.0.1:8080/nadia/telemetry").json()
        nd_rss = telem.get("backend_rss_gb") or telem.get("total_rss_gb")
        nd_q = run_quality_suite(
            "http://127.0.0.1:8080", MODEL_ID, config_label="nadia_q4_nkv3", rss_gib=nd_rss
        )
        nd_rec = _run_10fact_recall("http://127.0.0.1:8080", MODEL_ID, doc)

        # Save & restore via NKV3 zstd
        kv_stats: dict[str, Any] = {}
        with httpx.Client(timeout=120.0) as client:
            s_resp = client.post("http://127.0.0.1:8080/nadia/sessions/qbench-nkv3/save?codec=lossless&compression=zstd")
            if s_resp.status_code == 200:
                st = s_resp.json().get("stats", {})
                r_resp = client.post("http://127.0.0.1:8080/nadia/sessions/qbench-nkv3/restore")
                kv_stats = {
                    "method": st.get("method"),
                    "ratio": st.get("compression_ratio"),
                    "raw_mib": round(float(st.get("raw_bytes", 0)) / (1024**2), 2),
                    "compressed_mib": round(float(st.get("compressed_bytes", 0)) / (1024**2), 2),
                    "restore_status": r_resp.status_code,
                    "decompress_ms": (
                        r_resp.json().get("decompress_ms") if r_resp.status_code == 200 else None
                    ),
                }
                client.delete("http://127.0.0.1:8080/nadia/sessions/qbench-nkv3")

        # 4. Optical PNG + live OCR recall through same running NADIA server
        print("[4/4] Optical PNG Archive + Live OCR recall...")
        ocr_res = _run_optical_ocr_recall("http://127.0.0.1:8080", MODEL_ID)
        report["results"]["nadia_q4_nkv3"] = {
            "quality": f"{nd_q.score}/{nd_q.total}",
            "loops": nd_q.degenerate_count,
            "tg_tok_s": nd_q.tg_tok_s_median,
            "rss_gib": nd_rss,
            "recall_10fact": nd_rec,
            "kv_persistence_nkv3": kv_stats,
        }
        report["results"]["nadia_optical_ocr"] = ocr_res
    finally:
        _stop_proc(p_nd)

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"SAVED: {OUT_JSON}")
    print(json.dumps(report["results"], indent=2))


if __name__ == "__main__":
    sys.exit(main() or 0)

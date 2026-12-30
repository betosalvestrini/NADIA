"""Phase 14 `nadia doctor` self-diagnostics & actionable repair checker."""

from __future__ import annotations

import os
import socket
import sys
from pathlib import Path
from typing import Any

import psutil
from nadia_compute import BackendManager, is_qnn_runtime_ready
from nadia_profiler import probe_hardware_cached

from nadia.docker_ops.monitor import check_docker_available
from nadia.rag.store import LocalDocIndex


def _port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.2)
        return s.connect_ex((host, port)) == 0


def run_doctor(*, nadia_home: Path | None = None) -> dict[str, Any]:
    """Run fast local diagnostics across runtime, hardware, storage, ports & integrations."""
    base = (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )
    checks: list[dict[str, str]] = []

    def _add(name: str, status: str, detail: str, fix: str = "") -> None:
        checks.append({"name": name, "status": status, "detail": detail, "fix": fix})

    # Python
    _add("python", "ok", f"Python {sys.version.split()[0]} ({sys.executable})")

    # Hardware & RAM
    prof = probe_hardware_cached()
    ram_status = "ok" if prof.available_ram_gb >= 1.5 else "warn"
    _add(
        "memory",
        ram_status,
        f"{prof.ram_tier.value} tier · {prof.available_ram_gb:.2f}/{prof.total_ram_gb:.2f} GB free",
        "Close heavy apps or click 'Free RAM' (hibernate) before loading >3B models."
        if ram_status == "warn"
        else "",
    )

    # Disk
    disk_status = "ok" if prof.free_disk_gb >= 5.0 else "warn"
    _add(
        "disk",
        disk_status,
        f"{prof.free_disk_gb:.1f} GB free ({prof.storage_class.value})",
        "Free disk space before downloading additional GGUF weights."
        if disk_status == "warn"
        else "",
    )

    # Backends
    bm = BackendManager()
    statuses = bm.status_all()
    avail_backends = [s.name for s in statuses if s.available]
    _add(
        "backends",
        "ok" if avail_backends else "warn",
        f"Available: {', '.join(avail_backends) or 'none'}",
        "Run 'nadia backend install ik_llama --prebuilt' to install a native runtime."
        if not avail_backends
        else "",
    )

    # QNN runtime (informational)
    qnn_ok, qnn_msg = is_qnn_runtime_ready()
    _add("qnn_npu", "ok" if qnn_ok else "info", qnn_msg)

    # Ports
    p8080 = _port_in_use(8080)
    _add(
        "port_8080",
        "info" if p8080 else "ok",
        "8080 is currently listening (gateway may already be running)."
        if p8080
        else "8080 is free.",
    )

    # Stale .tmp files
    stale_tmp = list(base.glob("*.tmp*")) if base.is_dir() else []
    _add(
        "stale_tmp",
        "warn" if stale_tmp else "ok",
        f"{len(stale_tmp)} stale temp file(s) in {base}",
        "Remove leftover *.tmp* files if no save is in progress." if stale_tmp else "",
    )

    # SQLite FTS5 RAG DB
    try:
        st = LocalDocIndex().stats()
        _add(
            "rag_fts5",
            "ok",
            f"{st['total_docs']} docs / {st['total_chunks']} chunks ({st['db_size_kb']} KB)",
        )
    except Exception as exc:
        _add("rag_fts5", "warn", f"FTS5 check failed: {exc}")

    # Swap
    try:
        sw = psutil.swap_memory()
        sw_status = "warn" if sw.percent >= 85.0 else "ok"
        _add("swap", sw_status, f"{sw.percent:.1f}% swap used")
    except (RuntimeError, OSError):
        _add("swap", "info", "Swap counter unavailable (Windows PDH restriction).")

    # Docker
    d = check_docker_available(timeout_s=2.0)
    _add("docker", "ok" if d["running"] else "info", str(d["message"]))

    overall = "warn" if any(c["status"] == "warn" for c in checks) else "ok"
    return {"status": overall, "checks": checks}

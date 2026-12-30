"""Thin, timeout-guarded Docker CLI monitor & lifecycle runner (zero resident daemon)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from nadia.docker_ops.compose import default_stacks_dir

_SECRET_RE = re.compile(
    r"(?i)(token|password|secret|api[_-]?key|authorization)(\s*[:=]\s*)([^\s\"']+)"
)


def scrub_log_secrets(text: str) -> str:
    return _SECRET_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)


def check_docker_available(*, timeout_s: float = 5.0) -> dict[str, Any]:
    """Check whether Docker CLI and daemon/Compose are installed and reachable."""
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return {
            "installed": False,
            "running": False,
            "compose_available": False,
            "message": "Docker CLI not found in PATH. Install Docker Desktop or Docker Engine.",
        }
    try:
        info = subprocess.run(
            [docker_bin, "version", "--format", "{{.Server.Version}}"],
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        running = info.returncode == 0 and bool(info.stdout.strip())
        server_ver = info.stdout.strip() if running else None
    except Exception as exc:
        return {
            "installed": True,
            "running": False,
            "compose_available": False,
            "message": f"Docker check failed: {exc}",
        }
    try:
        comp = subprocess.run(
            [docker_bin, "compose", "version"],
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        compose_ok = comp.returncode == 0
    except Exception:
        compose_ok = False
    return {
        "installed": True,
        "running": running,
        "server_version": server_ver,
        "compose_available": compose_ok,
        "message": (
            f"Docker {server_ver} ready."
            if running
            else "Docker CLI found, but the Docker daemon is not running."
        ),
    }


def list_containers(*, all_containers: bool = True, timeout_s: float = 8.0) -> dict[str, Any]:
    """List Docker containers with optional CPU/RAM stats (zero permanent overhead)."""
    status = check_docker_available(timeout_s=min(timeout_s, 4.0))
    if not status["running"]:
        return {"docker": status, "containers": []}
    docker_bin = shutil.which("docker") or "docker"
    cmd = [docker_bin, "ps", "--format", "{{json .}}"]
    if all_containers:
        cmd.append("-a")
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
    except Exception as exc:
        return {"docker": {**status, "message": str(exc)}, "containers": []}
    if res.returncode != 0:
        return {"docker": status, "containers": [], "error": res.stderr.strip()[:240]}

    stats_map: dict[str, dict[str, str]] = {}
    try:
        st_res = subprocess.run(
            [docker_bin, "stats", "--no-stream", "--format", "{{json .}}"],
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        if st_res.returncode == 0:
            for ln in st_res.stdout.splitlines():
                ln = ln.strip()
                if not ln:
                    continue
                obj = json.loads(ln)
                cid = str(obj.get("ID") or obj.get("Name") or "")
                stats_map[cid] = {
                    "cpu": str(obj.get("CPUPerc") or "—"),
                    "mem": str(obj.get("MemUsage") or "—"),
                }
    except Exception:
        pass

    containers: list[dict[str, Any]] = []
    for ln in res.stdout.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            obj = json.loads(ln)
        except json.JSONDecodeError:
            continue
        cid = str(obj.get("ID") or "")
        st = stats_map.get(cid) or stats_map.get(str(obj.get("Names") or ""), {})
        containers.append(
            {
                "id": cid,
                "name": str(obj.get("Names") or ""),
                "image": str(obj.get("Image") or ""),
                "state": str(obj.get("State") or ""),
                "status": str(obj.get("Status") or ""),
                "ports": str(obj.get("Ports") or ""),
                "cpu": st.get("cpu", "—"),
                "mem": st.get("mem", "—"),
            }
        )
    return {"docker": status, "containers": containers}


def get_container_logs(
    container_id: str,
    *,
    tail: int = 80,
    timeout_s: float = 8.0,
) -> dict[str, Any]:
    """Return bounded, secret-scrubbed log tail for a Docker container."""
    safe_id = re.sub(r"[^A-Za-z0-9_.\-]", "", container_id.strip())
    if not safe_id:
        return {"ok": False, "logs": "", "error": "Invalid container id."}
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return {"ok": False, "logs": "", "error": "Docker CLI not installed."}
    try:
        res = subprocess.run(
            [docker_bin, "logs", "--tail", str(max(10, min(tail, 300))), safe_id],
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except Exception as exc:
        return {"ok": False, "logs": "", "error": str(exc)[:240]}
    combined = ((res.stdout or "") + ("\n" + res.stderr if res.stderr else "")).strip()
    return {
        "ok": res.returncode == 0,
        "container": safe_id,
        "logs": scrub_log_secrets(combined)[-6000:],
    }


def manage_docker_target(
    action: str,
    target: str,
    *,
    nadia_home: Path | None = None,
    timeout_s: float = 60.0,
) -> dict[str, Any]:
    """Run start/stop/restart on a container or up/down on a drafted Compose stack."""
    act = action.strip().lower()
    clean_target = re.sub(r"[^A-Za-z0-9_.\-]", "", target.strip())
    if act not in {"up", "down", "start", "stop", "restart"} or not clean_target:
        return {"ok": False, "error": f"Unsupported action '{action}' or target '{target}'."}
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return {"ok": False, "error": "Docker CLI not installed."}
    if act in {"up", "down"}:
        compose_file = default_stacks_dir(nadia_home) / clean_target / "docker-compose.yml"
        if not compose_file.is_file():
            return {"ok": False, "error": f"Compose draft not found: {compose_file}"}
        cmd = (
            [docker_bin, "compose", "-f", str(compose_file), "up", "-d"]
            if act == "up"
            else [docker_bin, "compose", "-f", str(compose_file), "down"]
        )
    else:
        cmd = [docker_bin, act, clean_target]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:240]}
    return {
        "ok": res.returncode == 0,
        "action": act,
        "target": clean_target,
        "output": scrub_log_secrets((res.stdout + "\n" + res.stderr).strip())[:2000],
    }

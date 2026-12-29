"""Pure-stdlib bounded LAN discovery for common self-hosted services (Phase 5)."""

from __future__ import annotations

import ipaddress
import re
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from nadia.tools.personal_tools import ToolExecutionResult

# Well-known self-hosted service fingerprints: (port, service_id, label, probe_path)
KNOWN_LAN_SERVICES: list[tuple[int, str, str, str]] = [
    (8123, "homeassistant", "Home Assistant", "/api/"),
    (11434, "ollama", "Ollama LLM Server", "/api/tags"),
    (8080, "nadia_or_llama", "N.A.D.I.A. / llama.cpp", "/health"),
    (3002, "sure", "Sure Finance (sure.am)", "/up"),
    (8096, "jellyfin", "Jellyfin Media", "/System/Info/Public"),
    (9000, "mealie", "Mealie Recipes", "/api/app/about"),
    (9925, "mealie", "Mealie Recipes", "/api/app/about"),
    (8000, "paperless-ngx", "Paperless-ngx", "/api/"),
    (5678, "n8n", "n8n Automations", "/healthz"),
    (80, "pihole_or_web", "Web / Pi-hole / Nextcloud", "/admin/api.php"),
]

_IPV4_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")


def _local_subnet_prefix() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))
            local_ip = s.getsockname()[0]
        net = ipaddress.ip_network(f"{local_ip}/24", strict=False)
        return str(net.network_address).rsplit(".", 1)[0]
    except OSError:
        return None


def _arp_subnet_hosts(prefix: str) -> list[str]:
    """Read active LAN neighbor IPs inside `{prefix}.1..254` from OS ARP cache."""
    raw = ""
    linux_arp = Path("/proc/net/arp")
    if linux_arp.is_file():
        try:
            raw = linux_arp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            raw = ""
    else:
        try:
            res = subprocess.run(
                ["arp", "-a"],
                capture_output=True,
                text=True,
                timeout=2.0,
            )
            raw = res.stdout or ""
        except (OSError, subprocess.SubprocessError):
            raw = ""

    seen: set[str] = set()
    for match in _IPV4_RE.findall(raw):
        if match.startswith(f"{prefix}."):
            last_octet = int(match.rsplit(".", 1)[1])
            if 1 <= last_octet <= 254:
                seen.add(match)
    return sorted(seen, key=lambda ip: int(ip.rsplit(".", 1)[1]))


def _probe_port(host: str, port: int, timeout_s: float) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout_s):
            return True
    except OSError:
        return False


def discover_lan_services(
    *,
    hosts: list[str] | None = None,
    services: list[tuple[int, str, str, str]] | None = None,
    timeout_s: float = 0.2,
    max_hosts: int = 254,
    max_workers: int = 128,
) -> list[dict[str, Any]]:
    """Scan active ARP neighbors (or full /24 fallback) for common self-hosted services."""
    targets = list(hosts) if hosts is not None else []
    if not targets:
        prefix = _local_subnet_prefix()
        if prefix:
            arp_hosts = _arp_subnet_hosts(prefix)
            if arp_hosts:
                targets = sorted(set(arp_hosts) | {"127.0.0.1"})
            else:
                targets = [f"{prefix}.{i}" for i in range(1, min(max_hosts + 1, 255))]
        else:
            targets = ["127.0.0.1"]

    fingerprints = services if services is not None else KNOWN_LAN_SERVICES
    found: list[dict[str, Any]] = []
    jobs = [(h, p, sid, label, path) for h in targets for (p, sid, label, path) in fingerprints]
    with ThreadPoolExecutor(max_workers=min(max_workers, max(1, len(jobs)))) as pool:
        futs = {
            pool.submit(_probe_port, h, p, timeout_s): (h, p, sid, label, path)
            for (h, p, sid, label, path) in jobs
        }
        for fut in as_completed(futs):
            if fut.result():
                h, p, sid, label, path = futs[fut]
                found.append(
                    {
                        "service_id": sid,
                        "label": label,
                        "host": h,
                        "port": p,
                        "base_url": f"http://{h}:{p}",
                        "probe_path": path,
                    }
                )
    found.sort(key=lambda x: (x["host"], x["port"]))
    return found


def discover_lan_services_tool(
    subnet_host: str = "",
    timeout_s: float = 0.25,
) -> ToolExecutionResult:
    """COLD tool wrapper for safe bounded LAN self-hosted service discovery."""
    hosts = [subnet_host.strip()] if subnet_host.strip() else None
    found = discover_lan_services(hosts=hosts, timeout_s=min(max(timeout_s, 0.1), 2.0))
    return ToolExecutionResult(
        tool="discover_lan_services",
        ok=True,
        summary=f"Discovered {len(found)} reachable LAN service(s).",
        data={"services": found},
    )

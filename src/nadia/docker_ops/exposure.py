"""Deterministic Safe Network Exposure Advisor for self-hosted Docker services."""

from __future__ import annotations

from typing import Any

from nadia.docker_ops.catalog import get_service_blueprint


def build_network_exposure_guide(
    service_id: str,
    *,
    port: int | None = None,
    lan_ip: str = "192.168.1.50",
) -> dict[str, Any]:
    """Explain safe loopback, LAN, HTTPS reverse-proxy, and VPN tunnel options."""
    svc = get_service_blueprint(service_id)
    name = svc.name if svc else service_id
    use_port = int(port or (svc.default_port if svc else 8080))
    return {
        "service": name,
        "service_id": service_id,
        "port": use_port,
        "recommended_default": "loopback",
        "warning": (
            f"Never forward port {use_port} directly on your router to the public internet over "
            "plain HTTP. Admin panels, API tokens, and passwords would be exposed unencrypted."
        ),
        "options": [
            {
                "id": "loopback",
                "title": "1. This Computer Only (Safest Default)",
                "risk": "very_low",
                "binding": f"127.0.0.1:{use_port}",
                "summary": (
                    f"Only programs on this machine (including N.A.D.I.A.) can reach {name}. "
                    "Zero LAN or internet exposure."
                ),
            },
            {
                "id": "lan_firewall",
                "title": "2. Home LAN Only + Firewall",
                "risk": "low",
                "binding": f"{lan_ip}:{use_port}",
                "summary": (
                    f"Accessible from phones/tablets on your home Wi-Fi at "
                    f"http://{lan_ip}:{use_port}. Allow TCP/{use_port} ONLY from your private "
                    "subnet (e.g., 192.168.1.0/24) in Windows Firewall / ufw."
                ),
            },
            {
                "id": "reverse_proxy",
                "title": "3. HTTPS Reverse Proxy (Caddy / Traefik)",
                "risk": "medium_managed",
                "binding": f"https://{service_id}.home.arpa → 127.0.0.1:{use_port}",
                "summary": (
                    "Terminates TLS certificates cleanly and keeps the container bound to "
                    "127.0.0.1. Recommended if you want browser logins, PWAs, or Vaultwarden."
                ),
            },
            {
                "id": "vpn_tunnel",
                "title": "4. Zero-Port-Forward Remote Access (Tailscale / WireGuard)",
                "risk": "low_remote",
                "binding": f"tailscale serve --bg http://127.0.0.1:{use_port}",
                "summary": (
                    f"Safest way to reach {name} away from home without opening any router ports. "
                    "Traffic stays end-to-end encrypted inside your private mesh VPN."
                ),
            },
        ],
    }

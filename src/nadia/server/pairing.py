"""Phase 17 pairing payload, LAN/Tailscale discovery helpers & client-caps parser."""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import ipaddress
import socket
from typing import Any
from urllib.parse import urlencode

import psutil
from pydantic import BaseModel, Field

PAIRING_PROTOCOL = "nadia-pair/v1"


class PairingPayload(BaseModel):
    """Structured pairing bundle scanned by Android/iOS or Desktop thin clients."""

    protocol: str = PAIRING_PROTOCOL
    device_name: str
    lan_url: str
    tailscale_url: str | None = None
    token: str = ""
    serve_only: bool = False
    model_id: str = "local"
    created_at: str = ""
    capabilities: list[str] = Field(
        default_factory=lambda: [
            "a2ui",
            "adaptive_memory",
            "web_cache",
            "offline_handbook",
            "serve_only",
        ]
    )

    def to_uri(self) -> str:
        params: dict[str, str] = {
            "url": self.lan_url,
            "name": self.device_name,
            "mode": "serve-only" if self.serve_only else "full",
            "model": self.model_id,
        }
        if self.tailscale_url:
            params["ts"] = self.tailscale_url
        if self.token:
            params["token"] = self.token
        return f"nadia://pair?{urlencode(params)}"


def detect_lan_ip() -> str:
    """Detect primary outbound LAN IPv4 address without sending any network packets."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return str(ip)
    except OSError:
        pass
    try:
        for addrs in psutil.net_if_addrs().values():
            for a in addrs:
                if a.family == socket.AF_INET and a.address:
                    if not a.address.startswith("127.") and not a.address.startswith("169.254."):
                        return str(a.address)
    except Exception:
        pass
    return "127.0.0.1"


def detect_tailscale_ip() -> str | None:
    """Return host Tailscale CGNAT IPv4 (100.64.0.0/10) if present."""
    cgnat = ipaddress.ip_network("100.64.0.0/10")
    try:
        for name, addrs in psutil.net_if_addrs().items():
            for a in addrs:
                if a.family != socket.AF_INET or not a.address:
                    continue
                try:
                    ip_obj = ipaddress.ip_address(a.address)
                except ValueError:
                    continue
                if ip_obj in cgnat or "tailscale" in name.lower():
                    return str(ip_obj)
    except Exception:
        return None
    return None


def parse_client_caps(header_value: str | None) -> dict[str, str]:
    """Parse `X-NADIA-Client-Caps: stt=device,tts=device,ui=remote,ocr=device`."""
    if not header_value:
        return {}
    caps: dict[str, str] = {}
    for part in str(header_value).split(","):
        item = part.strip()
        if not item or "=" not in item:
            continue
        k, v = item.split("=", 1)
        ck = k.strip().lower()[:24]
        cv = v.strip().lower()[:24]
        if ck and cv:
            caps[ck] = cv
    return caps


def build_pairing_payload(
    *,
    host: str = "127.0.0.1",
    port: int = 8080,
    token: str = "",
    device_name: str | None = None,
    serve_only: bool = False,
    model_id: str = "local",
) -> PairingPayload:
    """Build a complete pairing payload for a running or planned N.A.D.I.A. node."""
    clean_host = host.strip()
    if clean_host in {"", "0.0.0.0", "::"}:
        lan_ip = detect_lan_ip()
    else:
        lan_ip = clean_host
    lan_url = f"http://{lan_ip}:{int(port)}"
    ts_ip = detect_tailscale_ip()
    ts_url = f"http://{ts_ip}:{int(port)}" if ts_ip else None
    name = (device_name or socket.gethostname() or "N.A.D.I.A. Node").strip()
    return PairingPayload(
        device_name=name,
        lan_url=lan_url,
        tailscale_url=ts_url,
        token=token,
        serve_only=bool(serve_only),
        model_id=model_id,
        created_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    )


def render_pairing_svg(payload: PairingPayload) -> str:
    """Render a real SVG QR code via optional `segno`/`qrcode`, else a deterministic SVG card."""
    uri = payload.to_uri()
    try:
        import segno  # type: ignore[import-not-found]

        qr = segno.make(uri, micro=False)
        return str(qr.svg_inline(scale=5, dark="#1b1410", light="#fbf3e8"))
    except Exception:
        pass
    try:
        import io

        import qrcode  # type: ignore[import-not-found]
        import qrcode.image.svg  # type: ignore[import-not-found]

        img = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage)
        buf = io.BytesIO()
        img.save(buf)
        return buf.getvalue().decode("utf-8", errors="replace")
    except Exception:
        pass

    # Zero-dependency deterministic SVG pairing card (carries URI cleanly in data + caption).
    digest = hashlib.sha256(uri.encode("utf-8")).digest()
    cells = 11
    size = 18
    rects: list[str] = []
    for y in range(cells):
        for x in range(cells):
            is_finder = (
                (x < 3 and y < 3)
                or (x >= cells - 3 and y < 3)
                or (x < 3 and y >= cells - 3)
            )
            bit = (digest[(y * cells + x) % len(digest)] >> (x % 8)) & 1
            if is_finder or bit:
                rects.append(
                    f'<rect x="{16 + x * size}" y="{16 + y * size}" '
                    f'width="{size - 2}" height="{size - 2}" rx="3" fill="#e88235"/>'
                )
    w = 32 + cells * size
    safe_name = html.escape(payload.device_name[:32])
    safe_url = html.escape(payload.lan_url)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {w + 48}" '
        f'width="{w}" height="{w + 48}" data-nadia-pair-uri="{html.escape(uri)}">'
        f'<rect width="{w}" height="{w + 48}" rx="16" fill="#1b1410" stroke="#4a3629"/>'
        + "".join(rects)
        + f'<text x="{w // 2}" y="{w + 18}" text-anchor="middle" fill="#fbf3e8" '
        f'font-family="sans-serif" font-size="12" font-weight="600">{safe_name}</text>'
        + f'<text x="{w // 2}" y="{w + 36}" text-anchor="middle" fill="#c4ad98" '
        f'font-family="monospace" font-size="10">{safe_url}</text>'
        "</svg>"
    )


def render_pairing_terminal_box(payload: PairingPayload) -> str:
    """Format a clear terminal pairing summary for Android/iOS & Desktop thin clients."""
    uri = payload.to_uri()
    lines = [
        f"Device:      {payload.device_name}",
        f"Mode:        {'serve-only (headless LLM + tools)' if payload.serve_only else 'full'}",
        f"Model:       {payload.model_id}",
        f"LAN URL:     {payload.lan_url}",
    ]
    if payload.tailscale_url:
        lines.append(f"Tailscale:   {payload.tailscale_url}")
    if payload.token:
        masked = (
            payload.token[:6] + "..." + payload.token[-4:]
            if len(payload.token) > 12
            else "***"
        )
        lines.append(f"Token:       {masked} (full token embedded in pairing URI & /nadia/pair/qr)")
    lines.append(f"Pairing URI: {uri}")
    lines.append("QR SVG:      GET /nadia/pair/qr?format=svg")
    return "\n".join(lines)


def node_capabilities() -> dict[str, Any]:
    return {
        "a2ui": "a2ui/v1",
        "adaptive_memory": True,
        "web_cache": True,
        "offline_handbook": True,
        "client_caps_offload": True,
        "serve_only_supported": True,
    }

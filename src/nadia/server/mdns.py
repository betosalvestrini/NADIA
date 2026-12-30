"""Optional lightweight LAN mDNS beacon (`_nadia._tcp.local.`) for zero-config discovery."""

from __future__ import annotations

import socket
from typing import Any

from nadia.server.pairing import detect_lan_ip


class NadiaMdnsBeacon:
    """Publishes `_nadia._tcp.local.` via optional `zeroconf`; degrades cleanly to a no-op."""

    def __init__(
        self,
        *,
        name: str,
        port: int,
        version: str,
        serve_only: bool = False,
        model_id: str = "local",
    ) -> None:
        self.name = name
        self.port = int(port)
        self.version = version
        self.serve_only = bool(serve_only)
        self.model_id = model_id
        self.active = False
        self._zc: Any = None
        self._info: Any = None

    def start(self) -> bool:
        try:
            from zeroconf import ServiceInfo, Zeroconf  # type: ignore[import-not-found]
        except ImportError:
            self.active = False
            return False
        try:
            ip = detect_lan_ip()
            safe = "".join(ch if ch.isalnum() or ch in "- " else "" for ch in self.name).strip()
            svc_name = f"{safe or 'NADIA'}._nadia._tcp.local."
            props = {
                b"version": self.version.encode("utf-8"),
                b"serve_only": b"1" if self.serve_only else b"0",
                b"model": self.model_id.encode("utf-8"),
            }
            self._info = ServiceInfo(
                "_nadia._tcp.local.",
                svc_name,
                addresses=[socket.inet_aton(ip)],
                port=self.port,
                properties=props,
            )
            self._zc = Zeroconf()
            self._zc.register_service(self._info)
            self.active = True
            return True
        except Exception:
            self.stop()
            return False

    def stop(self) -> None:
        if self._zc is not None:
            try:
                if self._info is not None:
                    self._zc.unregister_service(self._info)
            except Exception:
                pass
            try:
                self._zc.close()
            except Exception:
                pass
        self._zc = None
        self._info = None
        self.active = False

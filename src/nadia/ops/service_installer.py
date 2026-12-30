"""Phase 14 OS service unit generators (systemd, Windows, launchd) & slim Docker templates."""

from __future__ import annotations

from pathlib import Path


def generate_service_template(kind: str, *, model_id: str = "gemma-4-e2b", port: int = 8080) -> str:
    """Emit an auto-restart OS service or slim Compose template without modifying host OS."""
    k = kind.strip().lower()
    if k == "systemd":
        return (
            "[Unit]\n"
            "Description=N.A.D.I.A. Local AI Gateway\n"
            "After=network.target\n\n"
            "[Service]\n"
            f"ExecStart=%h/.venv/bin/nadia serve {model_id} --host 127.0.0.1 --port {port}\n"
            "Restart=on-failure\n"
            "RestartSec=5\n\n"
            "[Install]\n"
            "WantedBy=default.target\n"
        )
    if k == "windows":
        return (
            "# Save as start-nadia.ps1 and register in Task Scheduler at user logon.\n"
            f"nadia serve {model_id} --host 127.0.0.1 --port {port}\n"
        )
    if k == "launchd":
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0"><dict>\n'
            "  <key>Label</key><string>ai.nadia.gateway</string>\n"
            "  <key>ProgramArguments</key><array>\n"
            f"    <string>nadia</string><string>serve</string><string>{model_id}</string>\n"
            f"    <string>--host</string><string>127.0.0.1</string>"
            f"<string>--port</string><string>{port}</string>\n"
            "  </array>\n"
            "  <key>RunAtLoad</key><true/>\n"
            "  <key>KeepAlive</key><true/>\n"
            "</dict></plist>\n"
        )
    if k == "docker":
        return (
            "services:\n"
            "  nadia:\n"
            "    image: python:3.12-slim\n"
            "    container_name: nadia-gateway\n"
            "    restart: unless-stopped\n"
            f'    ports:\n      - "127.0.0.1:{port}:{port}"\n'
            "    volumes:\n      - nadia_home:/root/.nadia\n"
            f'    command: ["nadia", "serve", "{model_id}", '
            f'"--host", "0.0.0.0", "--port", "{port}"]\n'
            "volumes:\n"
            "  nadia_home:\n"
        )
    raise ValueError(f"Unsupported template kind '{kind}'; use systemd|windows|launchd|docker.")


def export_service_template(
    kind: str,
    out_path: Path | str,
    *,
    model_id: str = "gemma-4-e2b",
    port: int = 8080,
) -> Path:
    content = generate_service_template(kind, model_id=model_id, port=port)
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target

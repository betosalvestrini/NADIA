"""Safe Docker Compose generator & static safety validator."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml

from nadia.docker_ops.catalog import DockerServiceBlueprint

_HOST_ROOT_RE = re.compile(r"^(?:/|[A-Za-z]:\\?)(?::|$)")


def default_stacks_dir(nadia_home: Path | None = None) -> Path:
    state_dir = os.environ.get("NADIA_STATE_DIR")
    if state_dir and nadia_home is None:
        return Path(state_dir) / "stacks"
    base = (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )
    return base / "stacks"


def generate_safe_compose(
    service: DockerServiceBlueprint,
    *,
    bind_host: str = "127.0.0.1",
    host_port: int | None = None,
    mem_limit_mb: int | None = None,
) -> str:
    """Emit a pinned-tag, loopback-default, memory-capped docker-compose.yml string."""
    safe_bind = bind_host.strip() or "127.0.0.1"
    port = int(host_port or service.default_port)
    cap_mb = int(mem_limit_mb or max(service.min_ram_mb, 128))
    env_map: dict[str, str] = dict(service.optional_env)
    for req_key in service.required_env:
        env_map.setdefault(req_key, f"${{{req_key}:-CHANGE_ME_BEFORE_START}}")

    svc_def: dict[str, Any] = {
        "image": service.image,
        "container_name": f"nadia-{service.id}",
        "restart": "unless-stopped",
        "ports": [f"{safe_bind}:{port}:{service.container_port}"],
        "volumes": list(service.volumes),
        "mem_limit": f"{cap_mb}m",
        "security_opt": ["no-new-privileges:true"],
    }
    if env_map:
        svc_def["environment"] = env_map
    compose_obj = {"services": {service.id: svc_def}}
    header = (
        f"# Generated safely by N.A.D.I.A. for {service.name}\n"
        f"# Default binding is loopback ({safe_bind}:{port}). See Safe Network Exposure Guide.\n"
    )
    return header + yaml.safe_dump(compose_obj, sort_keys=False)


def validate_compose_safety(yaml_text: str) -> list[str]:
    """Return a list of security/safety violations in a Compose YAML document."""
    issues: list[str] = []
    try:
        parsed = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        return [f"Invalid YAML: {exc}"]
    if not isinstance(parsed, dict):
        return ["Compose document must be a YAML mapping."]
    services = parsed.get("services")
    if not isinstance(services, dict) or not services:
        return ["Compose document must define at least one service."]

    for sname, sdef in services.items():
        if not isinstance(sdef, dict):
            continue
        image = str(sdef.get("image") or "").strip()
        if not image or image.endswith(":latest") or ":" not in image:
            issues.append(f"Service '{sname}' must use a pinned image tag (not ':latest').")
        if sdef.get("privileged") is True:
            issues.append(f"Service '{sname}' sets privileged: true (blocked).")
        if str(sdef.get("network_mode") or "").lower() == "host":
            issues.append(f"Service '{sname}' uses network_mode: host (unsafe default).")
        for vol in sdef.get("volumes") or []:
            v_str = str(vol).strip()
            host_src = v_str.split(":", 1)[0].strip()
            if _HOST_ROOT_RE.match(host_src) and not host_src.startswith("./"):
                # Allow named volumes and relative paths; reject bare "/" or "C:\"
                if host_src in {"/", "C:\\", "C:", "c:\\", "c:"}:
                    issues.append(f"Service '{sname}' mounts host root '{host_src}' (blocked).")
        if not sdef.get("mem_limit") and not sdef.get("deploy"):
            issues.append(f"Service '{sname}' has no explicit mem_limit cap.")
    return issues


def write_compose_draft(
    service: DockerServiceBlueprint,
    *,
    nadia_home: Path | None = None,
    bind_host: str = "127.0.0.1",
    host_port: int | None = None,
    mem_limit_mb: int | None = None,
) -> Path:
    """Write a validated docker-compose.yml draft under ~/.nadia/stacks/<id>/."""
    text = generate_safe_compose(
        service,
        bind_host=bind_host,
        host_port=host_port,
        mem_limit_mb=mem_limit_mb,
    )
    violations = validate_compose_safety(text)
    if violations:
        raise ValueError("Compose safety validation failed: " + "; ".join(violations))
    stack_dir = default_stacks_dir(nadia_home) / service.id
    stack_dir.mkdir(parents=True, exist_ok=True)
    compose_path = stack_dir / "docker-compose.yml"
    compose_path.write_text(text, encoding="utf-8")
    return compose_path

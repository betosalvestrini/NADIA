"""Guardrailed COLD tools for Phase 11 Guided Docker Service Setup & Monitoring."""

from __future__ import annotations

from nadia_profiler import probe_hardware_cached

from nadia.docker_ops import (
    DOCKER_SERVICE_CATALOG,
    build_network_exposure_guide,
    check_host_fit,
    get_service_blueprint,
    list_containers,
    manage_docker_target,
    write_compose_draft,
)
from nadia.tools.personal_tools import ToolExecutionResult


def docker_list_catalog() -> ToolExecutionResult:
    """List curated lightweight self-hosted Docker services with RAM/disk estimates."""
    prof = probe_hardware_cached()
    lines: list[str] = []
    items = []
    for svc in DOCKER_SERVICE_CATALOG:
        fit = check_host_fit(svc, prof)
        lines.append(
            f"- {svc.name} (`{svc.id}`, {svc.category}, ~{svc.min_ram_mb} MB RAM, "
            f"port {svc.default_port}, fit={fit['verdict']}): {svc.what_it_does}"
        )
        items.append({**svc.model_dump(mode="json"), "fit": fit})
    return ToolExecutionResult(
        tool="docker_list_catalog",
        summary="\n".join(lines),
        data={"services": items},
    )


def docker_explain_service(service_id: str) -> ToolExecutionResult:
    """Explain what a self-hosted service does, host RAM fit, and manual setup steps."""
    svc = get_service_blueprint(service_id)
    if svc is None:
        return ToolExecutionResult(
            tool="docker_explain_service",
            summary=(
                f"Unknown service '{service_id}'. Run docker_list_catalog to see curated options."
            ),
            ok=False,
        )
    prof = probe_hardware_cached()
    fit = check_host_fit(svc, prof)
    steps = "\n".join(f"  {i}. {s}" for i, s in enumerate(svc.manual_setup_steps, start=1))
    summary = (
        f"**{svc.name}** ({svc.category})\n"
        f"{svc.what_it_does}\n"
        f"- Image: `{svc.image}` | Default: `http://127.0.0.1:{svc.default_port}`\n"
        f"- Host fit: {fit['note']}\n"
        f"- Manual setup steps:\n{steps}"
    )
    return ToolExecutionResult(
        tool="docker_explain_service",
        summary=summary,
        data={"service": svc.model_dump(mode="json"), "fit": fit},
    )


def docker_draft_compose(
    service_id: str,
    bind_host: str = "127.0.0.1",
    host_port: int = 0,
) -> ToolExecutionResult:
    """Draft a safe pinned-tag, memory-capped docker-compose.yml (does not start it)."""
    svc = get_service_blueprint(service_id)
    if svc is None:
        return ToolExecutionResult(
            tool="docker_draft_compose",
            summary=f"Unknown service '{service_id}'.",
            ok=False,
        )
    path = write_compose_draft(svc, bind_host=bind_host, host_port=host_port or None)
    return ToolExecutionResult(
        tool="docker_draft_compose",
        summary=(
            f"Drafted safe Compose file for {svc.name} at `{path}` "
            f"(loopback default `{bind_host}:{host_port or svc.default_port}`, "
            f"mem_limit={svc.min_ram_mb}m). Review it before asking to run `up`."
        ),
        data={"service_id": svc.id, "compose_path": str(path)},
    )


def docker_manage_service(
    action: str,
    target: str,
    confirm: bool = False,
) -> ToolExecutionResult:
    """Manage Docker containers/stacks (up/down/start/stop/restart) with confirmation gate."""
    act = action.strip().lower()
    if not confirm:
        return ToolExecutionResult(
            tool="docker_manage_service",
            summary=(
                f"[CONFIRMATION REQUIRED] About to run `docker {act} {target}`. "
                "Ask the user to confirm explicitly, then retry with confirm=True."
            ),
            data={"confirmation_required": True, "action": act, "target": target},
            ok=False,
        )
    res = manage_docker_target(act, target)
    ok = bool(res.get("ok"))
    detail = res.get("output") or res.get("error") or ""
    return ToolExecutionResult(
        tool="docker_manage_service",
        summary=(f"Docker `{act} {target}` {'succeeded' if ok else 'failed'}: {detail}").strip(),
        data=res,
        ok=ok,
    )


def docker_list_containers() -> ToolExecutionResult:
    """List running and stopped Docker containers with CPU/RAM stats."""
    res = list_containers(all_containers=True)
    docker_info = res.get("docker") or {}
    if not docker_info.get("running"):
        return ToolExecutionResult(
            tool="docker_list_containers",
            summary=str(docker_info.get("message") or "Docker is not running."),
            data=res,
            ok=False,
        )
    containers = res.get("containers") or []
    if not containers:
        return ToolExecutionResult(
            tool="docker_list_containers",
            summary="Docker is running, with 0 containers.",
            data=res,
        )
    lines = [
        f"- {c['name']} ({c['image']}): {c['state']} | CPU {c['cpu']} "
        f"| MEM {c['mem']} | {c['ports']}"
        for c in containers
    ]
    return ToolExecutionResult(
        tool="docker_list_containers",
        summary="\n".join(lines),
        data=res,
    )


def docker_network_exposure_guide(service_id: str, port: int = 0) -> ToolExecutionResult:
    """Explain how to safely expose a self-hosted service on LAN or remotely."""
    guide = build_network_exposure_guide(service_id, port=port or None)
    opts = "\n".join(f"  {o['title']} (`{o['binding']}`): {o['summary']}" for o in guide["options"])
    return ToolExecutionResult(
        tool="docker_network_exposure_guide",
        summary=f"**Safe Exposure Guide for {guide['service']}**\n⚠️ {guide['warning']}\n{opts}",
        data=guide,
    )

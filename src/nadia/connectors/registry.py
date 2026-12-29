"""Sync declarative service connectors into ToolLifecycleManager as COLD tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nadia.connectors.runtime import execute_connector_action
from nadia.connectors.schema import ConnectorAction, ServiceConnectorManifest
from nadia.connectors.store import load_connectors
from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER, ToolLifecycleManager, ToolRiskTier
from nadia.tools.lifecycle import LazyToolSpec, ToolTemperature

_CONNECTOR_MODULE = "nadia.connectors.runtime"
_REGISTERED_BY_MANAGER: dict[int, set[str]] = {}


def _make_action_callable(
    manifest: ServiceConnectorManifest,
    action: ConnectorAction,
    state_dir: Path | None,
):
    def _invoke(**kwargs: Any):
        policy = kwargs.pop("policy", None)
        confirmed = bool(kwargs.pop("confirmed", False))
        return execute_connector_action(
            manifest,
            action,
            args=kwargs,
            policy=policy,
            confirmed=confirmed,
            state_dir=state_dir,
        )

    return _invoke


def sync_connectors_to_tool_manager(
    manager: ToolLifecycleManager | None = None,
    *,
    state_dir: Path | None = None,
) -> dict[str, Any]:
    """Refresh all enabled connector actions as COLD lazy-loaded tools."""
    mgr = manager if manager is not None else DEFAULT_TOOL_MANAGER
    mgr_id = id(mgr)
    prev = _REGISTERED_BY_MANAGER.get(mgr_id, set())
    for old_name in list(prev):
        mgr.unregister_spec(old_name)

    registered: set[str] = set()
    active_connectors = 0
    for manifest in load_connectors(state_dir):
        if not manifest.enabled or manifest.protocol != "rest":
            continue
        active_connectors += 1
        prefix = manifest.tool_prefix()
        cat_label = f"Service: {manifest.name}"
        for action in manifest.actions:
            tool_name = f"{prefix}_{action.name}"
            params_sig = ", ".join(p.name for p in action.params)
            risk = ToolRiskTier.SIDE_EFFECT if action.is_write else ToolRiskTier.READ_ONLY
            kw = sorted(
                {
                    manifest.id.lower(),
                    manifest.name.lower(),
                    action.name.replace("_", " "),
                    *(k.lower() for k in action.keywords),
                }
            )
            lazy = LazyToolSpec(
                name=tool_name,
                risk_tier=risk,
                temperature=ToolTemperature.COLD,
                module_path=_CONNECTOR_MODULE,
                attr_name="execute_connector_action",
                signature=f"{tool_name}({params_sig})",
                description=f"[{manifest.name} · {action.method}] {action.description}",
                keywords=kw,
                idle_ttl_s=90.0,
            )
            mgr.register_custom_spec(
                lazy,
                _make_action_callable(manifest, action, state_dir),
                category=cat_label,
            )
            registered.add(tool_name)

    _REGISTERED_BY_MANAGER[mgr_id] = registered
    return {
        "active_connectors": active_connectors,
        "registered_tools": len(registered),
        "tools": sorted(registered),
    }

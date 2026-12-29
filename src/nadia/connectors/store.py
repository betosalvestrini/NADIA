"""Atomic connector manifest store, local secret vault & starter blueprints."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from nadia.connectors.schema import (
    ConnectorAction,
    ConnectorAuth,
    ConnectorParam,
    ServiceConnectorManifest,
)


def _state_root(state_dir: Path | None = None) -> Path:
    if state_dir is not None:
        return Path(state_dir)
    override = os.environ.get("NADIA_STATE_DIR")
    if override:
        return Path(override)
    return Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))


def connectors_dir(state_dir: Path | None = None) -> Path:
    return _state_root(state_dir) / "connectors"


def _secrets_path(state_dir: Path | None = None) -> Path:
    return _state_root(state_dir) / "connector_secrets.json"


def _load_secrets(state_dir: Path | None = None) -> dict[str, str]:
    path = _secrets_path(state_dir)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_secrets(secrets: dict[str, str], state_dir: Path | None = None) -> None:
    path = _secrets_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(secrets, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def set_connector_secret(
    connector_id: str,
    secret_value: str,
    *,
    state_dir: Path | None = None,
) -> None:
    key = connector_id.strip().lower()
    secrets = _load_secrets(state_dir)
    clean = secret_value.strip()
    if clean:
        secrets[key] = clean
    else:
        secrets.pop(key, None)
    _save_secrets(secrets, state_dir)


def delete_connector_secret(connector_id: str, *, state_dir: Path | None = None) -> None:
    key = connector_id.strip().lower()
    secrets = _load_secrets(state_dir)
    if key in secrets:
        secrets.pop(key, None)
        _save_secrets(secrets, state_dir)


def resolve_connector_secret(
    auth: ConnectorAuth,
    *,
    connector_id: str = "",
    state_dir: Path | None = None,
) -> str:
    """Resolve secret from env var first, then restricted local connector_secrets.json."""
    if auth.secret_env:
        env_val = os.environ.get(auth.secret_env, "").strip()
        if env_val:
            return env_val
    secrets = _load_secrets(state_dir)
    if auth.secret_key and auth.secret_key in secrets:
        return secrets[auth.secret_key]
    if connector_id and connector_id.strip().lower() in secrets:
        return secrets[connector_id.strip().lower()]
    return ""


def has_connector_secret(
    auth: ConnectorAuth,
    *,
    connector_id: str = "",
    state_dir: Path | None = None,
) -> bool:
    if auth.kind == "none":
        return True
    return bool(resolve_connector_secret(auth, connector_id=connector_id, state_dir=state_dir))


def load_connectors(state_dir: Path | None = None) -> list[ServiceConnectorManifest]:
    root = connectors_dir(state_dir)
    if not root.is_dir():
        return []
    out: list[ServiceConnectorManifest] = []
    for fp in sorted(root.glob("*.json")):
        try:
            raw = json.loads(fp.read_text(encoding="utf-8"))
            out.append(ServiceConnectorManifest.model_validate(raw))
        except Exception:
            continue
    return out


def get_connector(
    connector_id: str,
    state_dir: Path | None = None,
) -> ServiceConnectorManifest | None:
    clean = connector_id.strip().lower()
    for c in load_connectors(state_dir):
        if c.id == clean:
            return c
    return None


def save_connector(
    manifest: ServiceConnectorManifest,
    *,
    state_dir: Path | None = None,
) -> Path:
    root = connectors_dir(state_dir)
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{manifest.id}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2),
        encoding="utf-8",
    )
    os.replace(tmp, path)
    return path


def delete_connector(connector_id: str, *, state_dir: Path | None = None) -> bool:
    clean = connector_id.strip().lower()
    path = connectors_dir(state_dir) / f"{clean}.json"
    existed = path.is_file()
    if existed:
        path.unlink()
    delete_connector_secret(clean, state_dir=state_dir)
    return existed


BUILTIN_BLUEPRINTS: dict[str, dict[str, Any]] = {
    "sure": {
        "id": "sure",
        "name": "Sure Finance",
        "description": "Self-hosted Sure (sure.am) personal finance API v1 (X-Api-Key auth).",
        "protocol": "rest",
        "base_url": "https://app.sure.am",
        "allow_lan": False,
        "allow_writes": False,
        "enabled": False,
        "openapi_url": "https://raw.githubusercontent.com/we-promise/sure/main/docs/api/openapi.yaml",
        "auth": {
            "kind": "header_env",
            "header_name": "X-Api-Key",
            "secret_env": "NADIA_SURE_API_KEY",
            "secret_key": "sure",
        },
        "actions": [
            ConnectorAction(
                name="list_accounts",
                method="GET",
                path="/api/v1/accounts",
                description="List all financial accounts and balances from Sure.",
                keywords=["sure", "accounts", "bank", "balance", "net worth", "finance"],
                response_extract="accounts",
            ).model_dump(mode="json"),
            ConnectorAction(
                name="get_balance_sheet",
                method="GET",
                path="/api/v1/balance_sheet",
                description="Get current balance sheet (assets, liabilities, net worth).",
                keywords=["sure", "balance sheet", "net worth", "assets", "liabilities"],
            ).model_dump(mode="json"),
            ConnectorAction(
                name="get_cash_flow",
                method="GET",
                path="/api/v1/cash_flow",
                description="Get income vs expenses cash flow summary.",
                keywords=["sure", "cash flow", "income", "spending", "expenses"],
            ).model_dump(mode="json"),
            ConnectorAction(
                name="list_budgets",
                method="GET",
                path="/api/v1/budgets",
                description="List budgets and spending targets from Sure.",
                keywords=["sure", "budget", "budgets", "spending limit"],
            ).model_dump(mode="json"),
            ConnectorAction(
                name="list_transactions",
                method="GET",
                path="/api/v1/transactions",
                description="List recent transactions from Sure.",
                keywords=["sure", "transactions", "spending", "purchases", "expenses"],
                params=[
                    ConnectorParam(name="page", location="query", param_type="integer"),
                    ConnectorParam(name="per_page", location="query", param_type="integer"),
                    ConnectorParam(name="start_date", location="query", param_type="string"),
                    ConnectorParam(name="end_date", location="query", param_type="string"),
                ],
                response_extract="transactions",
            ).model_dump(mode="json"),
            ConnectorAction(
                name="list_categories",
                method="GET",
                path="/api/v1/categories",
                description="List transaction categories from Sure.",
                keywords=["sure", "categories"],
            ).model_dump(mode="json"),
            ConnectorAction(
                name="list_merchants",
                method="GET",
                path="/api/v1/merchants",
                description="List merchants from Sure.",
                keywords=["sure", "merchants", "vendors"],
            ).model_dump(mode="json"),
            ConnectorAction(
                name="list_insights",
                method="GET",
                path="/api/v1/insights",
                description="Get financial insights generated by Sure.",
                keywords=["sure", "insights"],
            ).model_dump(mode="json"),
            ConnectorAction(
                name="get_usage",
                method="GET",
                path="/api/v1/usage",
                description="Get API usage stats and verify Sure API key connectivity.",
                keywords=["sure", "usage"],
            ).model_dump(mode="json"),
            ConnectorAction(
                name="create_transaction",
                method="POST",
                path="/api/v1/transactions",
                description="Create a new transaction in Sure (requires allow_writes=True).",
                keywords=["sure", "add transaction", "record expense", "log expense"],
                params=[
                    ConnectorParam(
                        name="account_id", location="body", param_type="string", required=True
                    ),
                    ConnectorParam(
                        name="date", location="body", param_type="string", required=True
                    ),
                    ConnectorParam(
                        name="amount", location="body", param_type="number", required=True
                    ),
                    ConnectorParam(
                        name="name", location="body", param_type="string", required=True
                    ),
                    ConnectorParam(name="notes", location="body", param_type="string"),
                ],
                requires_confirmation=True,
            ).model_dump(mode="json"),
            ConnectorAction(
                name="delete_transaction",
                method="DELETE",
                path="/api/v1/transactions/{id}",
                description="Delete a transaction in Sure (requires confirmation & allow_writes).",
                keywords=["sure", "delete transaction"],
                params=[
                    ConnectorParam(name="id", location="path", param_type="string", required=True)
                ],
                requires_confirmation=True,
            ).model_dump(mode="json"),
        ],
    },
    "firefly-iii": {
        "id": "firefly-iii",
        "name": "Firefly III",
        "description": "Self-hosted Firefly III personal finance REST API (Bearer PAT).",
        "protocol": "rest",
        "base_url": "http://firefly.local",
        "allow_lan": True,
        "allow_writes": False,
        "enabled": False,
        "auth": {
            "kind": "bearer_env",
            "secret_env": "NADIA_FIREFLY_TOKEN",
            "secret_key": "firefly-iii",
        },
        "actions": [
            ConnectorAction(
                name="list_accounts",
                method="GET",
                path="/api/v1/accounts",
                description="List Firefly III accounts.",
                keywords=["firefly", "accounts", "balance"],
                response_extract="data",
            ).model_dump(mode="json"),
            ConnectorAction(
                name="list_transactions",
                method="GET",
                path="/api/v1/transactions",
                description="List Firefly III transactions.",
                keywords=["firefly", "transactions", "expenses"],
                response_extract="data",
            ).model_dump(mode="json"),
            ConnectorAction(
                name="list_budgets",
                method="GET",
                path="/api/v1/budgets",
                description="List Firefly III budgets.",
                keywords=["firefly", "budgets"],
                response_extract="data",
            ).model_dump(mode="json"),
        ],
    },
    "mealie": {
        "id": "mealie",
        "name": "Mealie",
        "description": "Self-hosted Mealie recipe manager & meal planner (Bearer token).",
        "protocol": "rest",
        "base_url": "http://mealie.local",
        "allow_lan": True,
        "allow_writes": False,
        "enabled": False,
        "auth": {
            "kind": "bearer_env",
            "secret_env": "NADIA_MEALIE_TOKEN",
            "secret_key": "mealie",
        },
        "actions": [
            ConnectorAction(
                name="search_recipes",
                method="GET",
                path="/api/recipes",
                description="Search recipes stored in Mealie.",
                keywords=["mealie", "recipes", "recipe"],
                params=[ConnectorParam(name="search", location="query", param_type="string")],
                response_extract="items",
            ).model_dump(mode="json"),
            ConnectorAction(
                name="get_recipe",
                method="GET",
                path="/api/recipes/{slug}",
                description="Fetch a full recipe (ingredients + instructions) from Mealie.",
                keywords=["mealie", "recipe"],
                params=[
                    ConnectorParam(name="slug", location="path", param_type="string", required=True)
                ],
            ).model_dump(mode="json"),
            ConnectorAction(
                name="mealplan_today",
                method="GET",
                path="/api/households/mealplans/today",
                description="Get today's planned meals from Mealie.",
                keywords=["mealie", "meal plan", "dinner tonight"],
            ).model_dump(mode="json"),
        ],
    },
    "n8n": {
        "id": "n8n",
        "name": "n8n Automations",
        "description": (
            "Self-hosted n8n workflow webhook triggers (opt-in write with confirmation)."
        ),
        "protocol": "rest",
        "base_url": "http://n8n.local:5678",
        "allow_lan": True,
        "allow_writes": False,
        "enabled": False,
        "auth": {
            "kind": "header_env",
            "header_name": "X-N8N-API-KEY",
            "secret_env": "NADIA_N8N_API_KEY",
            "secret_key": "n8n",
        },
        "actions": [
            ConnectorAction(
                name="list_workflows",
                method="GET",
                path="/api/v1/workflows",
                description="List workflows in n8n.",
                keywords=["n8n", "workflows", "automation"],
                response_extract="data",
            ).model_dump(mode="json"),
            ConnectorAction(
                name="trigger_webhook",
                method="POST",
                path="/webhook/{hook_id}",
                description="Trigger an n8n webhook workflow (requires allow_writes & confirm).",
                keywords=["n8n", "trigger", "webhook"],
                params=[
                    ConnectorParam(
                        name="hook_id", location="path", param_type="string", required=True
                    ),
                    ConnectorParam(name="message", location="body", param_type="string"),
                ],
                requires_confirmation=True,
            ).model_dump(mode="json"),
        ],
    },
    "homeassistant": {
        "id": "homeassistant",
        "name": "Home Assistant",
        "description": "Self-hosted Home Assistant smart home REST API (Bearer token).",
        "protocol": "rest",
        "base_url": "http://homeassistant.local:8123",
        "allow_lan": True,
        "allow_writes": False,
        "enabled": False,
        "auth": {
            "kind": "bearer_env",
            "secret_env": "HA_TOKEN",
            "secret_key": "homeassistant",
        },
        "actions": [
            ConnectorAction(
                name="list_states",
                method="GET",
                path="/api/states",
                description="List all Home Assistant entity states.",
                keywords=["home assistant", "lights", "sensors", "states"],
            ).model_dump(mode="json"),
        ],
    },
    "jellyfin": {
        "id": "jellyfin",
        "name": "Jellyfin Media",
        "description": "Self-hosted Jellyfin media server (read-only API key).",
        "protocol": "rest",
        "base_url": "http://jellyfin.local:8096",
        "allow_lan": True,
        "allow_writes": False,
        "enabled": False,
        "auth": {
            "kind": "header_env",
            "header_name": "X-Emby-Token",
            "secret_env": "JELLYFIN_API_KEY",
            "secret_key": "jellyfin",
        },
        "actions": [
            ConnectorAction(
                name="system_info",
                method="GET",
                path="/System/Info/Public",
                description="Get Jellyfin server status.",
                keywords=["jellyfin", "media", "movies"],
            ).model_dump(mode="json"),
        ],
    },
    "pihole": {
        "id": "pihole",
        "name": "Pi-hole DNS",
        "description": "Self-hosted Pi-hole DNS blocker stats.",
        "protocol": "rest",
        "base_url": "http://pi.hole",
        "allow_lan": True,
        "allow_writes": False,
        "enabled": False,
        "auth": {"kind": "none"},
        "actions": [
            ConnectorAction(
                name="summary",
                method="GET",
                path="/admin/api.php?summary",
                description="Read Pi-hole blocking summary.",
                keywords=["pihole", "pi-hole", "dns", "ads"],
            ).model_dump(mode="json"),
        ],
    },
    "paperless-ngx": {
        "id": "paperless-ngx",
        "name": "Paperless-ngx",
        "description": "Self-hosted document archive & OCR search (Token auth).",
        "protocol": "rest",
        "base_url": "http://paperless.local:8000",
        "allow_lan": True,
        "allow_writes": False,
        "enabled": False,
        "auth": {
            "kind": "header_env",
            "header_name": "Authorization",
            "secret_env": "PAPERLESS_TOKEN",
            "secret_key": "paperless-ngx",
        },
        "actions": [
            ConnectorAction(
                name="list_documents",
                method="GET",
                path="/api/documents/",
                description="List archived documents in Paperless-ngx.",
                keywords=["paperless", "documents", "archive", "pdf"],
                response_extract="results",
            ).model_dump(mode="json"),
        ],
    },
    "nextcloud": {
        "id": "nextcloud",
        "name": "Nextcloud",
        "description": "Self-hosted Nextcloud files, status & CalDAV hub.",
        "protocol": "rest",
        "base_url": "http://nextcloud.local",
        "allow_lan": True,
        "allow_writes": False,
        "enabled": False,
        "auth": {
            "kind": "basic_env",
            "username_env": "NEXTCLOUD_USER",
            "secret_env": "NEXTCLOUD_APP_PASSWORD",
            "secret_key": "nextcloud",
        },
        "actions": [
            ConnectorAction(
                name="status",
                method="GET",
                path="/status.php",
                description="Check Nextcloud server status.",
                keywords=["nextcloud", "cloud", "files"],
            ).model_dump(mode="json"),
        ],
    },
}


def get_blueprint(
    blueprint_id: str,
    *,
    base_url: str | None = None,
    allow_lan: bool | None = None,
) -> ServiceConnectorManifest | None:
    clean = blueprint_id.strip().lower()
    raw = BUILTIN_BLUEPRINTS.get(clean)
    if raw is None:
        return None
    data = dict(raw)
    if base_url:
        data["base_url"] = base_url.strip().rstrip("/")
    if allow_lan is not None:
        data["allow_lan"] = allow_lan
    return ServiceConnectorManifest.model_validate(data)

"""Tests for Phase 7: 'Integrate Your Service' connector platform & discovery."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from fastapi import FastAPI
from starlette.requests import Request
from typer.testing import CliRunner

from nadia.cli import app as cli_app
from nadia.connectors.discovery import import_openapi_spec
from nadia.connectors.registry import sync_connectors_to_tool_manager
from nadia.connectors.runtime import execute_connector_action
from nadia.connectors.schema import (
    ConnectorAction,
    ConnectorAuth,
    ConnectorParam,
    ConnectorWidgetSpec,
    ServiceConnectorManifest,
)
from nadia.connectors.store import (
    get_connector,
    has_connector_secret,
    save_connector,
    set_connector_secret,
)
from nadia.server.routes_connectors import register_connector_routes
from nadia.tools.guardrails import execute_guarded_tool
from nadia.tools.lifecycle import ToolLifecycleManager
from nadia.tools.sandbox_tools import ToolPolicy, validate_connector_url

runner = CliRunner()


def _mock_request(method: str, path: str, body: dict[str, Any] | None = None) -> Request:
    raw = json.dumps(body or {}).encode("utf-8") if body is not None else b""

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": raw, "more_body": False}

    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "headers": [(b"content-type", b"application/json")],
        "query_string": b"",
    }
    return Request(scope, receive)


class _SureMockServer:
    """In-process mock Sure v1 API validating X-Api-Key auth and CRUD."""

    API_KEY = "sure-super-secret-token-xyz"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        server_ref = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send(self, code: int, payload: Any) -> None:
                data = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _auth_ok(self) -> bool:
                return self.headers.get("X-Api-Key") == server_ref.API_KEY

            def do_GET(self) -> None:  # noqa: N802
                server_ref.calls.append(("GET", self.path))
                if self.path == "/up":
                    self._send(200, {"status": "ok"})
                    return
                if not self._auth_ok():
                    self._send(401, {"error": "unauthorized"})
                    return
                if self.path.startswith("/api/v1/accounts"):
                    self._send(200, {"accounts": [{"id": "acc_1", "name": "Checking"}]})
                    return
                if self.path.startswith("/api/v1/large"):
                    self._send(200, {"blob": "x" * 300_000, "echo": server_ref.API_KEY})
                    return
                self._send(404, {"error": "not found"})

            def do_POST(self) -> None:  # noqa: N802
                server_ref.calls.append(("POST", self.path))
                if not self._auth_ok():
                    self._send(401, {"error": "unauthorized"})
                    return
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8") if length else "{}"
                body = json.loads(raw or "{}")
                self._send(201, {"created": True, "item": body, "key": server_ref.API_KEY})

            def do_DELETE(self) -> None:  # noqa: N802
                server_ref.calls.append(("DELETE", self.path))
                if not self._auth_ok():
                    self._send(401, {"error": "unauthorized"})
                    return
                self._send(200, {"deleted": True, "path": self.path})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> _SureMockServer:
        self.thread.start()
        return self

    def __exit__(self, *args: Any) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def test_schema_validation_and_defaults() -> None:
    m = ServiceConnectorManifest(
        id="sure-local",
        name="Sure",
        base_url="http://192.168.1.48:3002",
        auth=ConnectorAuth(kind="header_env", header_name="X-Api-Key", secret_env="SURE_API_KEY"),
    )
    assert m.enabled is False
    assert m.allow_writes is False
    summary = m.public_summary(has_secret=True)
    assert summary["auth"]["has_secret"] is True
    assert "secret" not in summary

    with pytest.raises(ValueError):
        ServiceConnectorManifest(id="../evil", name="Evil", base_url="http://example.com")
    with pytest.raises(ValueError):
        ConnectorAction(name="bad", method="GET", path="/api/../secret", description="Traversal")
    with pytest.raises(ValueError):
        ConnectorAuth(kind="header_env", secret_env="bad_lower_env")


def test_validate_connector_url_ssrf_and_pinning() -> None:
    base = "http://192.168.1.48:3002"
    assert validate_connector_url(f"{base}/api/v1/accounts", base, allow_lan=True)

    with pytest.raises(PermissionError):
        validate_connector_url(f"{base}/api/v1/accounts", base, allow_lan=False)
    with pytest.raises(PermissionError):
        validate_connector_url("http://192.168.1.99:3002/api/v1/accounts", base, allow_lan=True)
    with pytest.raises(PermissionError):
        validate_connector_url("http://192.168.1.48:8080/api/v1/accounts", base, allow_lan=True)
    with pytest.raises(PermissionError):
        validate_connector_url("https://192.168.1.48:3002/api/v1/accounts", base, allow_lan=True)

    # Cloud metadata & 0.0.0.0 are permanently blocked even when allow_lan=True.
    meta = "http://169.254.169.254"
    with pytest.raises(PermissionError):
        validate_connector_url(f"{meta}/latest/meta-data/", meta, allow_lan=True)
    zero = "http://0.0.0.0:3002"
    with pytest.raises(PermissionError):
        validate_connector_url(f"{zero}/up", zero, allow_lan=True)


def test_mock_sure_e2e_guards_and_secret_scrubbing(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("SURE_TEST_KEY", raising=False)

    with _SureMockServer() as srv:
        manifest = ServiceConnectorManifest(
            id="sure",
            name="Sure",
            base_url=srv.base_url,
            allow_lan=True,
            allow_writes=False,
            enabled=True,
            auth=ConnectorAuth(
                kind="header_env",
                header_name="X-Api-Key",
                secret_env="SURE_TEST_KEY",
            ),
            actions=[
                ConnectorAction(
                    name="list_accounts",
                    method="GET",
                    path="/api/v1/accounts",
                    description="List accounts",
                    keywords=["accounts", "balance"],
                ),
                ConnectorAction(
                    name="large_blob",
                    method="GET",
                    path="/api/v1/large",
                    description="Large payload",
                ),
                ConnectorAction(
                    name="create_tx",
                    method="POST",
                    path="/api/v1/transactions",
                    description="Create transaction",
                    params=[ConnectorParam(name="name", location="body", required=True)],
                ),
                ConnectorAction(
                    name="delete_tx",
                    method="DELETE",
                    path="/api/v1/transactions/{id}",
                    description="Delete transaction",
                    params=[ConnectorParam(name="id", location="path", required=True)],
                ),
            ],
        )
        save_connector(manifest, state_dir=tmp_path)
        set_connector_secret("sure", srv.API_KEY, state_dir=tmp_path)
        assert has_connector_secret(manifest.auth, connector_id="sure", state_dir=tmp_path)

        # Read succeeds with X-Api-Key
        res = execute_connector_action(manifest, manifest.actions[0], state_dir=tmp_path)
        assert res.ok is True
        assert "Checking" in res.summary

        # Large response truncated & secret scrubbed
        large = execute_connector_action(manifest, manifest.actions[1], state_dir=tmp_path)
        assert large.ok is True
        assert srv.API_KEY not in large.summary
        assert srv.API_KEY not in json.dumps(large.data)

        # Write blocked while allow_writes=False
        with pytest.raises(PermissionError):
            execute_connector_action(
                manifest, manifest.actions[2], {"name": "Coffee"}, state_dir=tmp_path
            )

        # Write allowed once allow_writes=True, secret scrubbed from output
        rw = manifest.model_copy(update={"allow_writes": True})
        wres = execute_connector_action(rw, rw.actions[2], {"name": "Coffee"}, state_dir=tmp_path)
        assert wres.ok is True
        assert srv.API_KEY not in wres.summary
        assert "***REDACTED***" in json.dumps(wres.data)

        # Delete requires confirmation before HTTP call is made
        dres = execute_connector_action(rw, rw.actions[3], {"id": "tx_1"}, state_dir=tmp_path)
        assert dres.ok is False
        assert "[CONFIRMATION REQUIRED]" in dres.summary
        assert not any(m == "DELETE" for m, _ in srv.calls)

        dres_ok = execute_connector_action(
            rw, rw.actions[3], {"id": "tx_1"}, confirmed=True, state_dir=tmp_path
        )
        assert dres_ok.ok is True
        assert any(m == "DELETE" and p == "/api/v1/transactions/tx_1" for m, p in srv.calls)

        # Audit log written via execute_guarded_tool without leaking secret
        save_connector(rw, state_dir=tmp_path)
        mgr = ToolLifecycleManager()
        sync_connectors_to_tool_manager(mgr, state_dir=tmp_path)
        pol = ToolPolicy(allow_side_effects=False)
        audit_path = pol.resolved_audit_path()
        guarded = execute_guarded_tool(
            "sure_create_tx", {"name": "Tea"}, policy=pol, manager=mgr
        )
        assert guarded.ok is True
        audit_text = audit_path.read_text(encoding="utf-8")
        assert "sure_create_tx" in audit_text
        assert srv.API_KEY not in audit_text


def test_openapi_import_detects_x_api_key_and_safe_defaults() -> None:
    yaml_spec = """
openapi: 3.0.3
info:
  title: Demo Finance
  version: 1.0.0
components:
  securitySchemes:
    apiKeyAuth:
      type: apiKey
      in: header
      name: X-Api-Key
paths:
  /api/v1/accounts:
    get:
      summary: List accounts
      operationId: listAccounts
  /api/v1/transactions:
    post:
      summary: Create transaction
      operationId: createTransaction
"""
    manifest, eps = import_openapi_spec(
        yaml_spec,
        service_id="demo-fin",
        base_url="http://192.168.1.48:3002",
        allow_lan=True,
    )
    assert manifest.enabled is False
    assert manifest.allow_writes is False
    assert manifest.auth.kind == "header_env"
    assert manifest.auth.header_name == "X-Api-Key"
    assert len(eps) == 2
    assert len(manifest.actions) >= 2


def test_hot_cold_lifecycle_zero_idle_bloat(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    m = ServiceConnectorManifest(
        id="sure",
        name="Sure",
        base_url="http://192.168.1.48:3002",
        allow_lan=True,
        enabled=True,
        actions=[
            ConnectorAction(
                name="list_accounts",
                method="GET",
                path="/api/v1/accounts",
                description="List bank accounts",
                keywords=["bank", "accounts"],
            )
        ],
    )
    save_connector(m, state_dir=tmp_path)
    mgr = ToolLifecycleManager()
    sync_connectors_to_tool_manager(mgr, state_dir=tmp_path)

    assert mgr.is_loaded("sure_list_accounts") is False
    idle_selected, _ = mgr.select_prompt_specs("what is the weather in madrid")
    assert "sure_list_accounts" not in {s.name for s in idle_selected}
    active_selected, _ = mgr.select_prompt_specs("show my bank accounts in sure")
    assert "sure_list_accounts" in {s.name for s in active_selected}

    fn = mgr.resolve_callable("sure_list_accounts")
    assert fn is not None
    assert mgr.is_loaded("sure_list_accounts") is True
    mgr.unload_all_cold()
    assert mgr.is_loaded("sure_list_accounts") is False


@pytest.mark.anyio
async def test_gateway_routes_and_cli(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    app = FastAPI()
    register_connector_routes(app)
    routes = {(next(iter(r.methods)), r.path): r.endpoint for r in app.routes if hasattr(r, "path")}

    with _SureMockServer() as srv:
        created = await routes[("POST", "/nadia/ui/connectors")](
            _mock_request(
                "POST",
                "/nadia/ui/connectors",
                {
                    "blueprint": "sure",
                    "base_url": srv.base_url,
                    "allow_lan": True,
                    "secret_value": srv.API_KEY,
                },
            )
        )
        assert created["connector"]["id"] == "sure"
        assert created["connector"]["auth"]["has_secret"] is True
        assert created["connector"]["enabled"] is False

        listed = await routes[("GET", "/nadia/ui/connectors")]()
        assert len(listed["connectors"]) == 1

        toggled = await routes[("POST", "/nadia/ui/connectors/{connector_id}/toggle")](
            "sure", _mock_request("POST", "/nadia/ui/connectors/sure/toggle", {"enabled": True})
        )
        assert toggled["connector"]["enabled"] is True

        tested = await routes[("POST", "/nadia/ui/connectors/{connector_id}/test")]("sure")
        assert tested["ok"] is True

        deleted = await routes[("DELETE", "/nadia/ui/connectors/{connector_id}")]("sure")
        assert deleted["status"] == "deleted"
        assert get_connector("sure", state_dir=tmp_path) is None

    # CLI smoke test
    assert runner.invoke(cli_app, ["connectors", "templates"]).exit_code == 0
    init_res = runner.invoke(
        cli_app,
        ["connectors", "init", "sure", "--base-url", "http://192.168.1.48:3002", "--allow-lan"],
    )
    assert init_res.exit_code == 0
    assert runner.invoke(cli_app, ["connectors", "list"]).exit_code == 0
    manifest_file = tmp_path / "connectors" / "sure.json"
    assert runner.invoke(cli_app, ["connectors", "validate", str(manifest_file)]).exit_code == 0
    assert runner.invoke(cli_app, ["connectors", "enable", "sure"]).exit_code == 0
    assert runner.invoke(cli_app, ["connectors", "disable", "sure"]).exit_code == 0
    assert runner.invoke(cli_app, ["connectors", "remove", "sure"]).exit_code == 0


@pytest.mark.anyio
async def test_connector_widget_card_in_ui_widgets(tmp_path, monkeypatch) -> None:
    from nadia.server.app import create_app

    monkeypatch.setenv("NADIA_HOME", str(tmp_path))
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("SURE_WIDGET_KEY", raising=False)

    with _SureMockServer() as srv:
        manifest = ServiceConnectorManifest(
            id="sure",
            name="Sure",
            base_url=srv.base_url,
            allow_lan=True,
            enabled=True,
            auth=ConnectorAuth(
                kind="header_env",
                header_name="X-Api-Key",
                secret_env="SURE_WIDGET_KEY",
            ),
            actions=[
                ConnectorAction(
                    name="list_accounts",
                    method="GET",
                    path="/api/v1/accounts",
                    description="List accounts",
                )
            ],
            widget=ConnectorWidgetSpec(
                enabled=True,
                action_name="list_accounts",
                title="Sure Accounts",
                value_path="accounts.0.name",
                refresh_s=60,
            ),
        )
        save_connector(manifest, state_dir=tmp_path)
        set_connector_secret("sure", srv.API_KEY, state_dir=tmp_path)

        app = create_app(upstream_url="http://127.0.0.1:18081")
        routes = {
            (next(iter(r.methods)), r.path): r.endpoint
            for r in app.routes
            if hasattr(r, "path")
        }
        payload = await routes[("GET", "/nadia/ui/widgets")]()
        cards = payload.get("connector_widgets") or []
        assert len(cards) == 1
        assert cards[0]["id"] == "sure"
        assert cards[0]["title"] == "Sure Accounts"
        assert cards[0]["value"] == "Checking"
        assert cards[0]["ok"] is True

        # Widget config endpoint
        w_res = await routes[("POST", "/nadia/ui/connectors/{connector_id}/widget")](
            "sure",
            _mock_request(
                "POST",
                "/nadia/ui/connectors/sure/widget",
                {
                    "enabled": False,
                    "action_name": "list_accounts",
                    "title": "Sure Cash",
                    "value_path": "accounts.0.name",
                    "refresh_s": 120,
                },
            ),
        )
        assert w_res["status"] == "ok"
        assert w_res["connector"]["widget"]["enabled"] is False
        assert w_res["connector"]["widget"]["title"] == "Sure Cash"

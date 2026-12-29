"""Strict Pydantic v2 schema for declarative N.A.D.I.A. service connectors."""

from __future__ import annotations

import re
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

_SAFE_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,28}$")
_SAFE_ACTION_RE = re.compile(r"^[a-z][a-z0-9_]{1,48}$")
_SAFE_PARAM_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_SAFE_ENV_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")


class ConnectorAuth(BaseModel):
    """Authentication descriptor (never stores plaintext secrets inside manifests)."""

    kind: Literal["none", "bearer_env", "header_env", "basic_env", "query_env"] = "none"
    header_name: str = "Authorization"
    query_param: str = "api_key"
    secret_env: str = ""
    secret_key: str = ""
    username_env: str = ""

    @field_validator("secret_env", "username_env")
    @classmethod
    def _validate_env_name(cls, v: str) -> str:
        clean = v.strip()
        if clean and not _SAFE_ENV_RE.match(clean):
            raise ValueError(
                f"Invalid env var name '{clean}': use UPPER_SNAKE_CASE (A-Z, 0-9, '_')."
            )
        return clean


class ConnectorParam(BaseModel):
    """Typed parameter definition for a connector action."""

    name: str
    location: Literal["path", "query", "body"] = "query"
    param_type: Literal["string", "number", "integer", "boolean"] = "string"
    required: bool = False
    description: str = ""

    @field_validator("name")
    @classmethod
    def _validate_param_name(cls, v: str) -> str:
        clean = re.sub(r"[^a-z0-9_]", "_", v.strip().lower()).strip("_")
        if not clean or not _SAFE_PARAM_RE.match(clean):
            raise ValueError(f"Invalid parameter name '{v}'.")
        return clean


class ConnectorAction(BaseModel):
    """Single allowlisted HTTP action exposed as a COLD lazy-loaded tool."""

    name: str
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    path: str
    description: str
    keywords: list[str] = Field(default_factory=list)
    params: list[ConnectorParam] = Field(default_factory=list)
    response_extract: str = ""
    summary_template: str = ""
    requires_confirmation: bool | None = None

    @field_validator("name")
    @classmethod
    def _validate_action_name(cls, v: str) -> str:
        clean = re.sub(r"[^a-z0-9_]", "_", v.strip().lower()).strip("_")
        if not _SAFE_ACTION_RE.match(clean):
            raise ValueError(
                f"Invalid action name '{v}': use lowercase snake_case (2-49 chars)."
            )
        return clean

    @field_validator("path")
    @classmethod
    def _validate_path(cls, v: str) -> str:
        clean = v.strip()
        if not clean.startswith("/"):
            raise ValueError(f"Connector action path '{clean}' must start with '/'.")
        if "://" in clean or "\\" in clean or ".." in clean.split("/"):
            raise ValueError(f"Unsafe connector action path '{clean}'.")
        return clean

    @property
    def is_write(self) -> bool:
        return self.method in {"POST", "PUT", "PATCH", "DELETE"}

    def needs_confirmation(self) -> bool:
        if self.requires_confirmation is not None:
            return self.requires_confirmation
        return self.method == "DELETE"


class ConnectorWidgetSpec(BaseModel):
    """Optional read-only Smart Dense Widget Grid metric card descriptor."""

    enabled: bool = False
    action_name: str = ""
    title: str = ""
    value_path: str = ""
    sub_path: str = ""
    refresh_s: int = Field(default=60, ge=15, le=3600)


class ServiceConnectorManifest(BaseModel):
    """Declarative connector manifest persisted under ~/.nadia/connectors/<id>.json."""

    id: str
    name: str
    description: str = ""
    protocol: Literal["rest", "mcp"] = "rest"
    base_url: str
    allow_lan: bool = False
    allow_writes: bool = False
    enabled: bool = False
    openapi_url: str = ""
    auth: ConnectorAuth = Field(default_factory=ConnectorAuth)
    actions: list[ConnectorAction] = Field(default_factory=list)
    widget: ConnectorWidgetSpec | None = None

    @field_validator("id")
    @classmethod
    def _validate_id(cls, v: str) -> str:
        clean = v.strip().lower().replace(" ", "-").replace("_", "-")
        if not _SAFE_ID_RE.match(clean):
            raise ValueError(
                f"Invalid connector id '{v}': use lowercase a-z, 0-9, '-', '_' (2-29 chars)."
            )
        return clean

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, v: str) -> str:
        clean = v.strip().rstrip("/")
        parsed = urlparse(clean)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            raise ValueError(f"Invalid connector base_url '{v}': must be http(s)://host[:port].")
        return clean

    def tool_prefix(self) -> str:
        return self.id.replace("-", "_")

    def public_summary(self, *, has_secret: bool = False) -> dict:
        """Return API-safe metadata without leaking any secret material."""
        read_count = sum(1 for a in self.actions if not a.is_write)
        write_count = sum(1 for a in self.actions if a.is_write)
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "protocol": self.protocol,
            "base_url": self.base_url,
            "allow_lan": self.allow_lan,
            "allow_writes": self.allow_writes,
            "enabled": self.enabled,
            "openapi_url": self.openapi_url,
            "auth": {
                "kind": self.auth.kind,
                "header_name": self.auth.header_name,
                "query_param": self.auth.query_param,
                "secret_env": self.auth.secret_env,
                "has_secret": has_secret,
            },
            "action_count": len(self.actions),
            "read_action_count": read_count,
            "write_action_count": write_count,
            "actions": [a.model_dump(mode="json") for a in self.actions],
            "widget": self.widget.model_dump(mode="json") if self.widget else None,
        }

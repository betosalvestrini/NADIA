"""Open self-hosted service connector platform ('Integrate Your Service')."""

from nadia.connectors.discovery import (
    KNOWN_SERVICE_OPENAPI_SPECS,
    build_connector_draft_prompt,
    discover_service_endpoints,
    import_openapi_spec,
)
from nadia.connectors.registry import sync_connectors_to_tool_manager
from nadia.connectors.runtime import execute_connector_action, test_connector
from nadia.connectors.schema import (
    ConnectorAction,
    ConnectorAuth,
    ConnectorParam,
    ConnectorWidgetSpec,
    ServiceConnectorManifest,
)
from nadia.connectors.store import (
    BUILTIN_BLUEPRINTS,
    delete_connector,
    delete_connector_secret,
    get_blueprint,
    get_connector,
    has_connector_secret,
    load_connectors,
    resolve_connector_secret,
    save_connector,
    set_connector_secret,
)

__all__ = [
    "BUILTIN_BLUEPRINTS",
    "KNOWN_SERVICE_OPENAPI_SPECS",
    "ConnectorAction",
    "ConnectorAuth",
    "ConnectorParam",
    "ConnectorWidgetSpec",
    "ServiceConnectorManifest",
    "build_connector_draft_prompt",
    "delete_connector",
    "delete_connector_secret",
    "discover_service_endpoints",
    "execute_connector_action",
    "get_blueprint",
    "get_connector",
    "has_connector_secret",
    "import_openapi_spec",
    "load_connectors",
    "resolve_connector_secret",
    "save_connector",
    "set_connector_secret",
    "sync_connectors_to_tool_manager",
    "test_connector",
]

"""Phase 9 Model Context Protocol (MCP) client and server."""

from nadia.mcp.client import call_mcp_tool, list_mcp_tools, mount_mcp_tools
from nadia.mcp.schema import (
    McpServerConfig,
    load_mcp_servers,
    remove_mcp_server,
    save_mcp_server,
)
from nadia.mcp.server import handle_jsonrpc_message, list_exposed_mcp_tools, serve_mcp_stdio

__all__ = [
    "McpServerConfig",
    "call_mcp_tool",
    "handle_jsonrpc_message",
    "list_exposed_mcp_tools",
    "list_mcp_tools",
    "load_mcp_servers",
    "mount_mcp_tools",
    "remove_mcp_server",
    "save_mcp_server",
    "serve_mcp_stdio",
]

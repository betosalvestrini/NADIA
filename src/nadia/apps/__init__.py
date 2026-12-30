"""Phase 19 Desktop (Tauri v2) & Mobile (Capacitor) thin-client sync and validation."""

from nadia.apps.sync import (
    detect_native_toolchains,
    sync_app_web_assets,
    validate_app_workspaces,
)

__all__ = [
    "detect_native_toolchains",
    "sync_app_web_assets",
    "validate_app_workspaces",
]

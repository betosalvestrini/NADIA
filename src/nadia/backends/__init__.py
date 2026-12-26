"""Layer 3 re-exports delegated to the standalone nadia-compute package."""

from nadia_compute import (
    BackendAdapter,
    BackendCapabilities,
    BackendLaunchSpec,
    BackendManager,
    BackendStatus,
    BeeBitAdapter,
    BitNetAdapter,
    IkLlamaAdapter,
    OpensetAdapter,
    QnnNpuAdapter,
    is_qnn_runtime_ready,
    run_qnn_prompt,
    stream_qnn_prompt,
    verify_qnn_htp_ep,
)

__all__ = [
    "BackendAdapter",
    "BackendCapabilities",
    "BackendLaunchSpec",
    "BackendManager",
    "BackendStatus",
    "BeeBitAdapter",
    "BitNetAdapter",
    "IkLlamaAdapter",
    "OpensetAdapter",
    "QnnNpuAdapter",
    "is_qnn_runtime_ready",
    "run_qnn_prompt",
    "stream_qnn_prompt",
    "verify_qnn_htp_ep",
]

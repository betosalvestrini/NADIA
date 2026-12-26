"""Native runtime backend adapters and registry manager."""

from nadia.backends.base import BackendAdapter, BackendStatus
from nadia.backends.bitnet import BitNetAdapter
from nadia.backends.ik_llama import IkLlamaAdapter
from nadia.backends.manager import BackendManager
from nadia.backends.openset import BeeBitAdapter, OpensetAdapter

__all__ = [
    "BackendAdapter",
    "BackendManager",
    "BackendStatus",
    "BeeBitAdapter",
    "BitNetAdapter",
    "IkLlamaAdapter",
    "OpensetAdapter",
]

"""Abstract interface for N.A.D.I.A. native inference backend adapters."""

from __future__ import annotations

import shutil
from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel

from nadia.hardware.models import HardwareProfile

if TYPE_CHECKING:
    from nadia.deploy.planner import DeploymentPlan


class BackendStatus(BaseModel):
    """Availability report for a registered backend adapter."""

    name: str
    upstream_repo: str
    binary_path: str | None = None
    available: bool = False
    description: str = ""
    build_requires: list[str] = []


class BackendAdapter(ABC):
    """Adapter encapsulating build flags and runtime CLI arguments for an engine."""

    name: str
    upstream_repo: str
    binary_names: tuple[str, ...]
    description: str = ""
    build_requires: tuple[str, ...] = ("git", "cmake")

    def find_binary(
        self,
        override_path: str | None = None,
        extra_dirs: list[Path] | None = None,
    ) -> str | None:
        """Locate an executable on PATH, in override_path, or in ~/.nadia/bin."""
        if override_path:
            candidate = Path(override_path)
            if candidate.exists():
                return str(candidate)

        for name in self.binary_names:
            found = shutil.which(name)
            if found:
                return found

        for folder in extra_dirs or []:
            if not folder.exists():
                continue
            for name in self.binary_names:
                for suffix in ("", ".exe"):
                    candidate = folder / f"{name}{suffix}"
                    if candidate.exists():
                        return str(candidate)
        return None

    @abstractmethod
    def cmake_build_commands(
        self,
        profile: HardwareProfile,
        source_dir: Path,
    ) -> list[list[str]]:
        """Return native source build command sequences tuned for profile."""

    @abstractmethod
    def build_server_cmd(
        self,
        plan: DeploymentPlan,
        profile: HardwareProfile,
        host: str = "127.0.0.1",
        port: int = 8080,
    ) -> tuple[list[str], dict[str, str]]:
        """Build (argv, env) to launch this backend as a local server."""

    @abstractmethod
    def build_chat_cmd(
        self,
        plan: DeploymentPlan,
        profile: HardwareProfile,
    ) -> tuple[list[str], dict[str, str]]:
        """Build (argv, env) to launch interactive terminal chat."""

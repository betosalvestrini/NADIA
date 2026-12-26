"""Registry and lifecycle manager for N.A.D.I.A. native backend binaries."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from nadia.backends.base import BackendAdapter, BackendStatus
from nadia.backends.bitnet import BitNetAdapter
from nadia.backends.ik_llama import IkLlamaAdapter
from nadia.backends.openset import BeeBitAdapter, OpensetAdapter
from nadia.hardware.models import HardwareProfile


def default_nadia_home() -> Path:
    return Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))


class BackendManager:
    """Discovers, registers, and builds upstream native inference runtimes."""

    def __init__(self, nadia_home: Path | None = None) -> None:
        self.home = nadia_home if nadia_home is not None else default_nadia_home()
        self.bin_dir = self.home / "bin"
        self.src_dir = self.home / "backends"
        self.registry_file = self.home / "backends.json"
        self._adapters: dict[str, BackendAdapter] = {
            "ik_llama": IkLlamaAdapter(),
            "bitnet": BitNetAdapter(),
            "openset": OpensetAdapter(),
            "beebit": BeeBitAdapter(),
        }

    def list_adapters(self) -> list[BackendAdapter]:
        return list(self._adapters.values())

    def get(self, name: str) -> BackendAdapter:
        key = name.strip().lower()
        if key not in self._adapters:
            valid = ", ".join(sorted(self._adapters))
            raise KeyError(f"Unknown backend '{name}'. Available backends: {valid}")
        return self._adapters[key]

    def _load_overrides(self) -> dict[str, str]:
        if not self.registry_file.exists():
            return {}
        try:
            data = json.loads(self.registry_file.read_text(encoding="utf-8"))
            return {str(k): str(v) for k, v in data.items()}
        except (json.JSONDecodeError, OSError):
            return {}

    def register_binary(self, name: str, binary_path: str) -> BackendStatus:
        """Persist a local prebuilt binary path for a named backend."""
        adapter = self.get(name)
        resolved = Path(binary_path).expanduser().resolve()
        if not resolved.exists():
            raise FileNotFoundError(f"Binary not found: {resolved}")

        self.home.mkdir(parents=True, exist_ok=True)
        overrides = self._load_overrides()
        overrides[adapter.name] = str(resolved)
        self.registry_file.write_text(json.dumps(overrides, indent=2), encoding="utf-8")

        return BackendStatus(
            name=adapter.name,
            upstream_repo=adapter.upstream_repo,
            binary_path=str(resolved),
            available=True,
            description=adapter.description,
            build_requires=list(adapter.build_requires),
        )

    def resolve_binary(self, name: str) -> str | None:
        adapter = self.get(name)
        overrides = self._load_overrides()
        return adapter.find_binary(
            override_path=overrides.get(adapter.name),
            extra_dirs=[self.bin_dir],
        )

    def status_all(self) -> list[BackendStatus]:
        overrides = self._load_overrides()
        statuses: list[BackendStatus] = []
        for adapter in self._adapters.values():
            found = adapter.find_binary(
                override_path=overrides.get(adapter.name),
                extra_dirs=[self.bin_dir],
            )
            statuses.append(
                BackendStatus(
                    name=adapter.name,
                    upstream_repo=adapter.upstream_repo,
                    binary_path=found,
                    available=found is not None,
                    description=adapter.description,
                    build_requires=list(adapter.build_requires),
                )
            )
        return statuses

    def select_backend(
        self,
        preferred: str,
        fallbacks: list[str] | None = None,
        override: str = "auto",
    ) -> tuple[BackendAdapter, str | None]:
        """Select the best available backend adapter, or preferred even if missing."""
        if override and override.lower() != "auto":
            adapter = self.get(override)
            return adapter, self.resolve_binary(adapter.name)

        candidates = [preferred, *(fallbacks or [])]
        for name in candidates:
            if name not in self._adapters:
                continue
            binary = self.resolve_binary(name)
            if binary is not None:
                return self._adapters[name], binary

        fallback_adapter = (
            self.get(preferred) if preferred in self._adapters else self.get("ik_llama")
        )
        return fallback_adapter, None

    def plan_source_install(
        self,
        name: str,
        profile: HardwareProfile,
    ) -> tuple[list[list[str]], list[str]]:
        """Return (commands, missing_tools) for building a backend from source."""
        adapter = self.get(name)
        target_dir = self.src_dir / adapter.name
        missing = [tool for tool in adapter.build_requires if shutil.which(tool) is None]
        cmds: list[list[str]] = []
        if not target_dir.exists():
            cmds.append(["git", "clone", "--depth", "1", adapter.upstream_repo, str(target_dir)])
        cmds.extend(adapter.cmake_build_commands(profile, target_dir))
        return cmds, missing

    def install_from_source(
        self,
        name: str,
        profile: HardwareProfile,
        dry_run: bool = False,
    ) -> list[str]:
        """Clone and compile a backend natively when required build tools exist."""
        cmds, missing = self.plan_source_install(name, profile)
        if dry_run:
            return [" ".join(cmd) for cmd in cmds]
        if missing:
            tools_str = ", ".join(missing)
            raise RuntimeError(
                f"Cannot build '{name}' from source because required tools are missing: "
                f"{tools_str}. Install them or register a prebuilt binary with "
                f"'nadia backend register {name} <path>'."
            )

        self.src_dir.mkdir(parents=True, exist_ok=True)
        executed: list[str] = []
        for cmd in cmds:
            proc = subprocess.run(cmd, check=False)
            if proc.returncode != 0:
                raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}")
            executed.append(" ".join(cmd))
        return executed

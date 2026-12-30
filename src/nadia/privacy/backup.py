"""Stdlib-only encrypted backup & restore (PBKDF2-HMAC-SHA256 + CTR-SHA256 + HMAC-SHA256)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import secrets
import zipfile
from pathlib import Path

_MAGIC = b"NBKP1"
_ITERATIONS = 120_000
_INCLUDE_GLOBS: tuple[str, ...] = (
    "ui_prefs.json",
    "profiles.json",
    "assistant_state.json",
    "calendar_sources.json",
    "mcp_servers.json",
    "custom_tools.json",
    "connectors/*.json",
    "agents/*.json",
    "mascots/*/mascot.json",
    "stacks/*/docker-compose.yml",
)


def _derive_keys(password: str, salt: bytes) -> tuple[bytes, bytes]:
    material = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, _ITERATIONS, dklen=64
    )
    return material[:32], material[32:]


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(8, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def _xor(data: bytes, key: bytes) -> bytes:
    return bytes(a ^ b for a, b in zip(data, key, strict=False))


def export_encrypted_backup(
    out_path: Path | str,
    password: str,
    *,
    nadia_home: Path | None = None,
) -> dict[str, object]:
    """Create a single authenticated encrypted archive of local N.A.D.I.A. config/data."""
    if len(password) < 6:
        raise ValueError("Backup passphrase must be at least 6 characters.")
    base = (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )
    buf = io.BytesIO()
    files_added: list[str] = []
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for pattern in _INCLUDE_GLOBS:
            for fp in sorted(base.glob(pattern)):
                if not fp.is_file():
                    continue
                rel = fp.relative_to(base).as_posix()
                zf.writestr(rel, fp.read_bytes())
                files_added.append(rel)
    plaintext = buf.getvalue()
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = _derive_keys(password, salt)
    ciphertext = _xor(plaintext, _keystream(enc_key, nonce, len(plaintext)))
    mac = hmac.new(mac_key, _MAGIC + salt + nonce + ciphertext, hashlib.sha256).digest()
    envelope = {
        "format": "NBKP1",
        "iterations": _ITERATIONS,
        "salt": base64.b64encode(salt).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "mac": base64.b64encode(mac).decode("ascii"),
        "payload": base64.b64encode(ciphertext).decode("ascii"),
        "files": len(files_added),
    }
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(envelope, indent=2), encoding="utf-8")
    return {"path": str(target), "files": files_added, "bytes": len(ciphertext)}


def restore_encrypted_backup(
    backup_path: Path | str,
    password: str,
    *,
    nadia_home: Path | None = None,
) -> dict[str, object]:
    """Authenticate, decrypt, and safely extract a N.A.D.I.A. backup archive."""
    src = Path(backup_path)
    env = json.loads(src.read_text(encoding="utf-8"))
    if env.get("format") != "NBKP1":
        raise ValueError("Unsupported backup format.")
    salt = base64.b64decode(env["salt"])
    nonce = base64.b64decode(env["nonce"])
    expected_mac = base64.b64decode(env["mac"])
    ciphertext = base64.b64decode(env["payload"])
    enc_key, mac_key = _derive_keys(password, salt)
    actual_mac = hmac.new(mac_key, _MAGIC + salt + nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(expected_mac, actual_mac):
        raise ValueError("Invalid passphrase or corrupted backup file.")
    plaintext = _xor(ciphertext, _keystream(enc_key, nonce, len(ciphertext)))

    base = (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )
    base_resolved = base.resolve()
    base_resolved.mkdir(parents=True, exist_ok=True)
    restored: list[str] = []
    with zipfile.ZipFile(io.BytesIO(plaintext), "r") as zf:
        for info in zf.infolist():
            dest = (base_resolved / info.filename).resolve()
            if base_resolved not in dest.parents:
                raise PermissionError(f"Unsafe backup path skipped: {info.filename}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(info.filename))
            restored.append(info.filename)
    return {"restored": restored, "count": len(restored), "target": str(base_resolved)}

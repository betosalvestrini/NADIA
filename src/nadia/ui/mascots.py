"""Mascot pack schema, built-in themes/accessories, discovery, sandboxed assets & prefs."""

from __future__ import annotations

import json
import logging
import os
import re
from enum import Enum
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, model_validator

logger = logging.getLogger(__name__)

_PACKS_DIR = Path(__file__).resolve().parent / "packs"
_SPECIALIST_PACKS_DIR = _PACKS_DIR / "specialists"
_ALLOWED_ASSET_EXTS: set[str] = {".png", ".webp", ".gif"}
_SAFE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,48}$")


class MascotState(str, Enum):
    """Reactive mascot animation states synced with chat, search, voice & idle."""

    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SEARCHING = "searching"
    SPEAKING = "speaking"
    SLEEP = "sleep"


REQUIRED_MASCOT_STATES: tuple[str, ...] = tuple(s.value for s in MascotState)


class MascotTheme(BaseModel):
    """Color palette driving the Companion UI CSS custom properties."""

    id: str
    name: str
    bg: str
    panel: str
    panel_alt: str
    accent: str
    accent_soft: str
    text: str
    muted: str
    border: str


BUILTIN_THEMES: list[MascotTheme] = [
    MascotTheme(
        id="pumpkin-spice-mochi",
        name="Pumpkin Spice Mochi",
        bg="#1b1410",
        panel="#261c16",
        panel_alt="#32251d",
        accent="#e88235",
        accent_soft="rgba(232, 130, 53, 0.18)",
        text="#fbf3e8",
        muted="#c4ad98",
        border="#4a3629",
    ),
    MascotTheme(
        id="vanilla-latte",
        name="Vanilla Latte",
        bg="#141316",
        panel="#1d1b20",
        panel_alt="#27242b",
        accent="#f2e4cf",
        accent_soft="rgba(242, 228, 207, 0.16)",
        text="#faf6ef",
        muted="#b9b0a3",
        border="#3a353e",
    ),
    MascotTheme(
        id="midnight-terminal",
        name="Midnight Terminal",
        bg="#0e141b",
        panel="#151f2b",
        panel_alt="#1d2b3b",
        accent="#4fd1c5",
        accent_soft="rgba(79, 209, 197, 0.16)",
        text="#e6f1f8",
        muted="#8da4b8",
        border="#293b4f",
    ),
    MascotTheme(
        id="matcha-sage",
        name="Matcha Sage",
        bg="#141a15",
        panel="#1d261f",
        panel_alt="#263329",
        accent="#95c97a",
        accent_soft="rgba(149, 201, 122, 0.16)",
        text="#edf5e8",
        muted="#a3b59b",
        border="#344638",
    ),
    MascotTheme(
        id="cyber-teal",
        name="Cyber Teal",
        bg="#0b1318",
        panel="#101d25",
        panel_alt="#172a36",
        accent="#38bdf8",
        accent_soft="rgba(56, 189, 248, 0.18)",
        text="#e8f7ff",
        muted="#8bb0c4",
        border="#244254",
    ),
    MascotTheme(
        id="paper-light",
        name="Paper Light",
        bg="#f7f2e8",
        panel="#fffdf8",
        panel_alt="#efe7d7",
        accent="#d97724",
        accent_soft="rgba(217, 119, 36, 0.14)",
        text="#2b2118",
        muted="#6e5a49",
        border="#dccdb8",
    ),
    MascotTheme(
        id="voyage-slate",
        name="Voyage Slate",
        bg="#1e2228",
        panel="#111318",
        panel_alt="#262b33",
        accent="#e06c75",
        accent_soft="rgba(224, 108, 117, 0.16)",
        text="#b9e6f4",
        muted="#7896a3",
        border="#2f4954",
    ),
]

BUILTIN_ACCESSORIES: list[dict[str, str]] = [
    {"id": "none", "name": "None"},
    {"id": "visor", "name": "Cyber Visor (Logo)"},
    {"id": "scarf", "name": "Cozy Scarf"},
    {"id": "glasses", "name": "Pixel Glasses"},
    {"id": "headphones", "name": "Headphones"},
    {"id": "crown", "name": "Mini Crown"},
    {"id": "bandana", "name": "Teal Bandana"},
]


class SpriteSheetState(BaseModel):
    """Row/frame slicing descriptor for sprite_sheet mascot packs."""

    row: int = Field(ge=0)
    frames: int = Field(ge=1)
    fps: float = Field(default=4.0, gt=0.1, le=30.0)


class SpriteSheetConfig(BaseModel):
    """Configuration for PNG/WebP/GIF sprite sheet packs."""

    image: str
    frame_width: int = Field(ge=8, le=512)
    frame_height: int = Field(ge=8, le=512)
    states: dict[str, SpriteSheetState]


class PixelGridConfig(BaseModel):
    """Crisp matrix-based pixel art descriptor rendered on HTML5 Canvas."""

    width: int = Field(ge=8, le=64)
    height: int = Field(ge=8, le=64)
    fps: dict[str, float] = Field(default_factory=dict)
    palette: dict[str, str]
    frames: dict[str, list[list[str]]]
    mouth_pixels: list[list[int]] = Field(default_factory=list)
    accessory_anchor: dict[str, list[int]] = Field(default_factory=dict)
    frame_offsets: dict[str, list[list[int]]] = Field(default_factory=dict)
    accessory_palette: dict[str, str] = Field(default_factory=dict)
    accessory_overlays: dict[str, list[str]] = Field(default_factory=dict)


class MascotPack(BaseModel):
    """Validated mascot pack definition (built-in or user-supplied)."""

    id: str
    name: str
    author: str = "Community"
    version: str = "1.0.0"
    description: str = ""
    builtin: bool = False
    persona_name: str = "Mochi"
    persona_prompt_addon: str = ""
    default_theme: str = "pumpkin-spice-mochi"
    default_accessory: str = "none"
    sprite_mode: Literal["pixel_grid", "sprite_sheet"]
    pixel_grid: PixelGridConfig | None = None
    sprite_sheet: SpriteSheetConfig | None = None
    pack_dir: str | None = Field(default=None, exclude=True)

    @model_validator(mode="after")
    def _validate_pack(self) -> MascotPack:
        if not _SAFE_ID_RE.match(self.id):
            raise ValueError(f"Invalid mascot id '{self.id}': use lowercase a-z, 0-9, '-', '_'.")
        if self.sprite_mode == "pixel_grid":
            if self.pixel_grid is None:
                raise ValueError("pixel_grid config required when sprite_mode='pixel_grid'.")
            missing = [s for s in REQUIRED_MASCOT_STATES if s not in self.pixel_grid.frames]
            if missing:
                raise ValueError(f"pixel_grid missing required state(s): {missing}")
            w, h = self.pixel_grid.width, self.pixel_grid.height
            for st_name, st_frames in self.pixel_grid.frames.items():
                if not st_frames:
                    raise ValueError(f"State '{st_name}' must contain at least 1 frame.")
                for fi, frame in enumerate(st_frames):
                    if len(frame) != h:
                        raise ValueError(
                            f"State '{st_name}' frame {fi} has {len(frame)} rows (expected {h})."
                        )
                    for ri, row in enumerate(frame):
                        if len(row) != w:
                            raise ValueError(
                                f"State '{st_name}' frame {fi} row {ri} has width {len(row)} "
                                f"(expected {w})."
                            )
            for acc_name, overlay in self.pixel_grid.accessory_overlays.items():
                if len(overlay) != h:
                    raise ValueError(
                        f"Accessory overlay '{acc_name}' has {len(overlay)} rows (expected {h})."
                    )
                for ri, row in enumerate(overlay):
                    if len(row) != w:
                        raise ValueError(
                            f"Accessory overlay '{acc_name}' row {ri} has width {len(row)} "
                            f"(expected {w})."
                        )
        else:
            if self.sprite_sheet is None:
                raise ValueError("sprite_sheet config required when sprite_mode='sprite_sheet'.")
            missing = [s for s in REQUIRED_MASCOT_STATES if s not in self.sprite_sheet.states]
            if missing:
                raise ValueError(f"sprite_sheet missing required state(s): {missing}")
            img = self.sprite_sheet.image
            if "/" in img or "\\" in img or ".." in img:
                raise ValueError("sprite_sheet.image must be a plain filename inside pack dir.")
            if Path(img).suffix.lower() not in _ALLOWED_ASSET_EXTS:
                raise ValueError(f"sprite_sheet.image extension not allowed: {img}")
        return self


class UiPreferences(BaseModel):
    """Persisted user customization preferences for the Companion UI."""

    mascot_id: str = "shiba-default"
    theme_id: str = "pumpkin-spice-mochi"
    accessory: str = "none"
    persona_name: str = "Mochi"
    persona_prompt_addon: str = ""
    auto_speak: bool = False
    voice_id: str = "auto"
    voice_gender: Literal["female", "male"] = "female"
    voice_speed: float = Field(default=1.0, ge=0.75, le=1.35)
    web_search_mode: str = "auto"
    optical_recall: bool = False
    optical_ocr: bool = False
    sleep_after_s: int = Field(default=90, ge=15, le=3600)
    widgets: list[str] = Field(
        default_factory=lambda: ["model_speed", "ram", "cpu", "calendar_next"]
    )
    widget_sizes: dict[str, dict[str, Any]] = Field(default_factory=dict)
    auto_sort_widgets: bool = True
    widget_location: str = ""
    disabled_tools: list[str] = Field(default_factory=list)
    right_dock_open: bool = True
    left_rail_collapsed: bool = False
    always_show_mascot: bool = True
    ui_tier: Literal["auto", "lite", "full"] = "auto"
    chat_companion_open: bool = True
    voice_silence_s: int = Field(default=5, ge=2, le=30)
    auto_compact_pct: int = Field(default=82, ge=50, le=95)
    allow_calendar_writes: bool = False
    barge_in_enabled: bool = True
    wake_word_phrase: str = "hey mochi"
    pii_redaction_enabled: bool = False
    learning_mode: Literal["ask", "auto", "off"] = "ask"
    capture_local_feedback: bool = False
    adaptive_tool_promotion: bool = False
    allow_idle_consolidation: bool = False
    web_cache_enabled: bool = True
    ui_mode: Literal["simple", "pro"] = "simple"
    onboarding_completed: bool = False
    deployment_role: Literal["companion", "rescue_serve_only", "remote_client"] = "companion"
    workload_profile: Literal["llm_only", "with_services"] = "llm_only"
    reserve_ram_gb: float = Field(default=0.0, ge=0.0, le=12.0)
    run_mode: Literal["full_simple", "full_pro", "lite", "serve", "headless"] = "full_simple"
    selected_model: str = ""


class CompanionUiGateResult(BaseModel):
    """Phase 4.5 acceptance gate evaluation record."""

    ui_overhead_mb: float
    max_overhead_mb: float = 80.0
    states_verified: list[str]
    missing_states: list[str]
    custom_pack_loaded: bool
    passed_memory_cap: bool
    passed_states: bool
    passed_custom_pack: bool
    overall_pass: bool
    notes: list[str] = Field(default_factory=list)


def evaluate_companion_ui_gate(
    ui_overhead_mb: float,
    states_verified: list[str],
    custom_pack_loaded: bool,
    max_overhead_mb: float = 80.0,
) -> CompanionUiGateResult:
    """Evaluate Phase 4.5 gate: <= 80 MB overhead, 6 synced states, custom pack load."""
    seen = {s.strip().lower() for s in states_verified}
    missing = [s for s in REQUIRED_MASCOT_STATES if s not in seen]
    passed_mem = ui_overhead_mb <= max_overhead_mb
    passed_states = len(missing) == 0
    passed_custom = bool(custom_pack_loaded)
    notes: list[str] = []
    if not passed_mem:
        notes.append(f"UI overhead {ui_overhead_mb:.2f} MB exceeded {max_overhead_mb:.1f} MB cap.")
    if not passed_states:
        notes.append(f"Missing verified states: {missing}.")
    if not passed_custom:
        notes.append("Custom mascot pack hot-load was not verified.")
    return CompanionUiGateResult(
        ui_overhead_mb=round(ui_overhead_mb, 2),
        max_overhead_mb=max_overhead_mb,
        states_verified=sorted(seen),
        missing_states=missing,
        custom_pack_loaded=passed_custom,
        passed_memory_cap=passed_mem,
        passed_states=passed_states,
        passed_custom_pack=passed_custom,
        overall_pass=(passed_mem and passed_states and passed_custom),
        notes=notes,
    )


def _default_nadia_home() -> Path:
    return Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))


def _default_mascots_dir(nadia_home: Path | None = None) -> Path:
    base = Path(nadia_home) if nadia_home is not None else _default_nadia_home()
    return base / "mascots"


def _parse_pack_file(path: Path, *, builtin: bool) -> MascotPack:
    raw_text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".yaml", ".yml"}:
        data = yaml.safe_load(raw_text)
    else:
        data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError(f"Expected object/mapping in {path.name}")
    data["builtin"] = builtin
    data["pack_dir"] = str(path.resolve().parent)
    return MascotPack.model_validate(data)


def validate_mascot_pack_file(path: Path) -> MascotPack:
    """Validate a standalone mascot.json or mascot.yaml pack manifest file."""
    target = Path(path).resolve()
    if not target.is_file():
        raise FileNotFoundError(f"Mascot pack manifest not found: {target}")
    pack = _parse_pack_file(target, builtin=False)
    if pack.sprite_mode == "sprite_sheet" and pack.sprite_sheet is not None:
        img_path = target.parent / pack.sprite_sheet.image
        if not img_path.is_file():
            raise FileNotFoundError(f"Referenced sprite sheet image missing: {img_path}")
    return pack


def discover_mascot_packs(
    mascots_dir: Path | None = None,
    *,
    nadia_home: Path | None = None,
    include_specialists: bool = False,
) -> list[MascotPack]:
    """Load built-in packs plus user packs from ~/.nadia/mascots/*/mascot.{json,yaml,yml}."""
    packs: dict[str, MascotPack] = {}
    if _PACKS_DIR.is_dir():
        for fp in sorted(_PACKS_DIR.glob("*.json")):
            try:
                p = _parse_pack_file(fp, builtin=True)
                packs[p.id] = p
            except Exception as exc:
                logger.warning("Failed to load built-in mascot pack %s: %s", fp, exc)
    if include_specialists and _SPECIALIST_PACKS_DIR.is_dir():
        for fp in sorted(_SPECIALIST_PACKS_DIR.glob("*.json")):
            try:
                p = _parse_pack_file(fp, builtin=True)
                packs[p.id] = p
            except Exception as exc:
                logger.warning("Failed to load specialist mascot pack %s: %s", fp, exc)

    user_dir = (
        Path(mascots_dir)
        if mascots_dir is not None
        else _default_mascots_dir(nadia_home)
    )
    if user_dir.is_dir():
        for sub in sorted(user_dir.iterdir()):
            if not sub.is_dir():
                continue
            manifest = next(
                (
                    sub / name
                    for name in ("mascot.json", "mascot.yaml", "mascot.yml")
                    if (sub / name).is_file()
                ),
                None,
            )
            if manifest is None:
                continue
            try:
                p = _parse_pack_file(manifest, builtin=False)
                packs[p.id] = p
            except Exception as exc:
                logger.warning("Skipping invalid custom mascot pack %s: %s", manifest, exc)

    # Sort with Mochi (shiba-default) first, Latte (shiba-latte) second, then custom packs.
    def _sort_key(p: MascotPack) -> tuple[int, str]:
        if p.id == "shiba-default":
            return (0, p.id)
        if p.id == "shiba-latte":
            return (1, p.id)
        return (2 if p.builtin else 3, p.name.lower())

    return sorted(packs.values(), key=_sort_key)


def discover_specialist_mascot_packs() -> list[MascotPack]:
    """Load the 17 Phase 23 on-demand specialist mascot packs (never loaded at idle startup)."""
    out: list[MascotPack] = []
    if not _SPECIALIST_PACKS_DIR.is_dir():
        return out
    for fp in sorted(_SPECIALIST_PACKS_DIR.glob("*.json")):
        try:
            out.append(_parse_pack_file(fp, builtin=True))
        except Exception as exc:
            logger.warning("Failed to load specialist mascot pack %s: %s", fp, exc)
    return out


def load_mascot_pack(
    pack_id: str,
    mascots_dir: Path | None = None,
    *,
    nadia_home: Path | None = None,
) -> MascotPack | None:
    target = pack_id.strip()
    for p in discover_mascot_packs(mascots_dir=mascots_dir, nadia_home=nadia_home):
        if p.id == target:
            return p
    if _SAFE_ID_RE.match(target):
        spec_path = _SPECIALIST_PACKS_DIR / f"{target}.json"
        if spec_path.is_file():
            try:
                return _parse_pack_file(spec_path, builtin=True)
            except Exception as exc:
                logger.warning("Failed to lazily load specialist pack %s: %s", spec_path, exc)
    return None


def resolve_pack_asset(
    pack_id: str,
    filename: str,
    mascots_dir: Path | None = None,
    *,
    nadia_home: Path | None = None,
) -> Path:
    """Safely resolve an image asset strictly inside a mascot pack directory."""
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        raise PermissionError(f"Unsafe mascot asset filename: '{filename}'")
    if Path(filename).suffix.lower() not in _ALLOWED_ASSET_EXTS:
        raise PermissionError(f"Disallowed mascot asset extension: '{filename}'")
    pack = load_mascot_pack(pack_id, mascots_dir=mascots_dir, nadia_home=nadia_home)
    if pack is None or not pack.pack_dir:
        raise FileNotFoundError(f"Mascot pack not found: '{pack_id}'")
    root = Path(pack.pack_dir).resolve()
    candidate = (root / filename).resolve()
    if root not in candidate.parents:
        raise PermissionError(f"Asset '{filename}' escapes pack directory.")
    if not candidate.is_file():
        raise FileNotFoundError(f"Asset '{filename}' not found in pack '{pack_id}'.")
    return candidate


_UI_PREFS_CACHE: dict[str, tuple[int, int, UiPreferences]] = {}


def load_ui_prefs(nadia_home: Path | None = None) -> UiPreferences:
    """Read saved Companion UI preferences (mtime_ns-cached) or return defaults."""
    base = Path(nadia_home) if nadia_home is not None else _default_nadia_home()
    prefs_path = base / "ui_prefs.json"
    key = str(prefs_path.resolve())
    try:
        st = prefs_path.stat()
    except OSError:
        _UI_PREFS_CACHE.pop(key, None)
        return UiPreferences()
    cached = _UI_PREFS_CACHE.get(key)
    if cached is not None and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
        return cached[2].model_copy(deep=True)
    try:
        raw = json.loads(prefs_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            parsed = UiPreferences.model_validate(raw)
            _UI_PREFS_CACHE[key] = (st.st_mtime_ns, st.st_size, parsed)
            return parsed.model_copy(deep=True)
    except (OSError, ValueError) as exc:
        logger.warning("Ignoring invalid ui_prefs.json: %s", exc)
    _UI_PREFS_CACHE.pop(key, None)
    return UiPreferences()


def save_ui_prefs(prefs: UiPreferences, nadia_home: Path | None = None) -> UiPreferences:
    """Atomically save Companion UI preferences to ui_prefs.json."""
    from nadia.state_io import atomic_write_json

    base = Path(nadia_home) if nadia_home is not None else _default_nadia_home()
    prefs_path = base / "ui_prefs.json"
    atomic_write_json(prefs_path, prefs.model_dump(mode="json"))
    key = str(prefs_path.resolve())
    try:
        st = prefs_path.stat()
        _UI_PREFS_CACHE[key] = (st.st_mtime_ns, st.st_size, prefs.model_copy(deep=True))
    except OSError:
        _UI_PREFS_CACHE.pop(key, None)
    return prefs


def scaffold_custom_mascot_pack(
    pack_id: str,
    name: str,
    mode: str = "pixel_grid",
    mascots_dir: Path | None = None,
    *,
    nadia_home: Path | None = None,
) -> Path:
    """Generate a ready-to-edit custom mascot pack directory under ~/.nadia/mascots/."""
    clean_id = pack_id.strip().lower()
    if not _SAFE_ID_RE.match(clean_id):
        raise ValueError(f"Invalid pack id '{pack_id}': use lowercase a-z, 0-9, '-', '_'.")
    resolved_mode = mode.strip().lower()
    if resolved_mode not in {"pixel_grid", "sprite_sheet"}:
        raise ValueError("mode must be 'pixel_grid' or 'sprite_sheet'.")

    base_dir = (
        Path(mascots_dir)
        if mascots_dir is not None
        else _default_mascots_dir(nadia_home)
    )
    target_dir = base_dir / clean_id
    target_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = target_dir / "mascot.json"

    if resolved_mode == "pixel_grid":
        shiba_path = _PACKS_DIR / "shiba-default.json"
        data: dict[str, Any] = json.loads(shiba_path.read_text(encoding="utf-8"))
        data["id"] = clean_id
        data["name"] = name.strip() or clean_id
        data["author"] = "User"
        data["version"] = "1.0.0"
        data["description"] = "Custom pixel-grid mascot scaffolded from shiba-default."
        data["persona_name"] = name.strip() or "N.A.D.I.A."
        data["default_theme"] = "midnight-terminal"
        # Give the scaffolded mascot a distinct fox/cobalt recolor so changes show immediately.
        if isinstance(data.get("pixel_grid"), dict):
            pal = dict(data["pixel_grid"].get("palette") or {})
            pal["o"] = "#4ea8de"
            pal["d"] = "#2c6ea1"
            data["pixel_grid"]["palette"] = pal
        manifest_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return manifest_path

    # Sprite-sheet scaffold: generate a valid 6-row × 2-frame 32×32 PNG using Pillow.
    from PIL import Image, ImageDraw

    fw, fh, cols = 32, 32, 2
    sheet = Image.new("RGBA", (fw * cols, fh * len(REQUIRED_MASCOT_STATES)), (0, 0, 0, 0))
    draw = ImageDraw.Draw(sheet)
    state_colors = {
        "idle": (240, 154, 62, 255),
        "listening": (79, 209, 197, 255),
        "thinking": (255, 209, 102, 255),
        "searching": (56, 189, 248, 255),
        "speaking": (242, 139, 156, 255),
        "sleep": (148, 163, 184, 255),
    }
    states_cfg: dict[str, dict[str, Any]] = {}
    for row, st_name in enumerate(REQUIRED_MASCOT_STATES):
        col = state_colors[st_name]
        for f_idx in range(cols):
            ox, oy = f_idx * fw, row * fh
            bob = f_idx * 2
            draw.rounded_rectangle(
                [ox + 6, oy + 8 + bob, ox + 26, oy + 26 + bob], radius=6, fill=col
            )
            draw.ellipse([ox + 10, oy + 14 + bob, ox + 14, oy + 18 + bob], fill=(25, 25, 30, 255))
            draw.ellipse([ox + 18, oy + 14 + bob, ox + 22, oy + 18 + bob], fill=(25, 25, 30, 255))
            if st_name == "speaking" and f_idx == 1:
                draw.rectangle(
                    [ox + 14, oy + 20 + bob, ox + 18, oy + 23 + bob], fill=(255, 255, 255)
                )
        states_cfg[st_name] = {
            "row": row,
            "frames": cols,
            "fps": 3.0 if st_name == "sleep" else 5.0,
        }

    sheet.save(target_dir / "sprites.png")
    payload = {
        "id": clean_id,
        "name": name.strip() or clean_id,
        "author": "User",
        "version": "1.0.0",
        "description": "Custom sprite-sheet mascot pack (edit sprites.png).",
        "persona_name": name.strip() or "N.A.D.I.A.",
        "default_theme": "pumpkin-spice-mochi",
        "default_accessory": "none",
        "sprite_mode": "sprite_sheet",
        "sprite_sheet": {
            "image": "sprites.png",
            "frame_width": fw,
            "frame_height": fh,
            "states": states_cfg,
        },
    }
    manifest_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return manifest_path

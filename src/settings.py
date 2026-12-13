"""Persistent, validated application settings.

Stored as JSON outside the installation folder on protected installs
(``%LOCALAPPDATA%\\EyeContactStudio\\settings.json``), next to the project
on portable installs. Every value is coerced and clamped on load and on
save, so a hand-edited or damaged file can never produce invalid state.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]

THEMES = (
    "system",
    "iris-dark",
    "iris-light",
    "ocean-dark",
    "forest-dark",
    "ember-dark",
    "porcelain-light",
    "sand-light",
)
X264_PRESETS = ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow")

# Native GazeRedirectionApp threshold defaults (kept in sync with the
# sample source). Flags are only passed when a value differs from these.
NATIVE_GAZE_THRESHOLDS = {
    "gaze_pitch_threshold_low": 20.0,
    "gaze_yaw_threshold_low": 20.0,
    "head_pitch_threshold_low": 15.0,
    "head_yaw_threshold_low": 25.0,
    "gaze_pitch_threshold_high": 30.0,
    "gaze_yaw_threshold_high": 30.0,
    "head_pitch_threshold_high": 25.0,
    "head_yaw_threshold_high": 30.0,
}


def default_settings_path() -> Path:
    override = os.environ.get("EYE_SETTINGS_PATH")
    if override:
        value = Path(override).expanduser()
        return value if value.is_absolute() else (PROJECT_ROOT / value).resolve()
    if os.name == "nt":
        for key in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
            base = os.environ.get(key)
            if base and PROJECT_ROOT.is_relative_to(Path(base).resolve()):
                local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
                return local / "EyeContactStudio" / "settings.json"
    return PROJECT_ROOT / "settings.json"


def _clamp_int(value: Any, default: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _clamp_float(value: Any, default: float, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number:  # NaN
        return default
    return max(low, min(high, number))


def _coerce_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "on"}:
            return True
        if lowered in {"false", "0", "no", "off"}:
            return False
    return default


@dataclass
class Settings:
    # Appearance
    theme: str = "system"
    animations: bool = True
    # Segmentation / parallelism
    segment_seconds: int = 60
    parallel_segments: int = 2
    # Native engine behaviour
    temporal: bool = True
    multi_person: bool = False
    landmarks_126: bool = False
    enable_look_away: bool = False
    look_away_offset_max: int = 5
    eyesize_sensitivity: int = 3
    use_cuda_graph: bool = False
    use_pinned_memory: bool = False
    gaze_pitch_threshold_low: float = 20.0
    gaze_yaw_threshold_low: float = 20.0
    head_pitch_threshold_low: float = 15.0
    head_yaw_threshold_low: float = 25.0
    gaze_pitch_threshold_high: float = 30.0
    gaze_yaw_threshold_high: float = 30.0
    head_pitch_threshold_high: float = 25.0
    head_yaw_threshold_high: float = 30.0
    # Encoding
    normalize_crf: int = 12
    normalize_preset: str = "fast"
    export_preset: str = "slow"
    export_crf_fallback: int = 15
    # Housekeeping
    delete_temp_after: bool = True
    keep_job_log: bool = True
    open_folder_after: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def update(self, patch: dict[str, Any]) -> "Settings":
        """Apply a partial dict of user settings with validation/clamping."""
        if not isinstance(patch, dict):
            return self
        known = set(self.__dataclass_fields__)  # type: ignore[attr-defined]
        for key, value in patch.items():
            if key not in known:
                continue
            current = getattr(self, key)
            if isinstance(current, bool):
                setattr(self, key, _coerce_bool(value, current))
            elif isinstance(current, int):
                setattr(self, key, _clamp_int(value, current, *_INT_RANGES.get(key, (-10**9, 10**9))))
            elif isinstance(current, float):
                low, high, dv = _FLOAT_RANGES.get(key, (0.0, 360.0, current))
                setattr(self, key, _clamp_float(value, dv, low, high))
            elif isinstance(current, str):
                setattr(self, key, str(value))
            else:
                setattr(self, key, value)
        return self.validate()

    def validate(self) -> "Settings":
        if self.theme not in THEMES:
            self.theme = "system"
        self.segment_seconds = _clamp_int(self.segment_seconds, 60, 15, 300)
        self.parallel_segments = _clamp_int(self.parallel_segments, 2, 1, 4)
        self.look_away_offset_max = _clamp_int(self.look_away_offset_max, 5, 0, 10)
        self.eyesize_sensitivity = _clamp_int(self.eyesize_sensitivity, 3, 1, 6)
        self.normalize_crf = _clamp_int(self.normalize_crf, 12, 0, 30)
        self.export_crf_fallback = _clamp_int(self.export_crf_fallback, 15, 0, 30)
        if self.normalize_preset not in X264_PRESETS:
            self.normalize_preset = "medium"
        if self.export_preset not in X264_PRESETS:
            self.export_preset = "slow"
        for name, default in NATIVE_GAZE_THRESHOLDS.items():
            setattr(self, name, _clamp_float(getattr(self, name), default, 0.0, 60.0))
        return self

    def gaze_flags(self) -> list[str]:
        """Native-engine flags for the behaviour settings in this snapshot."""
        flags = [
            f"--temporal={'true' if self.temporal else 'false'}",
            f"--landmarks_126={'true' if self.landmarks_126 else 'false'}",
            f"--multi_person={'true' if self.multi_person else 'false'}",
            f"--enable_look_away={'true' if self.enable_look_away else 'false'}",
            f"--look_away_offset_max={self.look_away_offset_max}",
            f"--eyesize_sensitivity={self.eyesize_sensitivity}",
        ]
        if self.use_cuda_graph:
            flags.append("--use_cuda_graph=true")
        if self.use_pinned_memory:
            flags.append("--use_pinned_memory=true")
        for name, default in NATIVE_GAZE_THRESHOLDS.items():
            value = float(getattr(self, name))
            if value != default:
                flags.append(f"--{name}={value:g}")
        return flags

    def gaze_cache_key(self) -> tuple:
        return (
            self.temporal, self.multi_person, self.landmarks_126, self.enable_look_away,
            self.look_away_offset_max, self.eyesize_sensitivity, self.use_cuda_graph,
            self.use_pinned_memory,
            tuple(float(getattr(self, n)) for n in NATIVE_GAZE_THRESHOLDS),
        )


_INT_RANGES = {
    "segment_seconds": (15, 300),
    "parallel_segments": (1, 4),
    "look_away_offset_max": (0, 10),
    "eyesize_sensitivity": (1, 6),
    "normalize_crf": (0, 30),
    "export_crf_fallback": (0, 30),
}
_FLOAT_RANGES = {name: (0.0, 60.0, default) for name, default in NATIVE_GAZE_THRESHOLDS.items()}

_LOCK = threading.Lock()


def coerce_settings(value: Any = None, *, load_from_disk: bool = False) -> Settings:
    """Return a validated Settings from a Settings/dict/None snapshot."""
    if isinstance(value, Settings):
        return value.validate()
    if isinstance(value, dict):
        return Settings().update(value)
    if load_from_disk:
        return load_settings()
    return Settings()


def load_settings(path: Path | None = None) -> Settings:
    target = Path(path) if path else default_settings_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    if not isinstance(data, dict):
        return Settings()
    return Settings().update(data)


def save_settings(settings: Settings, path: Path | None = None) -> Settings:
    target = Path(path) if path else default_settings_path()
    settings.validate()
    with _LOCK:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(settings.to_dict(), indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, target)
    return settings

from __future__ import annotations

import json
import os
import logging
import math
import queue
import re
import shutil
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import settings as settings_module


PROJECT_ROOT = Path(__file__).resolve().parents[1]

def _configured_path(name: str, default: Path) -> Path:
    value = Path(os.environ.get(name) or default).expanduser()
    return (PROJECT_ROOT / value).resolve() if not value.is_absolute() else value.resolve()

def _default_runs_dir() -> Path:
    # Keep portable installs self-contained, but never require elevation for rendering.
    if os.name == "nt":
        for key in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
            base = os.environ.get(key)
            if base and PROJECT_ROOT.is_relative_to(Path(base).resolve()):
                return Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "EyeContactStudio" / "runs"
    return PROJECT_ROOT / "runs"


TEMP_JOBS_DIR = _configured_path("EYE_RUNS_DIR", _default_runs_dir())


def _media_tool(name: str) -> Path:
    exe = name + (".exe" if os.name == "nt" else "")
    local = PROJECT_ROOT / "data" / "ffmpeg" / "bin" / exe
    return _configured_path("EYE_" + name.upper(), local if local.is_file() else Path(shutil.which(name) or local))

FFMPEG_EXE = _media_tool("ffmpeg")
FFPROBE_EXE = _media_tool("ffprobe")
ARSDK_ROOT = _configured_path("EYE_ARSDK_ROOT", PROJECT_ROOT / "data" / "ar-sdk")
GZR_RELEASE_DIR = _configured_path("EYE_GAZE_RELEASE", PROJECT_ROOT / "src" / "vendor" / "ar-sdk-samples" / "build" / "apps" / "GazeRedirectionApp" / "Release")
GZR_EXE = GZR_RELEASE_DIR / "GazeRedirectionApp.exe"
GZR_WRAPPER = GZR_RELEASE_DIR / "run_gazeredirectionapp_offline.bat"


def _default_models_dir() -> Path:
    # The native CMake build is authoritative about where its SDK expects models.
    try:
        wrapper = GZR_WRAPPER.read_text(encoding="utf-8", errors="replace")
        match = re.search(r'--model_path="([^"\r\n]+)"', wrapper, re.I)
        if match:
            value = Path(os.path.expandvars(match.group(1)))
            return value if value.is_absolute() else (GZR_RELEASE_DIR / value).resolve()
    except OSError:
        pass
    return ARSDK_ROOT / "bin" / "models"


ARSDK_MODELS_DIR = _configured_path("EYE_MODELS_DIR", _default_models_dir())

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".wmv"}
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class VideoInfo:
    width: int
    height: int
    display_width: int
    display_height: int
    rotation_degrees: int
    fps: float
    has_audio: bool
    duration: float | None
    file_size: int
    video_bitrate: int | None = None
    fps_ratio: str = "30/1"
    audio_codec: str = ""
    audio_bitrate: int | None = None
    video_codec: str = ""
    frame_count: int | None = None


@dataclass
class JobPaths:
    job_id: str
    job_dir: Path
    normalized_input: Path
    gaze_video_only: Path
    final_output: Path


ProgressCallback = Callable[[dict[str, Any]], None]


def normalize_dialog_result(dialog_result: tuple[str, ...] | list[str] | None) -> str | None:
    if not dialog_result:
        return None
    if isinstance(dialog_result, str):
        return dialog_result
    if isinstance(dialog_result, list):
        return dialog_result[0] if dialog_result else None
    if isinstance(dialog_result, tuple):
        return dialog_result[0] if dialog_result else None
    return None


def _run(command: list[str], timeout: float = 120.0) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Timed out after {timeout:.0f}s running: {command[0]}") from exc


_FFMPEG_ENCODER_CACHE: dict[str, bool] = {}


def _ffmpeg_has_libx264() -> bool:
    key = str(FFMPEG_EXE)
    if key not in _FFMPEG_ENCODER_CACHE:
        ok = False
        if FFMPEG_EXE.is_file():
            try:
                result = _run([str(FFMPEG_EXE), "-hide_banner", "-encoders"], timeout=15.0)
                ok = result.returncode == 0 and "libx264" in result.stdout
            except (OSError, RuntimeError):
                ok = False
        _FFMPEG_ENCODER_CACHE[key] = ok
    return _FFMPEG_ENCODER_CACHE[key]


def _wrapper_runtime_ok() -> bool:
    try:
        entries = _wrapper_path_entries()
    except Exception:
        return False
    return bool(entries) and all(entry.is_dir() for entry in entries)


def dependency_report() -> list[dict[str, Any]]:
    checks = [("Windows x64", os.name == "nt" and __import__("platform").machine().lower() in {"amd64", "x86_64"}, "Windows 10/11, x64"),
              ("FFmpeg", FFMPEG_EXE.is_file() and _ffmpeg_has_libx264(), str(FFMPEG_EXE)),
              ("FFprobe", FFPROBE_EXE.is_file(), str(FFPROBE_EXE)),
              ("NVIDIA SDK", (ARSDK_ROOT / "bin").is_dir(), str(ARSDK_ROOT)),
              ("Model files", ARSDK_MODELS_DIR.is_dir() and any(p.is_file() for p in ARSDK_MODELS_DIR.rglob("*")), str(ARSDK_MODELS_DIR)),
              ("Gaze engine", GZR_EXE.is_file(), str(GZR_EXE)),
              ("Runtime wrapper", GZR_WRAPPER.is_file() and _wrapper_runtime_ok(), str(GZR_WRAPPER))]
    return [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks]


class ProcessingCancelled(RuntimeError):
    """The user requested cancellation of a running job."""


def ensure_required_paths() -> None:
    missing = [f"{c['name']}: {c['detail']}" for c in dependency_report() if not c['ok']]
    if missing:
        raise RuntimeError("Setup incomplete. See README.md.\n" + "\n".join(missing))


def _safe_fraction_to_float(value: str | None, fallback: float = 30.0) -> float:
    if not value or value == "0/0":
        return fallback
    if "/" in value:
        left, right = value.split("/", 1)
        try:
            num = float(left)
            den = float(right)
            if den == 0:
                return fallback
            result = num / den
            if not math.isfinite(result) or result <= 0 or result > 240:
                return fallback
            return result
        except ValueError:
            return fallback
    try:
        result = float(value)
        if not math.isfinite(result) or result <= 0 or result > 240:
            return fallback
        return result
    except ValueError:
        return fallback


def _format_seconds(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return "—"
    total = int(round(seconds))
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _parse_ffmpeg_time(value: str, microseconds: bool = False) -> float | None:
    value = value.strip()
    if not value:
        return None
    if ":" in value:
        try:
            hh, mm, ss = value.split(":")
            return int(hh) * 3600 + int(mm) * 60 + float(ss)
        except ValueError:
            return None
    try:
        raw = float(value)
    except ValueError:
        return None
    return raw / 1_000_000.0 if microseconds else raw


def _safe_even(value: int) -> int:
    return value if value % 2 == 0 else max(2, value - 1)


def _extract_rotation_degrees(video_stream: dict[str, Any]) -> int:
    rotation_value: float | None = None

    tags = video_stream.get("tags") or {}
    rotate_tag = tags.get("rotate")
    if rotate_tag not in (None, ""):
        try:
            rotation_value = float(rotate_tag)
        except (TypeError, ValueError):
            rotation_value = None

    for side_data in video_stream.get("side_data_list", []) or []:
        if isinstance(side_data, dict) and side_data.get("rotation") not in (None, ""):
            try:
                rotation_value = float(side_data.get("rotation"))
                break
            except (TypeError, ValueError):
                pass

    if rotation_value is None:
        return 0

    normalized = int(round(rotation_value)) % 360
    if normalized > 180:
        normalized -= 360

    if normalized in (-270, 90):
        return 90
    if normalized in (-90, 270):
        return -90
    if normalized in (-180, 180):
        return 180
    return 0


def _positive_int(value: Any) -> int | None:
    try:
        number = int(value)
        return number if number > 0 else None
    except (ValueError, TypeError, OverflowError):
        return None


def inspect_video(input_path: Path) -> VideoInfo:
    result = _run([
        str(FFPROBE_EXE),
        "-v", "error",
        "-print_format", "json",
        "-show_streams",
        "-show_format",
        str(input_path),
    ])

    if result.returncode != 0:
        raise RuntimeError(
            "ffprobe failed.\n\n"
            f"Command:\n{FFPROBE_EXE} -v error -print_format json -show_streams -show_format \"{input_path}\"\n\n"
            f"Command output:\n{result.stdout}"
        )

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Could not parse ffprobe output: {exc}") from exc

    width = None
    height = None
    display_width = None
    display_height = None
    rotation_degrees = 0
    fps = 30.0
    has_audio = False
    video_bitrate = None
    fps_ratio = "30/1"
    audio_codec = ""
    audio_bitrate = None
    video_codec = ""
    frame_count = None
    stream_duration = None

    for stream in data.get("streams", []):
        codec_type = stream.get("codec_type")
        disposition = stream.get("disposition") or {}
        if codec_type == "video" and width is None:
            # Cover-art / attached-picture streams are not the video.
            if disposition.get("attached_pic"):
                continue
            stream_w = _positive_int(stream.get("width"))
            stream_h = _positive_int(stream.get("height"))
            if not stream_w or not stream_h:
                continue
            width = stream_w
            height = stream_h
            rotation_degrees = _extract_rotation_degrees(stream)
            if rotation_degrees in (90, -90, 270, -270):
                display_width = int(height)
                display_height = int(width)
            else:
                display_width = int(width)
                display_height = int(height)
            from fractions import Fraction
            for candidate in (stream.get("avg_frame_rate"), stream.get("r_frame_rate")):
                try:
                    ratio = Fraction(candidate)
                    if 0 < ratio <= 240:
                        fps_ratio = str(ratio)
                        fps = float(ratio)
                        break
                except (ValueError, TypeError, ZeroDivisionError):
                    continue
            video_bitrate = _positive_int(stream.get("bit_rate"))
            video_codec = str(stream.get("codec_name") or "")
            frame_count = _positive_int(stream.get("nb_frames"))
            try:
                stream_duration = float(stream.get("duration"))
            except (TypeError, ValueError):
                stream_duration = None
        elif codec_type == "audio" and not has_audio:
            if disposition.get("attached_pic"):
                continue
            has_audio = True
            audio_codec = str(stream.get("codec_name") or "")
            audio_bitrate = _positive_int(stream.get("bit_rate"))

    if not width or not height or not display_width or not display_height:
        raise RuntimeError("Could not detect video dimensions from the input file.")

    duration = None
    format_info = data.get("format", {})
    if format_info.get("duration") not in (None, ""):
        try:
            duration = float(format_info["duration"])
        except ValueError:
            duration = None

    if duration is not None and (not math.isfinite(duration) or duration <= 0):
        duration = None
    if duration is None and stream_duration is not None and math.isfinite(stream_duration) and stream_duration > 0:
        duration = stream_duration

    if video_bitrate is None:
        # Some containers (e.g. MKV) omit the per-stream video bitrate.
        # Estimate it from the container rate minus the first audio stream.
        format_rate = _positive_int(format_info.get("bit_rate"))
        if format_rate:
            estimated = format_rate - (audio_bitrate or 0)
            if estimated > 0:
                video_bitrate = estimated

    return VideoInfo(
        width=int(width),
        height=int(height),
        display_width=int(display_width),
        display_height=int(display_height),
        rotation_degrees=int(rotation_degrees),
        fps=float(fps),
        has_audio=has_audio,
        duration=duration,
        file_size=input_path.stat().st_size,
        video_bitrate=video_bitrate, fps_ratio=fps_ratio,
        audio_codec=audio_codec, audio_bitrate=audio_bitrate,
        video_codec=video_codec, frame_count=frame_count,
    )


def _estimate_required_temp_bytes(info: VideoInfo, codec: Any = None) -> int:
    # Working set: normalized MP4 + native intermediate + final MP4, with margin.
    # The intermediate term depends on the selected codec: a lossless YUV420
    # intermediate approaches 1.5 bytes/pixel/frame, while the H.264/MJPEG
    # writers used on Windows produce far less (measured ~0.09-0.13
    # bytes/pixel/frame at 1080p; the per-codec figures below keep 2-3x margin).
    if info.duration:
        frames = info.duration * info.fps
        bytes_per_pixel = getattr(codec, "bytes_per_pixel", 0.35)
        intermediate = int(info.display_width * info.display_height * frames * bytes_per_pixel)
    else:
        intermediate = info.file_size * 4
    return int(1_200_000_000 + 3 * info.file_size + intermediate)


def segment_plan(duration: float | None, target_seconds: float = 60.0) -> list[tuple[float, float | None]]:
    """Split ``duration`` into roughly one-minute segments.

    Cuts are made every ``target_seconds``. If the final remainder is
    greater than half the target it is kept as the last segment;
    otherwise (remainder at most half, including zero) the whole video
    is divided into equal segments of as close to the target as
    possible. A video no longer than 1.5x the target stays whole.
    The final tuple end is ``None`` when it runs to the end of file.
    """
    if not duration or duration <= 0 or not math.isfinite(duration):
        return [(0.0, None)]
    target = max(5.0, float(target_seconds))
    if duration <= target * 1.5:
        return [(0.0, None)]
    full = int(duration // target)
    remainder = duration - full * target
    if remainder > target * 0.5:
        segments = [(i * target, (i + 1) * target) for i in range(full)]
        segments.append((full * target, None))
        return segments
    count = max(1, int(duration / target + 0.5))
    step = duration / count
    segments = [(i * step, (i + 1) * step) for i in range(count - 1)]
    segments.append(((count - 1) * step, None))
    return segments


def automatic_output_path(source: Path) -> Path:
    """Default output beside the source: ``<stem>_eyecontact.mp4``.

    If that name is taken, a counter is appended (``_eyecontact_1``,
    ``_eyecontact_2``, ...). Existing files are never overwritten.
    """
    stem = source.stem
    candidate = source.with_name(f"{stem}_eyecontact.mp4")
    counter = 1
    while candidate.exists():
        candidate = source.with_name(f"{stem}_eyecontact_{counter}.mp4")
        counter += 1
    return candidate


# Segment-internal progress mapping: normalize / gaze / export fractions
# of one segment, proportional to their stage weights (20/50/20 of 92).
_SEG_NORMALIZE_END = 20.0 / 92.0
_SEG_GAZE_END = 78.0 / 92.0


@dataclass(frozen=True)
class IntermediateCodec:
    """One native-writer output format tried for the gaze-video intermediate."""

    fourcc: str
    suffix: str
    expected_codecs: frozenset
    lossless: bool = False
    # Conservative disk-size estimate in bytes per pixel per frame.
    bytes_per_pixel: float = 0.35


# The bundled Windows OpenCV 3.4.6 writer has no Ut Video encoder (ULY0
# always fails with "Unable to open the output video file"), while the
# Windows H.264 writer (avc1/.mp4, NVIDIA's own documented Windows path)
# and MJPG/.avi work. Candidates are therefore probed on a 1-second clip
# before any expensive stage runs, and the real run falls back through
# the remaining candidates if the selected one fails at full size.
INTERMEDIATE_CODECS = (
    IntermediateCodec("ULY0", ".avi", frozenset({"utvideo"}), lossless=True, bytes_per_pixel=1.5),
    IntermediateCodec("avc1", ".mp4", frozenset({"h264"}), bytes_per_pixel=0.25),
    IntermediateCodec("MJPG", ".avi", frozenset({"mjpeg"}), bytes_per_pixel=0.35),
    IntermediateCodec("H264", ".mp4", frozenset({"h264"}), bytes_per_pixel=0.25),
)
_LOSSLESS_MAX_BYTES = 8 * 1024 * 1024 * 1024
_CODEC_CACHE: dict[str, IntermediateCodec] = {}


class _NativeAttemptError(RuntimeError):
    """One codec attempt of the native engine failed; carries diagnostics."""

    def __init__(self, reason: str, *, command: list[str], output: str) -> None:
        super().__init__(reason)
        self.reason = reason
        self.command = command
        self.output = output


def _candidate_codecs(info: VideoInfo) -> list[IntermediateCodec]:
    candidates = []
    for cand in INTERMEDIATE_CODECS:
        if cand.lossless and info.duration:
            raw_bytes = info.display_width * info.display_height * info.fps * info.duration * 1.5
            if raw_bytes > _LOSSLESS_MAX_BYTES:
                continue
        candidates.append(cand)
    return candidates


def _codec_cache_key(cfg: Any = None) -> str:
    resolved = settings_module.coerce_settings(cfg)
    try:
        base = f"{GZR_EXE.resolve()}|{GZR_EXE.stat().st_mtime_ns}"
    except OSError:
        base = str(GZR_EXE)
    return base + "|" + repr(resolved.gaze_cache_key())


def _short_path(path: Path) -> Path:
    """Return the 8.3 short form of ``path``'s parent (Windows only).

    Native tools can struggle with very long paths (e.g. the MSIX Python
    LocalCache redirect). Shortening the parent directory keeps the total
    length well below legacy limits; files that do not exist yet keep
    their real name. Falls back to the original path on any failure.
    """
    path = Path(path)
    if os.name != "nt" or not path.parent.is_dir():
        return path
    try:
        import ctypes
        get_short = ctypes.windll.kernel32.GetShortPathNameW
        get_short.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
        get_short.restype = ctypes.c_uint32
        for size in (512, 4096):
            buffer = ctypes.create_unicode_buffer(size)
            needed = get_short(str(path.parent), buffer, size)
            if 0 < needed < size:
                return Path(buffer.value) / path.name
            if needed == 0:
                return path
    except Exception:
        return path
    return path


def _human_bytes(num: int) -> str:
    value = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{num} B"


class ProgressTracker:
    weights = {
        "preparing": 8.0,
        "normalizing": 20.0,
        "processing": 50.0,
        "exporting": 20.0,
        "cleaning": 2.0,
        "done": 0.0,
        "error": 0.0,
    }

    order = ["preparing", "normalizing", "processing", "exporting", "cleaning"]

    def __init__(self, callback: ProgressCallback | None, cancel_event: threading.Event | None = None,
                 linked_events: tuple[threading.Event, ...] = ()) -> None:
        self.callback = callback
        self.cancel_event = cancel_event
        self.linked_events = tuple(linked_events)
        self.last_overall = 0.0
        self.start_time = time.time()
        self._emit_lock = threading.Lock()
        self._last_segments: list[dict[str, Any]] = []

    def cancelled(self) -> bool:
        events = [e for e in (self.cancel_event, *self.linked_events) if e is not None]
        return any(event.is_set() for event in events)

    def check_cancel(self, proc: subprocess.Popen | None = None) -> None:
        if not self.cancelled():
            return
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            if proc.stdout is not None:
                proc.stdout.close()
        raise ProcessingCancelled("Processing cancelled. Your original video is unchanged.")

    def _overall(self, stage: str, stage_progress: float) -> float:
        completed = 0.0
        for item in self.order:
            if item == stage:
                break
            completed += self.weights[item]
        return max(0.0, min(100.0, completed + self.weights.get(stage, 0.0) * max(0.0, min(100.0, stage_progress)) / 100.0))

    def emit(
        self,
        *,
        stage: str,
        stage_progress: float,
        message: str,
        detail: str = "",
        error: str = "",
        input_path: str = "",
        output_path: str = "",
        result_path: str = "",
        success: bool = False,
        busy: bool = True,
        done: bool = False,
        segments: list[dict[str, Any]] | None = None,
    ) -> None:
        if self.callback is None:
            return
        with self._emit_lock:
            if segments is not None:
                self._last_segments = segments
            overall = max(self.last_overall, self._overall(stage, stage_progress))
            self.last_overall = overall
            elapsed = time.time() - self.start_time
            eta = None
            if busy and overall > 0.1:
                eta = elapsed * (100.0 - overall) / overall
            payload = {
                "busy": busy,
                "done": done,
                "success": success,
                "stage": stage,
                "message": message,
                "detail": detail,
                "overall_progress": round(overall, 1),
                "stage_progress": round(max(0.0, min(100.0, stage_progress)), 1),
                "elapsed_text": _format_seconds(elapsed),
                "eta_text": _format_seconds(eta),
                "error": error,
                "input_path": input_path,
                "output_path": output_path,
                "result_path": result_path,
                "segments": list(self._last_segments),
            }
            self.callback(payload)


def _make_job_paths(output_path: Path | None) -> JobPaths:
    job_id = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
    job_dir = TEMP_JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=False)

    return JobPaths(
        job_id=job_id,
        job_dir=job_dir,
        normalized_input=job_dir / "normalized_input.mp4",
        gaze_video_only=job_dir / "gaze_video_only.avi",
        final_output=job_dir / "corrected.mp4",
    )


def _read_wrapper_path_prefix() -> str:
    try:
        content = GZR_WRAPPER.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise RuntimeError(f"Could not read NVIDIA wrapper file:\n{GZR_WRAPPER}\n\n{exc}") from exc

    match = re.search(r'SET\s+"PATH=(.+?);%PATH%"', content, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        # Tolerate wrapper variants without the trailing %PATH% append.
        match = re.search(r'PATH=([^"\r\n]+)', content, flags=re.IGNORECASE)
        if match:
            prefix = match.group(1).strip().rstrip(";").strip()
            if prefix:
                return prefix
        raise RuntimeError("Could not extract the runtime PATH from the NVIDIA wrapper file.")

    prefix = match.group(1).strip()
    if not prefix:
        raise RuntimeError("The extracted runtime PATH from the NVIDIA wrapper was empty.")

    return prefix


def _wrapper_path_entries() -> list[Path]:
    prefix = _read_wrapper_path_prefix()
    entries: list[Path] = []
    for raw in prefix.split(";"):
        raw = raw.strip().strip('"')
        if not raw or raw.upper() == "%PATH%":
            continue
        raw = re.sub(r"%~dp0", lambda _: str(GZR_RELEASE_DIR) + os.sep, raw, flags=re.I)
        raw = os.path.expandvars(raw)
        path = Path(raw)
        entries.append(path if path.is_absolute() else (GZR_RELEASE_DIR / path).resolve())
    return entries


def _gaze_environment() -> dict[str, str]:
    # Interpret the generated CMake wrapper's PATH, without executing a shell.
    # If the wrapper cannot be parsed, fall back to the known DLL locations
    # instead of failing the job at this point.
    try:
        entries = _wrapper_path_entries()
    except Exception:
        entries = []
    ordered: list[str] = []
    candidates = [*entries, GZR_RELEASE_DIR, ARSDK_ROOT / "bin",
                  PROJECT_ROOT / "src" / "vendor" / "ar-sdk-samples" / "external" / "opencv" / "x64" / "bin"]
    for entry in candidates:
        value = str(entry)
        if value not in ordered:
            ordered.append(value)
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([*ordered, env.get("PATH", "")])
    env["NVAR_MODEL_DIR"] = str(ARSDK_MODELS_DIR)
    return env


def _gaze_command(paths: JobPaths, codec: str = "ULY0", out_path: Path | None = None,
                  in_path: Path | None = None, cfg: Any = None) -> list[str]:
    cfg = settings_module.coerce_settings(cfg)
    out_path = out_path or paths.gaze_video_only
    in_path = in_path or paths.normalized_input
    return [str(GZR_EXE), f"--model_path={_short_path(ARSDK_MODELS_DIR)}",
            "--offline_mode=true", "--redirect_gaze=true",
            "--split_screen_view=false", "--draw_visualization=false",
            f"--codec={codec}", "--log=stderr", "--log_level=3",
            *cfg.gaze_flags(),
            f"--in={_short_path(in_path)}", f"--out={_short_path(out_path)}"]


def _drain_queue(q: "queue.Queue[str]") -> list[str]:
    lines: list[str] = []
    while True:
        try:
            lines.append(q.get_nowait())
        except queue.Empty:
            break
    return lines


def _start_output_reader(proc: subprocess.Popen[str], q: "queue.Queue[str]") -> threading.Thread:
    def _reader() -> None:
        if proc.stdout is None:
            return
        try:
            for line in proc.stdout:
                q.put(line.rstrip("\r\n"))
        except (ValueError, OSError):
            # Stream closed underneath us (cancellation); nothing more to read.
            pass

    thread = threading.Thread(target=_reader, daemon=True)
    thread.start()
    return thread


def _parse_frame_progress(lines: list[str], total_frames: int | None) -> float | None:
    if not total_frames or total_frames <= 0:
        return None

    patterns = [
        re.compile(r"frame\s*[:=]\s*(\d+)", re.IGNORECASE),
        re.compile(r"\b(\d+)\s*/\s*" + re.escape(str(total_frames)) + r"\b"),
    ]

    latest_frame = None
    for line in lines:
        for pattern in patterns:
            match = pattern.search(line)
            if match:
                try:
                    latest_frame = int(match.group(1))
                except ValueError:
                    latest_frame = None
    if latest_frame is None:
        return None
    return max(0.0, min(100.0, latest_frame / total_frames * 100.0))


def _validate_intermediate(path: Path, *, width: int, height: int, duration: float | None,
                           fps: float, allowed_codecs: frozenset) -> str:
    """Verify a native-engine output file; return its actual video codec."""
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"output video is missing or empty: {path}")
    info = inspect_video(path)
    codec = (info.video_codec or "").lower()
    if allowed_codecs and codec not in allowed_codecs:
        raise RuntimeError(
            f"unexpected intermediate codec {codec or 'unknown'} (expected one of {sorted(allowed_codecs)})")
    if (info.width, info.height) != (width, height):
        raise RuntimeError(
            f"unexpected intermediate dimensions {info.width}x{info.height} (expected {width}x{height})")
    if duration and info.duration:
        tolerance = max(0.5, 3.0 / max(fps, 1.0))
        if abs(info.duration - duration) > tolerance:
            raise RuntimeError(
                f"intermediate duration {info.duration:.2f}s differs from expected {duration:.2f}s")
    return codec


def _probe_dimensions(info: VideoInfo) -> tuple[int, int]:
    width = _safe_even(info.display_width)
    height = _safe_even(info.display_height)
    scale = min(1.0, 1920 / max(width, height, 1))
    return _safe_even(int(width * scale)), _safe_even(int(height * scale))


def _run_native_probe(command: list[str], job_dir: Path, tracker: ProgressTracker,
                      timeout_seconds: float = 180.0) -> tuple[int | None, list[str]]:
    """Run the native engine once for probing; ``None`` return code means timeout."""
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        cwd=str(job_dir),
        env=_gaze_environment(),
        creationflags=CREATE_NO_WINDOW,
    )
    q: "queue.Queue[str]" = queue.Queue()
    reader = _start_output_reader(proc, q)
    collected: list[str] = []
    start = time.time()
    timed_out = False
    while proc.poll() is None:
        tracker.check_cancel(proc)
        collected.extend(_drain_queue(q))
        if time.time() - start > timeout_seconds:
            timed_out = True
            proc.kill()
            proc.wait()
            break
        time.sleep(0.2)
    reader.join(timeout=5)
    if proc.stdout is not None:
        try:
            proc.stdout.close()
        except OSError:
            pass
    collected.extend(_drain_queue(q))
    if timed_out:
        collected.append(f"<codec probe timed out after {timeout_seconds:.0f}s>")
        return None, collected
    return proc.returncode, collected


def _select_intermediate_codec(source: Path, info: VideoInfo, paths: JobPaths,
                               tracker: ProgressTracker, input_str: str, output_str: str,
                               cfg: Any = None) -> IntermediateCodec:
    """Probe which output codec this native build actually supports.

    The probe runs the engine on a 1-second clip from the source head and
    validates the result, so an unsupported codec (the original ULY0
    failure) is detected in seconds instead of after normalization.
    """
    candidates = _candidate_codecs(info)
    cache_key = _codec_cache_key(cfg)
    cached = _CODEC_CACHE.get(cache_key)
    if cached is not None and cached in candidates:
        return cached

    tracker.emit(stage="preparing", stage_progress=35.0,
                 message="Checking the AI engine output format",
                 detail="Verifying which intermediate codec this NVIDIA build supports.",
                 input_path=input_str, output_path=output_str)
    tracker.check_cancel()

    probe_in = paths.job_dir / "codec_probe_input.mp4"
    probe_dims = _probe_dimensions(info)
    reasons: list[str] = []
    try:
        probe_cmd = [str(FFMPEG_EXE), "-y", "-v", "error", "-ss", "0", "-i", str(source),
                     "-t", "1", "-map", "0:v:0",
                     "-vf", f"fps={info.fps_ratio},scale={probe_dims[0]}:{probe_dims[1]}:flags=lanczos,format=yuv420p,setsar=1",
                     "-an", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", str(probe_in)]
        made = _run(probe_cmd)
        if made.returncode != 0 or not probe_in.is_file() or probe_in.stat().st_size == 0:
            # Source head could not be prepared; normalization will surface
            # the real error. Use the first candidate and let the real run
            # (with its fallback chain) deal with the engine.
            return candidates[0]
        probe_info = inspect_video(probe_in)
        for cand in candidates:
            tracker.check_cancel()
            probe_out = paths.job_dir / f"codec_probe{cand.suffix}"
            probe_out.unlink(missing_ok=True)
            command = _gaze_command(paths, cand.fourcc, out_path=probe_out, in_path=probe_in, cfg=cfg)
            try:
                rc, lines = _run_native_probe(command, paths.job_dir, tracker)
            except OSError as exc:
                reasons.append(f"{cand.fourcc}: could not start engine ({exc})")
                continue
            if rc == 0:
                try:
                    _validate_intermediate(
                        probe_out,
                        width=probe_info.width, height=probe_info.height,
                        duration=probe_info.duration, fps=probe_info.fps,
                        allowed_codecs=cand.expected_codecs)
                except RuntimeError as exc:
                    reasons.append(f"{cand.fourcc}: {exc}")
                else:
                    _CODEC_CACHE[cache_key] = cand
                    tracker.emit(stage="preparing", stage_progress=75.0,
                                 message="Checking the AI engine output format",
                                 detail=f"AI engine output format verified: {cand.fourcc} ({cand.suffix}).",
                                 input_path=input_str, output_path=output_str)
                    return cand
            else:
                tail = " | ".join(line.strip() for line in lines if line.strip())[-300:]
                reasons.append(f"{cand.fourcc}: exit code {rc}; {tail or 'no engine output'}")
            probe_out.unlink(missing_ok=True)
        raise RuntimeError(
            "The NVIDIA eye-contact engine cannot write any supported "
            "intermediate video format on this system:\n\n"
            + "\n".join(reasons)
            + "\n\nCheck the NVIDIA sample build, runtime wrapper and GPU driver, then run main.py --check.")
    finally:
        probe_in.unlink(missing_ok=True)
        for cand in candidates:
            (paths.job_dir / f"codec_probe{cand.suffix}").unlink(missing_ok=True)


def normalize_input(
    input_path: Path,
    normalized_output: Path,
    info: VideoInfo,
    tracker: ProgressTracker,
    input_str: str,
    output_str: str,
    *,
    start_seconds: float = 0.0,
    segment_duration: float | None = None,
    cfg: Any = None,
    progress_fraction: Callable[[float], None] | None = None,
) -> None:
    cfg = settings_module.coerce_settings(cfg)
    fps_value = info.fps_ratio
    vf = f"fps={fps_value},format=yuv420p,setsar=1"
    if _safe_even(info.display_width) != info.display_width or _safe_even(info.display_height) != info.display_height:
        vf += f",scale={_safe_even(info.display_width)}:{_safe_even(info.display_height)}:flags=lanczos"

    command = [str(FFMPEG_EXE), "-y"]
    if start_seconds and start_seconds > 0:
        command += ["-ss", f"{start_seconds:.3f}"]
    command += ["-i", str(input_path)]
    if segment_duration:
        command += ["-t", f"{segment_duration:.3f}"]
    command += [
        "-map", "0:v:0",
        "-vf", vf,
        "-an",
        "-c:v", "libx264",
        "-preset", cfg.normalize_preset,
        "-crf", str(cfg.normalize_crf),
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-progress", "pipe:1",
        "-nostats",
        str(normalized_output),
    ]

    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=CREATE_NO_WINDOW,
    )

    q: "queue.Queue[str]" = queue.Queue()
    reader = _start_output_reader(proc, q)
    collected: list[str] = []
    duration = segment_duration or info.duration or 0.0
    last_percent = 0.0

    while proc.poll() is None:
        tracker.check_cancel(proc)
        chunk = _drain_queue(q)
        collected.extend(chunk)

        processed_seconds = None
        for line in chunk:
            if line.startswith("out_time_ms=") or line.startswith("out_time_us="):
                processed_seconds = _parse_ffmpeg_time(line.split("=", 1)[1], microseconds=True)
            elif line.startswith("out_time="):
                processed_seconds = _parse_ffmpeg_time(line.split("=", 1)[1])

        if duration > 0 and processed_seconds is not None:
            percent = min(99.0, processed_seconds / duration * 100.0)
        else:
            percent = last_percent
        last_percent = max(last_percent, percent)
        percent = last_percent

        if progress_fraction is not None:
            progress_fraction(_SEG_NORMALIZE_END * percent / 100.0)
        else:
            tracker.emit(
                stage="normalizing",
                stage_progress=percent,
                message="Preparing a clean working copy",
                detail="Converting the source into a stable video-only MP4 for AI processing.",
                input_path=input_str,
                output_path=output_str,
            )
        time.sleep(0.35)

    reader.join()
    tracker.check_cancel(proc)
    if proc.stdout is not None:
        proc.stdout.close()
    collected.extend(_drain_queue(q))

    if proc.returncode != 0 or not normalized_output.exists():
        command_text = " ".join(f'"{c}"' if " " in c else c for c in command)
        raise RuntimeError(
            "Input normalization failed.\n\n"
            f"Command:\n{command_text}\n\n"
            f"Command output:\n" + ("\n".join(collected) if collected else "<no output>")
        )

    if progress_fraction is not None:
        progress_fraction(_SEG_NORMALIZE_END)
    else:
        tracker.emit(
            stage="normalizing",
            stage_progress=100.0,
            message="Preparing a clean working copy",
            detail="The video-only working copy is ready.",
            input_path=input_str,
            output_path=output_str,
        )


def run_eye_contact(
    paths: JobPaths,
    info: VideoInfo,
    tracker: ProgressTracker,
    input_str: str,
    output_str: str,
    codec: IntermediateCodec | None = None,
    cfg: Any = None,
    progress_fraction: Callable[[float], None] | None = None,
    expected_duration: float | None = None,
) -> str:
    """Run one native attempt with ``codec``; return the produced codec name.

    Raises ``_NativeAttemptError`` (not plain ``RuntimeError``) so the
    caller can fall back to the next candidate format.
    """
    codec = codec or INTERMEDIATE_CODECS[0]
    out_path = paths.job_dir / f"gaze_video_only{codec.suffix}"
    paths.gaze_video_only = out_path
    command = _gaze_command(paths, codec.fourcc, out_path=out_path, cfg=cfg)

    try:
        proc = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=str(paths.job_dir),
            env=_gaze_environment(),
            creationflags=CREATE_NO_WINDOW,
        )
    except OSError as exc:
        raise _NativeAttemptError(f"could not start the NVIDIA engine: {exc}",
                                  command=command, output="") from exc

    q: "queue.Queue[str]" = queue.Queue()
    reader = _start_output_reader(proc, q)
    collected: list[str] = []
    effective_duration = expected_duration if expected_duration is not None else info.duration
    total_frames = int(round((effective_duration or 0.0) * info.fps)) if effective_duration else None
    expected_total_seconds = max(20.0, (effective_duration or 20.0) * 1.6)
    start = time.time()
    last_progress = 0.0

    while proc.poll() is None:
        tracker.check_cancel(proc)
        chunk = _drain_queue(q)
        collected.extend(chunk)

        frame_progress = _parse_frame_progress(chunk, total_frames)
        elapsed = time.time() - start
        size = out_path.stat().st_size if out_path.exists() else 0
        time_progress = min(92.0, (elapsed / expected_total_seconds) * 82.0)
        progress = max(last_progress, 2.0, frame_progress or 0.0, time_progress)

        if size > 0:
            detail = f"Temporary AI output ({codec.fourcc}): {_human_bytes(size)}"
        else:
            detail = "Launching the NVIDIA eye-contact engine with clean non-demo settings."

        if progress_fraction is not None:
            span = _SEG_GAZE_END - _SEG_NORMALIZE_END
            progress_fraction(_SEG_NORMALIZE_END + span * progress / 100.0)
        else:
            tracker.emit(
                stage="processing",
                stage_progress=progress,
                message="Running local eye-contact correction",
                detail=detail,
                input_path=input_str,
                output_path=output_str,
            )
        last_progress = progress
        time.sleep(0.5)

    reader.join()
    tracker.check_cancel(proc)
    if proc.stdout is not None:
        proc.stdout.close()
    collected.extend(_drain_queue(q))

    output_text = "\n".join(collected) if collected else "<no output>"
    if proc.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
        raise _NativeAttemptError(
            f"engine exited with code {proc.returncode} without a usable output video",
            command=command, output=output_text)

    try:
        produced = _validate_intermediate(
            out_path,
            width=_safe_even(info.display_width), height=_safe_even(info.display_height),
            duration=effective_duration, fps=info.fps,
            allowed_codecs=codec.expected_codecs)
    except RuntimeError as exc:
        raise _NativeAttemptError(str(exc), command=command, output=output_text) from exc

    if progress_fraction is not None:
        progress_fraction(_SEG_GAZE_END)
    else:
        tracker.emit(
            stage="processing",
            stage_progress=100.0,
            message="Running local eye-contact correction",
            detail="The redirected video stream is ready.",
            input_path=input_str,
            output_path=output_str,
        )
    return produced


def _run_export_pass(command: list[str], duration: float, tracker: ProgressTracker,
                     input_str: str, output_str: str, progress_start: float,
                     progress_span: float, description: str,
                     emit: Callable[[float], None] | None = None) -> None:
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=CREATE_NO_WINDOW,
    )

    q: "queue.Queue[str]" = queue.Queue()
    reader = _start_output_reader(proc, q)
    collected: list[str] = []
    last_percent = 0.0

    while proc.poll() is None:
        tracker.check_cancel(proc)
        chunk = _drain_queue(q)
        collected.extend(chunk)

        processed_seconds = None
        for line in chunk:
            if line.startswith("out_time_ms=") or line.startswith("out_time_us="):
                processed_seconds = _parse_ffmpeg_time(line.split("=", 1)[1], microseconds=True)
            elif line.startswith("out_time="):
                processed_seconds = _parse_ffmpeg_time(line.split("=", 1)[1])

        if duration > 0 and processed_seconds is not None:
            percent = min(99.0, processed_seconds / duration * 100.0)
        else:
            percent = last_percent
        last_percent = max(last_percent, percent)
        percent = last_percent

        stage_progress_value = progress_start + percent * progress_span / 100
        if emit is not None:
            emit(stage_progress_value)
        else:
            tracker.emit(
                stage="exporting",
                stage_progress=stage_progress_value,
                message="Building the final MP4",
                detail=description,
                input_path=input_str,
                output_path=output_str,
            )
        time.sleep(0.35)

    reader.join()
    tracker.check_cancel(proc)
    if proc.stdout is not None:
        proc.stdout.close()
    collected.extend(_drain_queue(q))

    if proc.returncode != 0:
        raise RuntimeError("Final export failed.\n" + "\n".join(collected))


def _export_video_only(
    gaze_video_only: Path,
    video_output: Path,
    original_info: VideoInfo,
    cfg: Any,
    tracker: ProgressTracker,
    input_str: str,
    output_str: str,
    *,
    duration_override: float | None = None,
    progress_fraction: Callable[[float], None] | None = None,
) -> None:
    """Encode the gaze-redirected video to H.264 MP4 (no audio)."""
    cfg = settings_module.coerce_settings(cfg)
    video_output.parent.mkdir(parents=True, exist_ok=True)
    target_w = _safe_even(original_info.display_width)
    target_h = _safe_even(original_info.display_height)
    vf = f"scale={target_w}:{target_h}:flags=lanczos,setsar=1"
    base = [str(FFMPEG_EXE), "-y", "-i", str(gaze_video_only)]
    video = ["-map", "0:v:0", "-vf", vf, "-c:v", "libx264", "-preset", cfg.export_preset,
             "-pix_fmt", "yuv420p", "-r", original_info.fps_ratio]
    target = original_info.video_bitrate
    duration = duration_override if duration_override is not None else (original_info.duration or 0.0)
    progress = ["-progress", "pipe:1", "-nostats"]
    pass_prefix = video_output.parent / ("x264_pass_" + uuid.uuid4().hex)

    def _emit(stage_progress_value: float) -> None:
        if progress_fraction is not None:
            progress_fraction(_SEG_GAZE_END + (1.0 - _SEG_GAZE_END) * stage_progress_value / 100.0)

    emit = _emit if progress_fraction is not None else None
    try:
        if target:
            video += ["-b:v", str(target), "-passlogfile", str(pass_prefix)]
            _run_export_pass(base + video + ["-pass", "1", "-an", "-f", "null"] + progress + [os.devnull],
                             duration, tracker, input_str, output_str, 0, 45,
                             f"Analyzing video for source bitrate ({target / 1e6:.2f} Mbps).", emit=emit)
            video += ["-pass", "2"]
        else:
            video += ["-crf", str(cfg.export_crf_fallback)]
        command = base + video + ["-an"] + progress + [str(video_output)]
        tracker.check_cancel()
        _run_export_pass(command, duration, tracker, input_str, output_str,
                         45 if target else 0, 55 if target else 100,
                         "Encoding H.264 MP4 at source display dimensions.", emit=emit)
        if not video_output.is_file() or not video_output.stat().st_size:
            raise RuntimeError("Export did not produce a video.")
    finally:
        for path in pass_prefix.parent.glob(pass_prefix.name + "*"):
            path.unlink(missing_ok=True)
    if progress_fraction is not None:
        progress_fraction(1.0)


def _audio_encode_args(original_info: VideoInfo) -> list[str]:
    if original_info.audio_codec in {"aac", "mp3", "alac", "ac3", "eac3"}:
        return ["-c:a", "copy"]
    bitrate = min(320000, max(64000, original_info.audio_bitrate or 192000))
    return ["-c:a", "aac", "-b:a", str(bitrate)]


def _mux_audio(
    video_only: Path,
    original_input: Path,
    final_output: Path,
    original_info: VideoInfo,
) -> None:
    """Mux a finished video-only MP4 with audio from the original (copied if compatible)."""
    final_output.parent.mkdir(parents=True, exist_ok=True)
    command = [str(FFMPEG_EXE), "-y", "-i", str(video_only)]
    if original_info.has_audio:
        command += ["-i", str(original_input)]
    command += ["-map", "0:v:0"]
    if original_info.has_audio:
        command += ["-map", "1:a:0?", *_audio_encode_args(original_info)]
    command += ["-c:v", "copy", "-movflags", "+faststart", str(final_output)]
    result = _run(command)
    if result.returncode != 0 or not final_output.is_file() or not final_output.stat().st_size:
        raise RuntimeError("Final mux failed.\n" + result.stdout)


def export_final_output(
    gaze_video_only: Path,
    original_input: Path,
    final_output: Path,
    original_info: VideoInfo,
    tracker: ProgressTracker,
    input_str: str,
    output_str: str,
    cfg: Any = None,
) -> None:
    cfg = settings_module.coerce_settings(cfg)
    final_output.parent.mkdir(parents=True, exist_ok=True)
    video_only = final_output.parent / (".video_only_" + uuid.uuid4().hex + ".mp4")
    try:
        _export_video_only(gaze_video_only, video_only, original_info, cfg, tracker,
                           input_str, output_str, duration_override=original_info.duration or 0.0)
        _mux_audio(video_only, original_input, final_output, original_info)
        if not final_output.is_file() or not final_output.stat().st_size:
            raise RuntimeError("Final export did not produce a video.")
    finally:
        video_only.unlink(missing_ok=True)
    tracker.emit(stage="exporting", stage_progress=100.0,
                 message="Building the final MP4", detail="Final MP4 encoded successfully.",
                 input_path=input_str, output_path=output_str)


def _format_attempt_errors(attempt_errors: list[tuple[IntermediateCodec, _NativeAttemptError]]) -> str:
    return "\n\n".join(
        f"[{cand.fourcc}] {exc.reason}\n"
        f"Command:\n{' '.join(f'\"{c}\"' if ' ' in c else c for c in exc.command)}\n"
        f"Command output:\n{exc.output}"
        for cand, exc in attempt_errors)


def _run_gaze_with_fallback(
    paths: JobPaths,
    info: VideoInfo,
    tracker: ProgressTracker,
    input_str: str,
    output_str: str,
    ordered_codecs: list[IntermediateCodec],
    cfg: Any,
    *,
    progress_fraction: Callable[[float], None] | None = None,
    expected_duration: float | None = None,
    log: logging.Logger | None = None,
) -> tuple[IntermediateCodec, str]:
    errors: list[tuple[IntermediateCodec, _NativeAttemptError]] = []
    for cand in ordered_codecs:
        try:
            produced = run_eye_contact(paths, info, tracker, input_str, output_str, cand,
                                       cfg=cfg, progress_fraction=progress_fraction,
                                       expected_duration=expected_duration)
            return cand, produced
        except _NativeAttemptError as exc:
            errors.append((cand, exc))
            if log is not None:
                log.warning("Native attempt with codec %s failed: %s", cand.fourcc, exc.reason)
            paths.gaze_video_only.unlink(missing_ok=True)
            tracker.check_cancel()
    raise RuntimeError(
        "NVIDIA eye-contact processing failed with every output codec.\n\n"
        + _format_attempt_errors(errors))


class _SegmentAggregator:
    """Merge per-segment progress into one monotonic job progress stream."""

    def __init__(self, plan: list[tuple[float, float | None]], tracker: ProgressTracker,
                 input_str: str, output_str: str) -> None:
        self._plan = plan
        self._tracker = tracker
        self._input_str = input_str
        self._output_str = output_str
        self._fractions = [0.0] * len(plan)
        self._lock = threading.Lock()
        self._last_emit = 0.0

    @staticmethod
    def _phase_for(fraction: float) -> tuple[str, float]:
        """(phase label, percent within that phase) for a segment fraction."""
        if fraction >= 1.0:
            return "Done", 100.0
        if fraction <= 0.0:
            return "Pending", 0.0
        if fraction < _SEG_NORMALIZE_END:
            return "Preparing", fraction / _SEG_NORMALIZE_END * 100.0
        if fraction < _SEG_GAZE_END:
            span = _SEG_GAZE_END - _SEG_NORMALIZE_END
            return "AI correction", (fraction - _SEG_NORMALIZE_END) / span * 100.0
        span = 1.0 - _SEG_GAZE_END
        return "Exporting", (fraction - _SEG_GAZE_END) / span * 100.0

    def segments_payload(self) -> list[dict[str, Any]]:
        payload = []
        for index, (start, end) in enumerate(self._plan):
            fraction = self._fractions[index]
            status = "done" if fraction >= 1.0 else ("running" if fraction > 0 else "pending")
            phase, phase_pct = self._phase_for(fraction)
            payload.append({
                "index": index,
                "start": round(start, 3),
                "end": round(end, 3) if end is not None else None,
                "fraction": round(fraction, 3),
                "status": status,
                "phase": phase,
                "phase_percent": round(max(0.0, min(100.0, phase_pct)), 1),
                "phase_text": f"{phase} {phase_pct:.0f}%" if status == "running" else phase,
            })
        return payload

    def update(self, index: int, fraction: float, *, force: bool = False) -> None:
        with self._lock:
            self._fractions[index] = max(self._fractions[index], max(0.0, min(1.0, fraction)))
            now = time.time()
            if not force and fraction < 1.0 and now - self._last_emit < 0.35:
                return
            self._last_emit = now
            average = sum(self._fractions) / len(self._fractions)
            done = sum(1 for value in self._fractions if value >= 1.0)
            total = len(self._fractions)
            if average < _SEG_NORMALIZE_END:
                stage = "normalizing"
                stage_progress = average / _SEG_NORMALIZE_END * 100.0 if _SEG_NORMALIZE_END else 0.0
                message = "Preparing a clean working copy"
            elif average < _SEG_GAZE_END:
                stage = "processing"
                span = _SEG_GAZE_END - _SEG_NORMALIZE_END
                stage_progress = (average - _SEG_NORMALIZE_END) / span * 100.0 if span else 0.0
                message = "Running local eye-contact correction"
            else:
                stage = "exporting"
                span = 1.0 - _SEG_GAZE_END
                stage_progress = (average - _SEG_GAZE_END) / span * 100.0 if span else 0.0
                message = "Building the final MP4"
            if total > 1:
                running = [
                    f"#{i + 1} {text}"
                    for i, seg in enumerate(self.segments_payload())
                    if seg["status"] == "running"
                    for text in (seg["phase_text"],)
                ]
                if running:
                    detail_text = ("Running in parallel: " if len(running) > 1 else "Running: ") + ", ".join(running)
                    if done:
                        detail_text += f" · {done} of {total} done"
                elif done:
                    detail_text = f"{done} of {total} segments complete"
                else:
                    detail_text = f"Splitting into {total} segments"
            else:
                detail_text = ""
            self._tracker.emit(
                stage=stage,
                stage_progress=max(0.0, min(100.0, stage_progress)),
                message=message,
                detail=detail_text,
                input_path=self._input_str,
                output_path=self._output_str,
                segments=self.segments_payload(),
            )

    def fraction_callback(self, index: int) -> Callable[[float], None]:
        return lambda value: self.update(index, value)


def _process_segment(
    index: int,
    start: float,
    end: float | None,
    *,
    source: Path,
    info: VideoInfo,
    cfg: Any,
    ordered_codecs: list[IntermediateCodec],
    job_root: JobPaths,
    aggregator: _SegmentAggregator,
    user_cancel_event: threading.Event | None,
    stop_event: threading.Event,
    input_str: str,
    output_str: str,
    log: logging.Logger,
) -> Path:
    seg_dir = job_root.job_dir / f"segment_{index:03d}"
    seg_dir.mkdir(parents=True, exist_ok=True)
    tracker = ProgressTracker(None, user_cancel_event, linked_events=(stop_event,))
    seg_paths = JobPaths(
        job_id=f"{job_root.job_id}_s{index}",
        job_dir=seg_dir,
        normalized_input=seg_dir / "normalized.mp4",
        gaze_video_only=seg_dir / "gaze_video_only.avi",
        final_output=seg_dir / "exported.mp4",
    )
    if end is not None:
        expected = end - start
    elif start > 0 and info.duration:
        expected = info.duration - start
    else:
        expected = info.duration
    segment_length = expected if (end is not None or start > 0) else None
    callback = aggregator.fraction_callback(index)

    normalize_input(source, seg_paths.normalized_input, info, tracker, input_str, output_str,
                    start_seconds=start, segment_duration=segment_length,
                    cfg=cfg, progress_fraction=callback)
    tracker.check_cancel()
    normalized_info = inspect_video(seg_paths.normalized_input)
    if (normalized_info.width, normalized_info.height) != (_safe_even(info.display_width), _safe_even(info.display_height)):
        raise RuntimeError(f"Segment {index + 1}: normalized working copy has unexpected dimensions.")
    if expected and normalized_info.duration and abs(normalized_info.duration - expected) > max(0.5, 3 / info.fps):
        raise RuntimeError(f"Segment {index + 1}: normalized working copy has an unexpected duration.")
    tracker.check_cancel()

    cand, produced = _run_gaze_with_fallback(
        seg_paths, info, tracker, input_str, output_str, ordered_codecs, cfg,
        progress_fraction=callback, expected_duration=expected, log=log)
    log.info("Segment %d intermediate codec %s (actual: %s)", index + 1, cand.fourcc, produced or "?")
    seg_paths.normalized_input.unlink(missing_ok=True)
    tracker.check_cancel()

    _export_video_only(seg_paths.gaze_video_only, seg_paths.final_output, info, cfg, tracker,
                       input_str, output_str, duration_override=expected or 0.0,
                       progress_fraction=callback)
    seg_paths.gaze_video_only.unlink(missing_ok=True)
    aggregator.update(index, 1.0, force=True)
    return seg_paths.final_output


def _assemble_output(
    segment_files: list[Path],
    source: Path,
    info: VideoInfo,
    cfg: Any,
    job_dir: Path,
    final_temp: Path,
    tracker: ProgressTracker,
) -> None:
    """Join segment videos and mux the original audio track in one step."""
    cfg = settings_module.coerce_settings(cfg)
    list_file = job_dir / "concat_list.txt"
    assembled_video = job_dir / "assembled_video.mp4"
    try:
        lines = []
        for segment_file in segment_files:
            escaped = str(segment_file).replace("'", "'\\''")
            lines.append(f"file '{escaped}'")
        list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        def _concat(encode: bool) -> None:
            command = [str(FFMPEG_EXE), "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
                       "-map", "0:v:0"]
            if encode:
                target_w = _safe_even(info.display_width)
                target_h = _safe_even(info.display_height)
                command += ["-vf", f"scale={target_w}:{target_h}:flags=lanczos,setsar=1",
                            "-c:v", "libx264", "-preset", cfg.export_preset,
                            "-pix_fmt", "yuv420p", "-r", info.fps_ratio]
                if info.video_bitrate:
                    command += ["-b:v", str(info.video_bitrate)]
                else:
                    command += ["-crf", str(cfg.export_crf_fallback)]
            else:
                command += ["-c:v", "copy"]
            command += ["-an", str(assembled_video)]
            result = _run(command)
            if result.returncode != 0 or not assembled_video.is_file() or assembled_video.stat().st_size == 0:
                raise RuntimeError("Segment assembly failed.\n" + result.stdout)

        def _duration_ok() -> bool:
            if not info.duration:
                return True
            assembled_info = inspect_video(assembled_video)
            return abs((assembled_info.duration or 0.0) - info.duration) <= max(0.5, 3 / info.fps)

        try:
            _concat(False)
            if not _duration_ok():
                raise RuntimeError("Assembled segments have an unexpected duration; re-encoding instead.")
        except RuntimeError:
            _concat(True)
        tracker.check_cancel()
        _mux_audio(assembled_video, source, final_temp, info)
    finally:
        list_file.unlink(missing_ok=True)
        assembled_video.unlink(missing_ok=True)


def _folder_writable(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / f".eyecontact_write_test_{uuid.uuid4().hex}.tmp"
        with probe.open("xb"):
            pass
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _automatic_destination(source: Path, job_paths: JobPaths) -> tuple[Path, bool, Path, str]:
    """Default output beside the source, falling back to ~/Videos, then the run folder.

    Returns ``(path, kept_in_temp, parent, stem)``; ``kept_in_temp`` marks
    the last-resort run-folder output that must survive temp cleanup.
    """
    candidate = automatic_output_path(source)
    if _folder_writable(candidate.parent):
        return candidate, False, candidate.parent, source.stem
    videos = Path.home() / "Videos"
    candidate = videos / candidate.name
    counter = 1
    while candidate.exists():
        candidate = videos / f"{source.stem}_eyecontact_{counter}.mp4"
        counter += 1
    if _folder_writable(videos):
        return candidate, False, videos, source.stem
    return job_paths.final_output, True, job_paths.job_dir, source.stem


def process_video(
    *,
    input_path: str,
    output_path: str = "",
    progress_callback: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
    settings: Any = None,
) -> Path:
    ensure_required_paths()
    cfg = settings_module.coerce_settings(settings, load_from_disk=settings is None)

    source = Path(input_path).resolve()
    destination = Path(output_path).resolve() if output_path else None

    if not source.is_file():
        raise FileNotFoundError(f"Input file not found: {source}")

    if source.suffix.lower() not in VIDEO_EXTENSIONS:
        raise ValueError("Input file must be a common video format.")

    if destination is not None:
        if destination.suffix.lower() != ".mp4":
            raise ValueError("Output file must end with .mp4")
        if destination == source or destination.exists():
            raise FileExistsError("Choose a new output filename; existing files are never overwritten.")

    tracker = ProgressTracker(progress_callback, cancel_event)
    job_paths = _make_job_paths(destination)
    keep_final_in_temp = False
    auto_parent: Path | None = None
    auto_stem = source.stem
    job_succeeded = False
    if destination is None:
        destination, keep_final_in_temp, auto_parent, auto_stem = _automatic_destination(source, job_paths)
    log = logging.getLogger(f"eyecontact.{job_paths.job_id}")
    log.setLevel(logging.INFO)
    log.propagate = False
    handler = logging.FileHandler(job_paths.job_dir / "job.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    try:
        log.info("Processing %s", source)
        tracker.emit(
            stage="preparing",
            stage_progress=5.0,
            message="Inspecting the source file",
            detail="Reading the input metadata and validating the workspace.",
            input_path=str(source),
            output_path=str(destination),
        )

        info = inspect_video(source)
        log.info("Source: %sx%s (%s) %.2ffps duration=%s bitrate=%s audio=%s",
                 info.display_width, info.display_height, info.video_codec or "?",
                 info.fps, info.duration, info.video_bitrate, info.audio_codec or "none")

        if destination != job_paths.final_output:
            # Fail now, not after processing, if the chosen folder is unusable.
            try:
                destination.parent.mkdir(parents=True, exist_ok=True)
                probe_file = destination.parent / f".eyecontact_write_test_{uuid.uuid4().hex}.tmp"
                with probe_file.open("xb"):
                    pass
                probe_file.unlink(missing_ok=True)
            except OSError as exc:
                raise RuntimeError(
                    f"The output folder is not available or writable:\n{destination.parent}\n\n{exc}") from exc
            dest_free = shutil.disk_usage(destination.parent).free
            if dest_free < info.file_size + 5_000_000:
                raise RuntimeError(
                    "Not enough free disk space at the output folder.\n\n"
                    f"Folder: {destination.parent}\n"
                    f"Free space available: {_human_bytes(dest_free)}\n"
                    f"Estimated export size: {_human_bytes(info.file_size + 5_000_000)}")

        # Probe the native writer before spending time on normalization.
        selected_codec = _select_intermediate_codec(source, info, job_paths, tracker, str(source), str(destination), cfg=cfg)
        log.info("Selected intermediate codec: %s (%s)", selected_codec.fourcc, selected_codec.suffix)

        plan = segment_plan(info.duration, cfg.segment_seconds)
        workers = max(1, min(cfg.parallel_segments, len(plan)))
        log.info("Segment plan: %d segment(s) of ~%ss, %d parallel worker(s): %s",
                 len(plan), cfg.segment_seconds, workers,
                 ", ".join(f"{s:.1f}-{(e if e is not None else info.duration or s):.1f}s" for s, e in plan))

        required_temp = _estimate_required_temp_bytes(info, selected_codec)
        if len(plan) > 1:
            # Concurrent segment workers each hold working files at once.
            required_temp += int((workers - 1) * (info.file_size / len(plan)) * 2)
        free_bytes = shutil.disk_usage(TEMP_JOBS_DIR).free

        tracker.emit(
            stage="preparing",
            stage_progress=90.0,
            message="Checking temporary disk space",
            detail=f"Estimated temp space needed: {_human_bytes(required_temp)}. Free space available: {_human_bytes(free_bytes)}.",
            input_path=str(source),
            output_path=str(destination),
        )

        if free_bytes < required_temp:
            raise RuntimeError(
                "Not enough free disk space for safe temporary processing.\n\n"
                f"Estimated temp space needed: {_human_bytes(required_temp)}\n"
                f"Free space available: {_human_bytes(free_bytes)}"
            )

        tracker.emit(
            stage="preparing",
            stage_progress=100.0,
            message="Workspace ready",
            detail="The job folder has been created. Processing is about to begin.",
            input_path=str(source),
            output_path=str(destination),
        )

        tracker.check_cancel()
        # The probed codec goes first; every remaining candidate is a
        # fallback if a segment run fails (e.g. resolution limits).
        ordered_codecs = [selected_codec] + [c for c in _candidate_codecs(info) if c != selected_codec]
        aggregator = _SegmentAggregator(plan, tracker, str(source), str(destination))
        stop_event = threading.Event()
        segment_files: dict[int, Path] = {}

        def _run_segment(index: int, start: float, end: float | None) -> Path:
            return _process_segment(
                index, start, end, source=source, info=info, cfg=cfg,
                ordered_codecs=ordered_codecs, job_root=job_paths, aggregator=aggregator,
                user_cancel_event=cancel_event, stop_event=stop_event,
                input_str=str(source), output_str=str(destination), log=log)

        if len(plan) == 1:
            start, end = plan[0]
            segment_files[0] = _run_segment(0, start, end)
        else:
            first_failure: Exception | None = None
            user_cancelled = False
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = {executor.submit(_run_segment, i, s, e): i for i, (s, e) in enumerate(plan)}
                for future in as_completed(futures):
                    index = futures[future]
                    try:
                        segment_files[index] = future.result()
                    except ProcessingCancelled:
                        if cancel_event is not None and cancel_event.is_set():
                            user_cancelled = True
                        # Otherwise this worker was stopped by a sibling failure.
                    except Exception as exc:  # noqa: BLE001 - reported uniformly below
                        if first_failure is None:
                            first_failure = RuntimeError(f"Segment {index + 1} failed.\n{exc}")
                            stop_event.set()
                            for pending in futures:
                                pending.cancel()
                        log.warning("Segment %d failed: %s", index + 1, exc)
            if user_cancelled or (cancel_event is not None and cancel_event.is_set()):
                raise ProcessingCancelled("Processing cancelled. Your original video is unchanged.")
            if first_failure is not None:
                raise first_failure

        tracker.check_cancel()
        tracker.emit(
            stage="exporting", stage_progress=97.0,
            message="Building the final MP4",
            detail="Joining the processed segments and restoring the original audio." if len(plan) > 1 else "Restoring the original audio.",
            input_path=str(source), output_path=str(destination),
            segments=aggregator.segments_payload(),
        )
        _assemble_output([segment_files[i] for i in range(len(plan))], source, info, cfg,
                         job_paths.job_dir, job_paths.final_output, tracker)
        for segment_file in segment_files.values():
            segment_file.unlink(missing_ok=True)

        # Verify the export is readable before publishing a copy.
        result_info = inspect_video(job_paths.final_output)
        if (result_info.width, result_info.height) != (_safe_even(info.display_width), _safe_even(info.display_height)):
            raise RuntimeError("Unexpected output dimensions.")
        if info.duration and result_info.duration and abs(result_info.duration - info.duration) > max(0.5, 3 / info.fps):
            raise RuntimeError(f"Export duration differs from the source ({result_info.duration:.2f}s vs {info.duration:.2f}s). Inspect the input and job log.")
        if info.has_audio and not result_info.has_audio:
            raise RuntimeError("Expected audio is missing from the export.")
        tracker.check_cancel()
        if destination != job_paths.final_output:
            destination.parent.mkdir(parents=True, exist_ok=True)
            while True:
                try:
                    dst = destination.open("xb")
                    break
                except FileExistsError:
                    if auto_parent is None:
                        raise FileExistsError(
                            "Choose a new output filename; existing files are never overwritten.")
                    counter = 1
                    candidate = auto_parent / f"{auto_stem}_eyecontact.mp4"
                    while candidate.exists():
                        candidate = auto_parent / f"{auto_stem}_eyecontact_{counter}.mp4"
                        counter += 1
                    destination = candidate
            with job_paths.final_output.open("rb") as src, dst:
                try:
                    shutil.copyfileobj(src, dst)
                except Exception:
                    dst.close()
                    destination.unlink(missing_ok=True)
                    raise
        log.info("Source video bitrate: %s bps; export video bitrate: %s bps", info.video_bitrate, result_info.video_bitrate)
        log.info("Exported %s", destination)
        if cfg.keep_job_log and destination != job_paths.final_output:
            try:
                handler.flush()
                shutil.copy2(job_paths.job_dir / "job.log", destination.with_name(f"{destination.stem}_job.log"))
            except OSError as exc:
                log.warning("Could not copy the job log beside the output: %s", exc)
        job_succeeded = True
        tracker.emit(
            stage="cleaning",
            stage_progress=100.0,
            message="Deleting temporary files",
            detail="Removing temporary working videos; keeping the final MP4 and job log.",
            input_path=str(source),
            output_path=str(destination),
            result_path=str(destination),
        )

        return destination
    except ProcessingCancelled:
        log.info("Processing cancelled by the user")
        raise
    except Exception as exc:
        log.exception("Processing failed")
        job_log = job_paths.job_dir / "job.log"
        raise RuntimeError(f"{exc}\n\nJob log: {job_log}") from exc
    finally:
        try:
            handler.flush()
        except Exception:
            pass
        remove_job_dir = bool(job_succeeded and cfg.delete_temp_after and not keep_final_in_temp)
        if not remove_job_dir:
            keep_everything = bool(job_succeeded and not cfg.delete_temp_after)
            if not keep_everything:
                # Keep only the log (and a last-resort temp-folder export);
                # every working media file is removed.
                for segment_dir in job_paths.job_dir.glob("segment_*"):
                    if segment_dir.is_dir():
                        shutil.rmtree(segment_dir, ignore_errors=True)
            cleanup = [job_paths.normalized_input, job_paths.gaze_video_only,
                       *job_paths.job_dir.glob("codec_probe*"),
                       *job_paths.job_dir.glob("assembled_video.mp4"),
                       *job_paths.job_dir.glob("concat_list.txt")]
            if not keep_everything:
                cleanup += [*job_paths.job_dir.glob("gaze_video_only.*")]
                if not keep_final_in_temp:
                    cleanup.append(job_paths.final_output)
            for item in dict.fromkeys(cleanup):
                try:
                    item.unlink(missing_ok=True)
                except OSError:
                    log.warning("Could not remove temporary file %s", item)
        log.removeHandler(handler)
        handler.close()
        if remove_job_dir:
            shutil.rmtree(job_paths.job_dir, ignore_errors=True)

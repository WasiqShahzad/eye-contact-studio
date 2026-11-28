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
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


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


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        creationflags=CREATE_NO_WINDOW,
    )


def dependency_report() -> list[dict[str, Any]]:
    checks = [("Windows x64", os.name == "nt" and __import__("platform").machine().lower() in {"amd64", "x86_64"}, "Windows 10/11, x64"),
              ("FFmpeg", FFMPEG_EXE.is_file(), str(FFMPEG_EXE)),
              ("FFprobe", FFPROBE_EXE.is_file(), str(FFPROBE_EXE)),
              ("NVIDIA SDK", (ARSDK_ROOT / "bin").is_dir(), str(ARSDK_ROOT)),
              ("Model files", ARSDK_MODELS_DIR.is_dir() and any(p.is_file() for p in ARSDK_MODELS_DIR.rglob("*")), str(ARSDK_MODELS_DIR)),
              ("Gaze engine", GZR_EXE.is_file(), str(GZR_EXE)),
              ("Runtime wrapper", GZR_WRAPPER.is_file(), str(GZR_WRAPPER))]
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

    for stream in data.get("streams", []):
        codec_type = stream.get("codec_type")
        if codec_type == "video" and width is None and height is None:
            width = int(stream.get("width") or 0)
            height = int(stream.get("height") or 0)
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
        elif codec_type == "audio" and not has_audio:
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
    )


def _estimate_required_temp_bytes(info: VideoInfo) -> int:
    base = max(info.file_size * 4, 1_200_000_000)
    if info.duration and info.duration > 300:
        base = max(base, int(info.file_size * 5))
    # A lossless YUV intermediate can be much larger than the compressed source.
    # Conservative estimate: roughly uncompressed 4:2:0 plus compressed working files.
    if info.duration:
        base = max(base, int(info.display_width * info.display_height * info.fps * info.duration * 1.5 + 3 * info.file_size))
    return int(base)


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

    def __init__(self, callback: ProgressCallback | None, cancel_event: threading.Event | None = None) -> None:
        self.callback = callback
        self.cancel_event = cancel_event
        self.last_overall = 0.0
        self.start_time = time.time()

    def check_cancel(self, proc: subprocess.Popen | None = None) -> None:
        if self.cancel_event is None or not self.cancel_event.is_set():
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
    ) -> None:
        if self.callback is None:
            return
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
        raise RuntimeError("Could not extract the runtime PATH from the NVIDIA wrapper file.")

    prefix = match.group(1).strip()
    if not prefix:
        raise RuntimeError("The extracted runtime PATH from the NVIDIA wrapper was empty.")

    return prefix


def _gaze_environment() -> dict[str, str]:
    # Interpret the generated CMake wrapper's PATH, without executing a shell.
    prefix = _read_wrapper_path_prefix()
    entries = []
    for raw in prefix.split(";"):
        raw = raw.strip().strip('"')
        if not raw:
            continue
        raw = re.sub(r"%~dp0", lambda _: str(GZR_RELEASE_DIR) + os.sep, raw, flags=re.I)
        raw = os.path.expandvars(raw)
        path = Path(raw)
        entries.append(str(path if path.is_absolute() else (GZR_RELEASE_DIR / path).resolve()))
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([*entries, str(ARSDK_ROOT / "bin"), env.get("PATH", "")])
    env["NVAR_MODEL_DIR"] = str(ARSDK_MODELS_DIR)
    return env


def _gaze_command(paths: JobPaths) -> list[str]:
    return [str(GZR_EXE), f"--model_path={ARSDK_MODELS_DIR}",
            "--offline_mode=true", "--redirect_gaze=true", "--temporal=true",
            "--split_screen_view=false", "--draw_visualization=false",
            "--landmarks_126=false", "--codec=ULY0", "--log=stderr", "--log_level=3",
            f"--in={paths.normalized_input}", f"--out={paths.gaze_video_only}"]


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
        for line in proc.stdout:
            q.put(line.rstrip("\r\n"))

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


def normalize_input(
    input_path: Path,
    normalized_output: Path,
    info: VideoInfo,
    tracker: ProgressTracker,
    input_str: str,
    output_str: str,
) -> None:
    fps_value = info.fps_ratio
    vf = f"fps={fps_value},format=yuv420p,setsar=1"
    if _safe_even(info.display_width) != info.display_width or _safe_even(info.display_height) != info.display_height:
        vf += f",scale={_safe_even(info.display_width)}:{_safe_even(info.display_height)}:flags=lanczos"

    command = [
        str(FFMPEG_EXE),
        "-y",
        "-i",
        str(input_path),
        "-map", "0:v:0",
        "-vf", vf,
        "-an",
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "12",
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
    duration = info.duration or 0.0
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
) -> None:
    command = _gaze_command(paths)

    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        cwd=str(GZR_RELEASE_DIR),
        env=_gaze_environment(),
        creationflags=CREATE_NO_WINDOW,
    )

    q: "queue.Queue[str]" = queue.Queue()
    reader = _start_output_reader(proc, q)
    collected: list[str] = []
    total_frames = int(round((info.duration or 0.0) * info.fps)) if info.duration else None
    normalized_size = paths.normalized_input.stat().st_size if paths.normalized_input.exists() else 1
    expected_total_seconds = max(20.0, (info.duration or 20.0) * 1.6)
    start = time.time()
    last_progress = 0.0

    while proc.poll() is None:
        tracker.check_cancel(proc)
        chunk = _drain_queue(q)
        collected.extend(chunk)

        frame_progress = _parse_frame_progress(chunk, total_frames)
        elapsed = time.time() - start
        size = paths.gaze_video_only.stat().st_size if paths.gaze_video_only.exists() else 0
        size_progress = min(94.0, (size / max(normalized_size, 1)) * 70.0)
        time_progress = min(92.0, (elapsed / expected_total_seconds) * 82.0)
        progress = max(last_progress, 2.0, frame_progress or 0.0, size_progress, time_progress)

        if size > 0:
            detail = f"Temporary AI output: {_human_bytes(size)}"
        else:
            detail = "Launching the NVIDIA eye-contact engine with clean non-demo settings."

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

    if proc.returncode != 0 or not paths.gaze_video_only.exists():
        command_text = " ".join(f'"{c}"' if " " in c else c for c in command)
        raise RuntimeError(
            "NVIDIA eye-contact processing failed.\n\n"
            f"Return code: {proc.returncode}\n\n"
            f"Command:\n{command_text}\n\n"
            f"Command output:\n" + ("\n".join(collected) if collected else "<no output>")
        )

    probe = _run([str(FFPROBE_EXE), "-v", "error", "-select_streams", "v:0",
                  "-show_entries", "stream=codec_name", "-of", "default=nw=1:nk=1", str(paths.gaze_video_only)])
    if probe.returncode or probe.stdout.strip() != "utvideo":
        raise RuntimeError("The NVIDIA engine did not produce the requested Ut Video intermediate. "
                           "Check the native OpenCV codec support; no lossy fallback is used.")

    tracker.emit(
        stage="processing",
        stage_progress=100.0,
        message="Running local eye-contact correction",
        detail="The redirected video stream is ready.",
        input_path=input_str,
        output_path=output_str,
    )


def _run_export_pass(command: list[str], duration: float, tracker: ProgressTracker,
                     input_str: str, output_str: str, progress_start: float,
                     progress_span: float, description: str) -> None:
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

        detail = description
        tracker.emit(
            stage="exporting",
            stage_progress=progress_start + percent * progress_span / 100,
            message="Building the final MP4",
            detail=detail,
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


def export_final_output(
    gaze_video_only: Path,
    original_input: Path,
    final_output: Path,
    original_info: VideoInfo,
    tracker: ProgressTracker,
    input_str: str,
    output_str: str,
) -> None:
    final_output.parent.mkdir(parents=True, exist_ok=True)
    target_w = _safe_even(original_info.display_width)
    target_h = _safe_even(original_info.display_height)
    vf = f"scale={target_w}:{target_h}:flags=lanczos,setsar=1"
    base = [str(FFMPEG_EXE), "-y", "-i", str(gaze_video_only)]
    video = ["-map", "0:v:0", "-vf", vf, "-c:v", "libx264", "-preset", "slow",
             "-pix_fmt", "yuv420p", "-r", original_info.fps_ratio]
    target = original_info.video_bitrate
    duration = original_info.duration or 0.0
    progress = ["-progress", "pipe:1", "-nostats"]
    pass_prefix = final_output.parent / ("x264_pass_" + uuid.uuid4().hex)
    try:
        if target:
            video += ["-b:v", str(target), "-passlogfile", str(pass_prefix)]
            _run_export_pass(base + video + ["-pass", "1", "-an", "-f", "null"] + progress + [os.devnull],
                             duration, tracker, input_str, output_str, 0, 45,
                             f"Analyzing video for source bitrate ({target / 1e6:.2f} Mbps).")
            video += ["-pass", "2"]
        else:
            video += ["-crf", "15"]
        command = base + (["-i", str(original_input)] if original_info.has_audio else []) + video
        if original_info.has_audio:
            command += ["-map", "1:a:0?"]
            if original_info.audio_codec in {"aac", "mp3", "alac", "ac3", "eac3"}:
                command += ["-c:a", "copy"]
            else:
                bitrate = min(320000, max(64000, original_info.audio_bitrate or 192000))
                command += ["-c:a", "aac", "-b:a", str(bitrate)]
        command += ["-movflags", "+faststart"] + progress + [str(final_output)]
        tracker.check_cancel()
        _run_export_pass(command, duration, tracker, input_str, output_str,
                         45 if target else 0, 55 if target else 100,
                         "Encoding final H.264 MP4 at source display dimensions.")
        if not final_output.is_file() or not final_output.stat().st_size:
            raise RuntimeError("Final export did not produce a video.")
    finally:
        for path in pass_prefix.parent.glob(pass_prefix.name + "*"):
            path.unlink(missing_ok=True)
    tracker.emit(stage="exporting", stage_progress=100.0,
                 message="Building the final MP4", detail="Final MP4 encoded successfully.",
                 input_path=input_str, output_path=output_str)


def process_video(
    *,
    input_path: str,
    output_path: str = "",
    progress_callback: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    ensure_required_paths()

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
    if destination is None:
        destination = job_paths.final_output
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
        required_temp = _estimate_required_temp_bytes(info)
        free_bytes = shutil.disk_usage(TEMP_JOBS_DIR).free

        tracker.emit(
            stage="preparing",
            stage_progress=55.0,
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
        normalize_input(source, job_paths.normalized_input, info, tracker, str(source), str(destination))
        tracker.check_cancel()
        run_eye_contact(job_paths, info, tracker, str(source), str(destination))

        if job_paths.normalized_input.exists():
            try:
                job_paths.normalized_input.unlink()
            except OSError:
                pass

        tracker.check_cancel()
        export_final_output(job_paths.gaze_video_only, source, job_paths.final_output, info, tracker, str(source), str(destination))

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
            with job_paths.final_output.open("rb") as src, destination.open("xb") as dst:
                try:
                    shutil.copyfileobj(src, dst)
                except Exception:
                    dst.close()
                    destination.unlink(missing_ok=True)
                    raise
        log.info("Source video bitrate: %s bps; export video bitrate: %s bps", info.video_bitrate, result_info.video_bitrate)
        log.info("Exported %s", destination)
        tracker.emit(
            stage="cleaning",
            stage_progress=100.0,
            message="Deleting temporary files",
            detail="Removing temporary working videos; keeping the final MP4 and job log.",
            input_path=str(source),
            output_path=str(destination),
            result_path=str(job_paths.final_output),
        )

        return destination
    except Exception:
        log.exception("Processing failed")
        # Do not present an incomplete export as successful.
        if job_paths.final_output.exists():
            job_paths.final_output.rename(job_paths.job_dir / "unverified.mp4")
        raise
    finally:
        for item in (job_paths.normalized_input, job_paths.gaze_video_only):
            try:
                item.unlink(missing_ok=True)
            except OSError:
                log.warning("Could not remove temporary file %s", item)
        log.removeHandler(handler)
        handler.close()

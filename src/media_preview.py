"""Read video metadata and extract a small preview without writing files."""
from __future__ import annotations
import base64
from dataclasses import asdict
from pathlib import Path
import subprocess
from . import pipeline


def describe_video(path: Path) -> dict:
    info = pipeline.inspect_video(path)
    result = asdict(info)
    result['name'] = path.name
    result['path'] = str(path)
    result['size_text'] = pipeline._human_bytes(info.file_size)
    result['duration_text'] = pipeline._format_seconds(info.duration)
    result['thumbnail'] = ''
    if pipeline.FFMPEG_EXE.is_file():
        try:
            seek = min(1.0, (info.duration or 0) / 3)
            proc = subprocess.run([str(pipeline.FFMPEG_EXE), '-v', 'error', '-ss', str(seek), '-i', str(path), '-map', '0:v:0', '-frames:v', '1', '-vf', 'scale=640:640:force_original_aspect_ratio=decrease', '-f', 'image2pipe', '-vcodec', 'mjpeg', '-'], capture_output=True, timeout=20, creationflags=pipeline.CREATE_NO_WINDOW)
            if proc.returncode == 0 and proc.stdout:
                result['thumbnail'] = 'data:image/jpeg;base64,' + base64.b64encode(proc.stdout).decode('ascii')
        except (OSError, subprocess.TimeoutExpired):
            pass
    return result

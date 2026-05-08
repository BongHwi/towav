from __future__ import annotations

import array
import json
import sys
import shutil
import subprocess
from pathlib import Path


FFPROBE_TIMEOUT_SECONDS = 30
FFMPEG_TIMEOUT_SECONDS = 300


class MediaToolError(RuntimeError):
    pass


def require_tool(name: str) -> str:
    bundled = find_bundled_tool(name)
    if bundled:
        return str(bundled)
    path = shutil.which(name)
    if not path:
        raise MediaToolError(f"{name} was not found. Install ffmpeg and make sure it is on PATH.")
    return path


def find_bundled_tool(name: str) -> Path | None:
    executable = f"{name}.exe" if sys.platform == "win32" else name
    bases = [
        Path(getattr(sys, "_MEIPASS", "")),
        Path(sys.executable).resolve().parent,
        Path.cwd(),
    ]
    relative_dirs = [
        Path("."),
        Path("ffmpeg"),
        Path("ffmpeg") / "bin",
        Path("vendor") / "ffmpeg" / "bin",
    ]
    for base in bases:
        if not str(base):
            continue
        for relative in relative_dirs:
            candidate = base / relative / executable
            if candidate.exists() and candidate.is_file():
                return candidate
    return None


def probe_duration(input_path: str | Path) -> float:
    ffprobe = require_tool("ffprobe")
    command = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(input_path),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=FFPROBE_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaToolError("ffprobe timed out while reading media duration") from exc
    if result.returncode != 0:
        raise MediaToolError(result.stderr.strip() or "ffprobe failed")
    try:
        duration = float(json.loads(result.stdout)["format"]["duration"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise MediaToolError("could not read media duration") from exc
    if duration <= 0:
        raise MediaToolError("media duration is empty")
    return duration


def read_waveform(
    input_path: str | Path,
    start: float,
    duration: float,
    points: int,
) -> list[float]:
    if duration <= 0:
        return []
    points = max(64, int(points))
    sample_rate = min(12_000, max(800, points * 20))
    ffmpeg = require_tool("ffmpeg")
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, start):.6f}",
        "-t",
        f"{duration:.6f}",
        "-i",
        str(input_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-f",
        "s16le",
        "-",
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            check=False,
            timeout=FFMPEG_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaToolError("ffmpeg timed out while extracting waveform") from exc
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        raise MediaToolError(stderr or "ffmpeg waveform extraction failed")
    samples = array.array("h")
    samples.frombytes(result.stdout)
    if not samples:
        return [0.0] * points

    bucket_size = max(1, len(samples) // points)
    waveform: list[float] = []
    for index in range(0, len(samples), bucket_size):
        bucket = samples[index : index + bucket_size]
        peak = max(abs(value) for value in bucket) / 32768.0
        waveform.append(min(1.0, peak))
        if len(waveform) >= points:
            break
    if len(waveform) < points:
        waveform.extend([0.0] * (points - len(waveform)))
    return waveform


def make_preview_file(
    input_path: str | Path,
    output_path: str | Path,
    start: float,
    duration: float,
) -> None:
    ffmpeg = require_tool("ffmpeg")
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{max(0.0, start):.6f}",
        "-t",
        f"{max(0.001, duration):.6f}",
        "-i",
        str(input_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        str(output_path),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=FFMPEG_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaToolError("ffmpeg timed out while generating preview") from exc
    if result.returncode != 0:
        raise MediaToolError(result.stderr.strip() or "ffmpeg preview generation failed")

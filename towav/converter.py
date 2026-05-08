from __future__ import annotations

import subprocess
from pathlib import Path

from .edit_state import Segment
from .media import MediaToolError, require_tool


SUPPORTED_FORMATS = {"wav", "m4a"}
FFMPEG_TIMEOUT_SECONDS = 300


def parse_time(value: str | float | int | None) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (float, int)):
        seconds = float(value)
    else:
        parts = str(value).strip().split(":")
        if not 1 <= len(parts) <= 3:
            raise ValueError(f"invalid time value: {value}")
        try:
            numbers = [float(part) for part in parts]
        except ValueError as exc:
            raise ValueError(f"invalid time value: {value}") from exc
        seconds = 0.0
        for part in numbers:
            seconds = seconds * 60 + part
    if seconds < 0:
        raise ValueError("time must be non-negative")
    return seconds


def default_output_path(input_path: str | Path, output_format: str, output_name: str | None = None) -> Path:
    output_format = normalize_format(output_format)
    path = Path(input_path)
    stem = validate_output_name(output_name) if output_name is not None else path.stem
    return path.with_name(f"{stem}.{output_format}")


def validate_output_name(output_name: str) -> str:
    stem = output_name.strip()
    if not stem:
        raise ValueError("output name cannot be empty")
    if stem in {".", ".."}:
        raise ValueError("output name must be a filename, not a path")
    if "/" in stem or "\\" in stem:
        raise ValueError("output name must be a filename, not a path")
    if Path(stem).is_absolute() or Path(stem).name != stem:
        raise ValueError("output name must be a filename, not a path")
    return stem


def unique_output_path(path: str | Path) -> Path:
    candidate = Path(path)
    if not candidate.exists():
        return candidate
    for index in range(1, 10_000):
        next_candidate = candidate.with_name(f"{candidate.stem}_{index}{candidate.suffix}")
        if not next_candidate.exists():
            return next_candidate
    raise RuntimeError("could not find an available output filename")


def normalize_format(output_format: str) -> str:
    value = output_format.lower().lstrip(".")
    if value not in SUPPORTED_FORMATS:
        raise ValueError(f"unsupported output format: {output_format}")
    return value


def build_export_command(
    input_path: str | Path,
    output_path: str | Path,
    segment: Segment,
    output_format: str,
    overwrite: bool = False,
) -> list[str]:
    ffmpeg = require_tool("ffmpeg")
    output_format = normalize_format(output_format)
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y" if overwrite else "-n",
        "-ss",
        f"{segment.start:.6f}",
        "-t",
        f"{segment.duration:.6f}",
        "-i",
        str(input_path),
        "-vn",
    ]
    if output_format == "wav":
        command.extend(["-acodec", "pcm_s16le"])
    else:
        command.extend(["-c:a", "aac"])
    command.append(str(output_path))
    return command


def export_segment(
    input_path: str | Path,
    output_path: str | Path,
    segment: Segment,
    output_format: str,
    overwrite: bool = False,
) -> Path:
    output = Path(output_path)
    if not overwrite:
        output = unique_output_path(output)
    command = build_export_command(input_path, output, segment, output_format, overwrite=overwrite)
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=FFMPEG_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaToolError("ffmpeg timed out while exporting audio") from exc
    if result.returncode != 0:
        raise MediaToolError(result.stderr.strip() or "ffmpeg export failed")
    return output

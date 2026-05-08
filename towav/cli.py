from __future__ import annotations

import argparse
from pathlib import Path

from .converter import default_output_path, export_segment, parse_time
from .edit_state import Segment
from .media import MediaToolError, probe_duration


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Trim and convert audio files to WAV or M4A.")
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--format", choices=["wav", "m4a"], required=True, dest="output_format")
    parser.add_argument("--output-name", help="Output stem. Only allowed for a single input.")
    parser.add_argument("--start", help="Trim start time: SS, MM:SS, or HH:MM:SS.")
    parser.add_argument("--end", help="Trim end time: SS, MM:SS, or HH:MM:SS.")
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.output_name and len(args.inputs) > 1:
        parser.error("--output-name can only be used with a single input")

    try:
        start = parse_time(args.start) or 0.0
        end = parse_time(args.end)
        for input_path in args.inputs:
            duration = probe_duration(input_path)
            segment = Segment(start, end if end is not None else duration)
            if segment.end > duration:
                raise ValueError(f"trim end exceeds duration for {input_path}")
            output = default_output_path(input_path, args.output_format, args.output_name)
            written = export_segment(input_path, output, segment, args.output_format, args.overwrite)
            print(written)
    except (ValueError, MediaToolError) as exc:
        parser.exit(1, f"error: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

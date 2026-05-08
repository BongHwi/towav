from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from towav import media
from towav.converter import build_export_command, default_output_path, export_segment, parse_time, unique_output_path
from towav.edit_state import EditState, Segment
from towav.gui import PreviewWorker, WaveformWorker, format_time
from towav.media import MediaToolError


class TimeParsingTests(unittest.TestCase):
    def test_parse_time_formats(self) -> None:
        self.assertEqual(parse_time("12"), 12)
        self.assertEqual(parse_time("1:02"), 62)
        self.assertEqual(parse_time("1:02:03.5"), 3723.5)
        self.assertIsNone(parse_time(None))

    def test_parse_time_rejects_negative(self) -> None:
        with self.assertRaises(ValueError):
            parse_time("-1")

    def test_parse_time_rejects_invalid_text(self) -> None:
        with self.assertRaises(ValueError):
            parse_time("not-a-time")

    def test_format_time_carries_rounded_milliseconds(self) -> None:
        self.assertEqual(format_time(1.9996), "00:02.000")
        self.assertEqual(format_time(59.9996), "01:00.000")
        self.assertEqual(format_time(3599.9996), "1:00:00.000")

    def test_qthread_workers_do_not_shadow_start_method(self) -> None:
        self.assertTrue(callable(WaveformWorker(1, Path("in.mov"), 0.0, 1.0, 100).start))
        self.assertTrue(callable(PreviewWorker(1, Path("in.mov"), Path("preview.wav"), 0.0, 1.0).start))


class PathTests(unittest.TestCase):
    def test_default_output_path_keeps_stem(self) -> None:
        self.assertEqual(default_output_path("/tmp/song.mp3", "wav"), Path("/tmp/song.wav"))

    def test_default_output_path_uses_valid_custom_name(self) -> None:
        self.assertEqual(default_output_path("/tmp/song.mp3", "m4a", " mix.01 "), Path("/tmp/mix.01.m4a"))

    def test_default_output_path_rejects_empty_custom_name(self) -> None:
        with self.assertRaises(ValueError):
            default_output_path("/tmp/song.mp3", "wav", "  ")

    def test_default_output_path_rejects_path_custom_name(self) -> None:
        for output_name in ("../mix", "nested/mix", r"nested\mix", ".", ".."):
            with self.subTest(output_name=output_name):
                with self.assertRaises(ValueError):
                    default_output_path("/tmp/song.mp3", "wav", output_name)

    def test_default_output_path_rejects_unsupported_format(self) -> None:
        with self.assertRaises(ValueError):
            default_output_path("/tmp/song.mp3", "mp3")

    def test_unique_output_path_adds_suffix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "song.wav"
            path.write_text("exists")
            self.assertEqual(unique_output_path(path), Path(tmp) / "song_1.wav")


class EditStateTests(unittest.TestCase):
    def test_apply_trim_uses_current_segment_as_base(self) -> None:
        state = EditState.from_source("song.mp3", 100)
        state.apply_trim(10, 80)
        self.assertEqual(state.segment, Segment(10, 80))
        state.apply_trim(5, 20)
        self.assertEqual(state.segment, Segment(15, 30))
        state.undo()
        self.assertEqual(state.segment, Segment(10, 80))


class CommandTests(unittest.TestCase):
    @mock.patch("towav.converter.require_tool", return_value="/usr/bin/ffmpeg")
    def test_build_export_command(self, _: mock.Mock) -> None:
        command = build_export_command("in.mp3", "out.m4a", Segment(1.5, 4.0), "m4a")
        self.assertIn("-ss", command)
        self.assertIn("1.500000", command)
        self.assertIn("-t", command)
        self.assertIn("2.500000", command)
        self.assertIn("aac", command)

    @mock.patch("towav.converter.require_tool", return_value="/usr/bin/ffmpeg")
    def test_build_export_command_uses_no_overwrite_flag_by_default(self, _: mock.Mock) -> None:
        command = build_export_command("in.mp3", "out.wav", Segment(0.0, 1.0), "wav")
        self.assertIn("-n", command)
        self.assertNotIn("-y", command)

    @mock.patch("towav.converter.require_tool", return_value="/usr/bin/ffmpeg")
    def test_build_export_command_uses_overwrite_flag_when_requested(self, _: mock.Mock) -> None:
        command = build_export_command("in.mp3", "out.wav", Segment(0.0, 1.0), "wav", overwrite=True)
        self.assertIn("-y", command)
        self.assertNotIn("-n", command)

    @mock.patch("towav.converter.subprocess.run")
    @mock.patch("towav.converter.require_tool", return_value="/usr/bin/ffmpeg")
    def test_export_segment_no_overwrite_keeps_ffmpeg_no_clobber(self, _: mock.Mock, run: mock.Mock) -> None:
        run.return_value = mock.Mock(returncode=0, stderr="")

        output = export_segment("in.mp3", "/tmp/out.wav", Segment(0.0, 1.0), "wav", overwrite=False)

        self.assertEqual(output, Path("/tmp/out.wav"))
        command = run.call_args.args[0]
        self.assertIn("-n", command)
        self.assertNotIn("-y", command)

    @mock.patch("towav.converter.unique_output_path", return_value=Path("/tmp/out_1.wav"))
    @mock.patch("towav.converter.subprocess.run")
    @mock.patch("towav.converter.require_tool", return_value="/usr/bin/ffmpeg")
    def test_export_segment_no_overwrite_reports_raced_existing_file(
        self,
        _: mock.Mock,
        run: mock.Mock,
        __: mock.Mock,
    ) -> None:
        run.return_value = mock.Mock(returncode=1, stderr="File '/tmp/out_1.wav' already exists. Exiting.")

        with self.assertRaisesRegex(MediaToolError, "already exists"):
            export_segment("in.mp3", "/tmp/out.wav", Segment(0.0, 1.0), "wav", overwrite=False)

        command = run.call_args.args[0]
        self.assertIn("-n", command)
        self.assertNotIn("-y", command)

    @mock.patch("towav.converter.subprocess.run")
    @mock.patch("towav.converter.require_tool", return_value="/usr/bin/ffmpeg")
    def test_export_segment_timeout_raises_media_tool_error(self, _: mock.Mock, run: mock.Mock) -> None:
        run.side_effect = media.subprocess.TimeoutExpired(["ffmpeg"], timeout=300)

        with self.assertRaisesRegex(MediaToolError, "timed out"):
            export_segment("in.mp3", "/tmp/out.wav", Segment(0.0, 1.0), "wav")

    @mock.patch("towav.converter.subprocess.run")
    @mock.patch("towav.converter.require_tool", return_value="/usr/bin/ffmpeg")
    def test_export_segment_failure_raises_media_tool_error(self, _: mock.Mock, run: mock.Mock) -> None:
        run.return_value = mock.Mock(returncode=1, stderr="bad codec")

        with self.assertRaisesRegex(MediaToolError, "bad codec"):
            export_segment("in.mp3", "/tmp/out.wav", Segment(0.0, 1.0), "wav")


class MediaToolTests(unittest.TestCase):
    @mock.patch("towav.media.subprocess.run")
    @mock.patch("towav.media.require_tool", return_value="/usr/bin/ffprobe")
    def test_probe_duration_reads_json_duration(self, _: mock.Mock, run: mock.Mock) -> None:
        run.return_value = mock.Mock(returncode=0, stdout='{"format": {"duration": "12.5"}}', stderr="")

        self.assertEqual(media.probe_duration("in.mp3"), 12.5)
        self.assertEqual(run.call_args.kwargs["timeout"], media.FFPROBE_TIMEOUT_SECONDS)

    @mock.patch("towav.media.subprocess.run", side_effect=media.subprocess.TimeoutExpired(["ffprobe"], timeout=30))
    @mock.patch("towav.media.require_tool", return_value="/usr/bin/ffprobe")
    def test_probe_duration_timeout_raises_media_tool_error(self, _: mock.Mock, __: mock.Mock) -> None:
        with self.assertRaisesRegex(MediaToolError, "timed out"):
            media.probe_duration("in.mp3")

    @mock.patch("towav.media.subprocess.run")
    @mock.patch("towav.media.require_tool", return_value="/usr/bin/ffprobe")
    def test_probe_duration_rejects_empty_duration(self, _: mock.Mock, run: mock.Mock) -> None:
        run.return_value = mock.Mock(returncode=0, stdout='{"format": {"duration": "0"}}', stderr="")

        with self.assertRaisesRegex(MediaToolError, "empty"):
            media.probe_duration("in.mp3")

    @mock.patch("towav.media.subprocess.run", side_effect=media.subprocess.TimeoutExpired(["ffmpeg"], timeout=300))
    @mock.patch("towav.media.require_tool", return_value="/usr/bin/ffmpeg")
    def test_read_waveform_timeout_raises_media_tool_error(self, _: mock.Mock, __: mock.Mock) -> None:
        with self.assertRaisesRegex(MediaToolError, "timed out"):
            media.read_waveform("in.mp3", 0, 1, 100)

    @mock.patch("towav.media.subprocess.run", side_effect=media.subprocess.TimeoutExpired(["ffmpeg"], timeout=300))
    @mock.patch("towav.media.require_tool", return_value="/usr/bin/ffmpeg")
    def test_make_preview_file_timeout_raises_media_tool_error(self, _: mock.Mock, __: mock.Mock) -> None:
        with self.assertRaisesRegex(MediaToolError, "timed out"):
            media.make_preview_file("in.mp3", "/tmp/out.wav", 0, 1)


if __name__ == "__main__":
    unittest.main()

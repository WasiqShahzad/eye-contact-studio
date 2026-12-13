"""Tests independent of Windows and NVIDIA model execution."""
import json
import shutil
import subprocess
import tempfile
import types
import unittest
import unittest.mock
import threading
from . import media_preview, settings as app_settings
from pathlib import Path
from . import pipeline as p


class Helpers(unittest.TestCase):
    def test_fps(self):
        self.assertAlmostEqual(p._safe_fraction_to_float('30000/1001'), 29.97002997)
        self.assertEqual(p._safe_fraction_to_float('0/0'), 30)
        self.assertEqual(p._safe_fraction_to_float('nan'), 30)

    def test_native_flags(self):
        paths = p.JobPaths('test', Path('job'), Path('in.mp4'), Path('out.avi'), Path('out.mp4'))
        command = p._gaze_command(paths)
        self.assertIn('--draw_visualization=false', command)
        self.assertNotIn('--draw_visualizations=false', command)
        self.assertIn('--codec=ULY0', command)

    def test_codec_candidates_and_lossless_gate(self):
        # The chain must include the working Windows formats with matching
        # container suffixes, in preference order.
        fourccs = [c.fourcc for c in p.INTERMEDIATE_CODECS]
        self.assertEqual(fourccs[:3], ['ULY0', 'avc1', 'MJPG'])
        by_fourcc = {c.fourcc: c for c in p.INTERMEDIATE_CODECS}
        self.assertEqual(by_fourcc['avc1'].suffix, '.mp4')
        self.assertEqual(by_fourcc['avc1'].expected_codecs, frozenset({'h264'}))
        self.assertEqual(by_fourcc['MJPG'].suffix, '.avi')

        def info(duration):
            return p.VideoInfo(width=1920, height=1080, display_width=1920, display_height=1080,
                               rotation_degrees=0, fps=50.0, has_audio=True, duration=duration,
                               file_size=676_000_000, video_bitrate=15_000_000)
        # A 357s 1080p50 lossless intermediate would be ~55 GB raw: skip ULY0.
        long_fourccs = [c.fourcc for c in p._candidate_codecs(info(357.0))]
        self.assertNotIn('ULY0', long_fourccs)
        self.assertEqual(long_fourccs[0], 'avc1')
        # Short clips still get the lossless first attempt.
        short_fourccs = [c.fourcc for c in p._candidate_codecs(info(10.0))]
        self.assertEqual(short_fourccs[0], 'ULY0')

    def test_probe_dimensions(self):
        def info(w, h):
            return p.VideoInfo(width=w, height=h, display_width=w, display_height=h,
                               rotation_degrees=0, fps=30.0, has_audio=False, duration=10.0, file_size=1)
        self.assertEqual(p._probe_dimensions(info(3840, 2160)), (1920, 1080))
        self.assertEqual(p._probe_dimensions(info(1080, 1920)), (1080, 1920))
        self.assertEqual(p._probe_dimensions(info(1280, 720)), (1280, 720))

    def test_short_path(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "a folder with spaces"
            folder.mkdir()
            target = folder / "gaze_video_only.avi"
            short = p._short_path(target)
            self.assertEqual(short.name, "gaze_video_only.avi")
            self.assertLessEqual(len(str(short)), len(str(target)))
            self.assertTrue(short.parent.is_dir())

    def test_inspect_skips_attached_pic_and_metadata_fallbacks(self):
        data = {
            "streams": [
                {"codec_type": "video", "codec_name": "mjpeg", "width": 500, "height": 500,
                 "disposition": {"attached_pic": 1}},
                {"codec_type": "video", "codec_name": "h264", "width": 320, "height": 240,
                 "avg_frame_rate": "30/1", "duration": "4.0", "nb_frames": "120",
                 "disposition": {"attached_pic": 0}},
                {"codec_type": "audio", "codec_name": "aac", "bit_rate": "128000",
                 "disposition": {"attached_pic": 0}},
            ],
            "format": {"duration": "4.0", "bit_rate": "1128000"},
        }
        fake = types.SimpleNamespace(returncode=0, stdout=json.dumps(data))
        with tempfile.TemporaryDirectory() as temp:
            clip = Path(temp) / "clip.mp4"
            clip.write_bytes(b"x" * 1024)
            with unittest.mock.patch.object(p, "_run", return_value=fake):
                info = p.inspect_video(clip)
        self.assertEqual((info.width, info.height), (320, 240))
        self.assertEqual(info.video_codec, "h264")
        self.assertEqual(info.frame_count, 120)
        # No per-stream video bitrate: estimated from container minus audio.
        self.assertEqual(info.video_bitrate, 1_128_000 - 128_000)

    def test_time(self):
        self.assertEqual(p._parse_ffmpeg_time('500', microseconds=True), 0.0005)
        self.assertEqual(p._parse_ffmpeg_time('00:01:02.5'), 62.5)

    def test_rotation_and_dialog(self):
        self.assertEqual(p._extract_rotation_degrees({'side_data_list': [{'rotation': -90}]}), -90)
        self.assertEqual(p.normalize_dialog_result('clip.mp4'), 'clip.mp4')
        self.assertEqual(p._safe_even(641), 640)

    def test_cancel_event(self):
        event = threading.Event()
        tracker = p.ProgressTracker(None, event)
        tracker.check_cancel()
        event.set()
        with self.assertRaises(p.ProcessingCancelled):
            tracker.check_cancel()

    def test_monotonic_progress(self):
        updates = []
        tracker = p.ProgressTracker(updates.append)
        for value in (40, 10, 70):
            tracker.emit(stage='normalizing', stage_progress=value, message='test')
        self.assertEqual([x['overall_progress'] for x in updates], sorted(x['overall_progress'] for x in updates))

    @unittest.skipUnless(p.FFMPEG_EXE.is_file() and p.FFPROBE_EXE.is_file(), 'FFmpeg tools missing')
    def test_media_roundtrip(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source, normalized, intermediate, output = [folder / x for x in ('source.mp4', 'normalized.mp4', 'intermediate.avi', 'output.mp4')]
            subprocess.run([str(p.FFMPEG_EXE), '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x240:rate=30000/1001', '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '4', '-c:v', 'libx264', '-c:a', 'aac', str(source)], check=True)
            info = p.inspect_video(source)
            self.assertTrue(info.has_audio)
            preview = media_preview.describe_video(source)
            self.assertEqual(preview["name"], "source.mp4")
            self.assertTrue(preview["thumbnail"].startswith("data:image/jpeg;base64,"))
            p.normalize_input(source, normalized, info, p.ProgressTracker(None), str(source), str(output))
            self.assertFalse(p.inspect_video(normalized).has_audio)
            # Encode a lossless Ut Video stand-in; no NVIDIA inference is tested here.
            subprocess.run([str(p.FFMPEG_EXE), "-v", "error", "-i", str(normalized), "-c:v", "utvideo", "-pix_fmt", "yuv420p", str(intermediate)], check=True)
            # Intermediate validation accepts the produced codec family and
            # rejects a mismatched expectation.
            uly0 = next(c for c in p.INTERMEDIATE_CODECS if c.fourcc == "ULY0")
            avc1 = next(c for c in p.INTERMEDIATE_CODECS if c.fourcc == "avc1")
            produced = p._validate_intermediate(intermediate, width=320, height=240,
                                                duration=info.duration, fps=info.fps,
                                                allowed_codecs=uly0.expected_codecs)
            self.assertEqual(produced, "utvideo")
            with self.assertRaises(RuntimeError):
                p._validate_intermediate(intermediate, width=320, height=240,
                                         duration=info.duration, fps=info.fps,
                                         allowed_codecs=avc1.expected_codecs)
            with self.assertRaises(RuntimeError):
                p._validate_intermediate(intermediate, width=640, height=480,
                                         duration=info.duration, fps=info.fps,
                                         allowed_codecs=uly0.expected_codecs)
            p.export_final_output(intermediate, source, output, info, p.ProgressTracker(None), str(source), str(output))
            result = p.inspect_video(output)
            self.assertTrue(result.has_audio)
            self.assertEqual((result.width, result.height), (320, 240))
            self.assertEqual(result.fps_ratio, info.fps_ratio)
            self.assertLess(abs(result.duration - info.duration), 0.1)
            self.assertEqual(result.audio_codec, info.audio_codec)
            def audio_hash(path):
                return subprocess.check_output([str(p.FFMPEG_EXE), '-v', 'error', '-i', str(path), '-map', '0:a:0', '-c', 'copy', '-f', 'hash', '-hash', 'sha256', '-'])
            self.assertEqual(audio_hash(source), audio_hash(output))


class SegmentPlanTests(unittest.TestCase):
    def lengths(self, duration, target=60):
        plan = p.segment_plan(duration, target)
        return [round(((e if e is not None else duration) - s), 3) for s, e in plan]

    def test_short_video_stays_whole(self):
        self.assertEqual(p.segment_plan(45), [(0.0, None)])
        self.assertEqual(p.segment_plan(90), [(0.0, None)])  # exactly 1.5x target

    def test_remainder_over_half_is_kept(self):
        # 357s: five 60s cuts + a 57s tail (kept, not redistributed)
        self.assertEqual(self.lengths(357), [60.0] * 5 + [57.0])
        self.assertEqual(self.lengths(91), [60.0, 31.0])
        self.assertEqual(self.lengths(119), [60.0, 59.0])

    def test_remainder_at_or_under_half_redistributes_equally(self):
        # 121s would leave a 1s tail; instead two equal 60.5s segments
        self.assertEqual(self.lengths(121), [60.5, 60.5])
        # 150s: three equal 50s segments, none near 60 but all balanced
        self.assertEqual(self.lengths(150), [50.0, 50.0, 50.0])
        self.assertEqual(self.lengths(120), [60.0, 60.0])

    def test_unknown_duration_is_single_segment(self):
        self.assertEqual(p.segment_plan(None), [(0.0, None)])
        self.assertEqual(p.segment_plan(0), [(0.0, None)])

    def test_automatic_output_path_never_overwrites(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "My Clip.mp4"
            source.write_bytes(b"x")
            first = p.automatic_output_path(source)
            self.assertEqual(first.name, "My Clip_eyecontact.mp4")
            first.write_bytes(b"x")
            self.assertEqual(p.automatic_output_path(source).name, "My Clip_eyecontact_1.mp4")

    def test_aggregator_is_monotonic_and_reports_segments(self):
        updates = []
        tracker = p.ProgressTracker(updates.append)
        plan = [(0.0, 60.0), (60.0, None)]
        agg = p._SegmentAggregator(plan, tracker, "in.mp4", "out.mp4")
        agg.update(0, 0.5, force=True)
        agg.update(1, 0.25, force=True)
        agg.update(0, 1.0, force=True)
        # Fractions never move backwards.
        agg.update(0, 0.1, force=True)
        payload = agg.segments_payload()
        self.assertEqual(payload[0]["fraction"], 1.0)
        self.assertEqual(payload[0]["status"], "done")
        self.assertEqual(payload[0]["phase_text"], "Done")
        self.assertEqual(payload[1]["fraction"], 0.25)
        # 0.25 is past the normalize slice (20/92 ~= 0.217): AI correction phase.
        self.assertEqual(payload[1]["phase"], "AI correction")
        self.assertTrue(payload[1]["phase_text"].startswith("AI correction"))
        overalls = [u["overall_progress"] for u in updates if u.get("segments")]
        self.assertEqual(overalls, sorted(overalls))
        self.assertTrue(updates[-1]["segments"])


class SettingsTests(unittest.TestCase):
    def test_defaults_and_clamping(self):
        cfg = app_settings.Settings().update({
            "segment_seconds": 9999, "parallel_segments": 0, "theme": "nope",
            "normalize_crf": -5, "eyesize_sensitivity": 99, "unknown_key": 1,
        })
        self.assertEqual(cfg.segment_seconds, 300)
        self.assertEqual(cfg.parallel_segments, 1)
        self.assertEqual(cfg.theme, "system")
        self.assertEqual(cfg.normalize_crf, 0)
        self.assertEqual(cfg.eyesize_sensitivity, 6)

    def test_bool_and_float_coercion(self):
        cfg = app_settings.Settings().update({
            "temporal": "false", "multi_person": 1,
            "gaze_yaw_threshold_low": "12.5", "head_pitch_threshold_low": "junk",
        })
        self.assertFalse(cfg.temporal)
        self.assertTrue(cfg.multi_person)
        self.assertEqual(cfg.gaze_yaw_threshold_low, 12.5)
        self.assertEqual(cfg.head_pitch_threshold_low, 15.0)  # junk -> default

    def test_gaze_flags_defaults_and_overrides(self):
        cfg = app_settings.Settings()
        flags = cfg.gaze_flags()
        self.assertIn("--temporal=true", flags)
        self.assertIn("--multi_person=false", flags)
        self.assertNotIn("--use_cuda_graph=true", flags)
        # Thresholds at native defaults are not passed.
        self.assertFalse(any("threshold" in f for f in flags))
        cfg.update({"temporal": False, "use_cuda_graph": True, "gaze_yaw_threshold_low": 12.5})
        flags = cfg.gaze_flags()
        self.assertIn("--temporal=false", flags)
        self.assertIn("--use_cuda_graph=true", flags)
        self.assertIn("--gaze_yaw_threshold_low=12.5", flags)

    def test_save_load_roundtrip_and_corrupt_file(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "settings.json"
            app_settings.save_settings(app_settings.Settings().update({"segment_seconds": 90}), target)
            loaded = app_settings.load_settings(target)
            self.assertEqual(loaded.segment_seconds, 90)
            target.write_text("{ not json", encoding="utf-8")
            self.assertEqual(app_settings.load_settings(target).segment_seconds, 60)

    def test_coerce_settings_forms(self):
        self.assertEqual(app_settings.coerce_settings({"parallel_segments": 3}).parallel_segments, 3)
        self.assertEqual(app_settings.coerce_settings(None).segment_seconds, 60)
        self.assertEqual(app_settings.coerce_settings(app_settings.Settings(segment_seconds=45)).segment_seconds, 45)

    @unittest.skipUnless(p.FFMPEG_EXE.is_file() and p.FFPROBE_EXE.is_file(), 'FFmpeg tools missing')
    def test_segment_assembly_joins_and_restores_audio(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / "source.mp4"
            subprocess.run([str(p.FFMPEG_EXE), '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x240:rate=30',
                            '-f', 'lavfi', '-i', 'sine=frequency=440', '-t', '6',
                            '-c:v', 'libx264', '-c:a', 'aac', str(source)], check=True)
            info = p.inspect_video(source)
            parts = []
            for index, start in enumerate((0, 3)):
                part = folder / f"part{index}.mp4"
                subprocess.run([str(p.FFMPEG_EXE), '-v', 'error', '-ss', str(start), '-i', str(source),
                                '-t', '3', '-map', '0:v:0', '-c:v', 'libx264', '-preset', 'ultrafast',
                                '-pix_fmt', 'yuv420p', '-r', info.fps_ratio, str(part)], check=True)
                parts.append(part)
            final = folder / "joined.mp4"
            p._assemble_output(parts, source, info, app_settings.Settings(),
                               folder, final, p.ProgressTracker(None))
            result = p.inspect_video(final)
            self.assertTrue(result.has_audio)
            self.assertEqual((result.width, result.height), (320, 240))
            self.assertLess(abs(result.duration - info.duration), 0.15)


class BridgeApiTests(unittest.TestCase):
    def test_api_has_no_public_object_attributes_for_pywebview_walker(self):
        # pywebview recursively walks public non-callable attributes of the
        # JS API object when generating the bridge. A public `window`
        # attribute leads into the WinForms object graph
        # (.native.AccessibilityObject.Bounds.Empty...) which never
        # terminates, wedging startup on "Checking setup". The window
        # reference must stay private (underscore-prefixed attributes are
        # skipped by the walker).
        try:
            from .gui import AppApi
        except Exception as exc:  # pywebview unavailable (e.g. non-Windows CI)
            self.skipTest(f'gui bridge unavailable: {exc}')
        api = AppApi()

        class FakeWindow:
            pass

        fake = FakeWindow()
        fake.native = fake  # self-referential, like Bounds.Empty
        api._window = fake

        import inspect as _inspect
        offenders = []
        for name in dir(api):
            if name.startswith('_'):
                continue
            attr = getattr(api, name)
            if not getattr(attr, '_serializable', True):
                continue
            if _inspect.ismethod(attr) or _inspect.isfunction(attr):
                continue
            if _inspect.isclass(attr) or (not callable(attr) and hasattr(attr, '__module__')):
                offenders.append(name)
        self.assertEqual(offenders, [])


if __name__ == '__main__':
    unittest.main()

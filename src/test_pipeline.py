"""Tests independent of Windows and NVIDIA model execution."""
import shutil
import subprocess
import tempfile
import unittest
import threading
from . import media_preview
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


if __name__ == '__main__':
    unittest.main()

"""Entry point for GUI, environment checks and optional command-line processing."""
import argparse
import sys
from . import __version__, pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description="Eye Contact Studio")
    parser.add_argument("--version", action="version", version=f"Eye Contact Studio {__version__}")
    parser.add_argument("--check", action="store_true", help="Check dependency paths")
    parser.add_argument("--input", help="Process a video without the GUI")
    parser.add_argument("--output", default="", help="Optional new MP4 output path (default: beside the input, <name>_eyecontact.mp4)")
    parser.add_argument("--segment-seconds", type=int, default=None, help="Target segment length in seconds (default from settings, 60)")
    parser.add_argument("--parallel-segments", type=int, default=None, help="Segments processed in parallel, 1-4 (default from settings, 2)")
    parser.add_argument("--keep-temp", action="store_true", help="Keep temporary segment files after processing")
    args = parser.parse_args()
    try:
        if args.check:
            for name in ("FFMPEG_EXE", "FFPROBE_EXE", "ARSDK_ROOT", "ARSDK_MODELS_DIR", "GZR_EXE", "GZR_WRAPPER", "TEMP_JOBS_DIR"):
                print(f"{name}: {getattr(pipeline, name)}")
            for check in pipeline.dependency_report():
                print(f"[{'OK' if check['ok'] else 'MISSING'}] {check['name']}: {check['detail']}")
            pipeline.ensure_required_paths()
            print("Required paths exist. Actual GPU processing still needs a video test.")
        elif args.input:
            overrides = {}
            if args.segment_seconds is not None:
                overrides["segment_seconds"] = args.segment_seconds
            if args.parallel_segments is not None:
                overrides["parallel_segments"] = args.parallel_segments
            if args.keep_temp:
                overrides["delete_temp_after"] = False
            print(pipeline.process_video(input_path=args.input, output_path=args.output,
                progress_callback=lambda state: print(f"{state['overall_progress']:5.1f}% {state['message']}"),
                settings=overrides or None))
        else:
            from .gui import main as launch_gui
            launch_gui()
        return 0
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())

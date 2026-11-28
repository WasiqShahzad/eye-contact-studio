"""Entry point for GUI, environment checks and optional command-line processing."""
import argparse
import sys
from . import pipeline


def main() -> int:
    parser = argparse.ArgumentParser(description="Eye Contact Studio")
    parser.add_argument("--version", action="version", version="Eye Contact Studio 1.0.0")
    parser.add_argument("--check", action="store_true", help="Check dependency paths")
    parser.add_argument("--input", help="Process a video without the GUI")
    parser.add_argument("--output", default="", help="Optional new MP4 copy path")
    args = parser.parse_args()
    try:
        if args.check:
            for name in ("FFMPEG_EXE", "FFPROBE_EXE", "ARSDK_ROOT", "ARSDK_MODELS_DIR", "GZR_EXE", "GZR_WRAPPER", "TEMP_JOBS_DIR"):
                print(f"{name}: {getattr(pipeline, name)}")
            pipeline.ensure_required_paths()
            print("Required paths exist. Actual GPU processing still needs a video test.")
        elif args.input:
            print(pipeline.process_video(input_path=args.input, output_path=args.output,
                progress_callback=lambda state: print(f"{state['overall_progress']:5.1f}% {state['message']}")))
        else:
            from .gui import main as launch_gui
            launch_gui()
        return 0
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())

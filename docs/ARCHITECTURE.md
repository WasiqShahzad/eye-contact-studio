# Architecture — for developers and contributors

Eye Contact Studio is a thin, honest orchestration layer: Python owns
media handling, process management and presentation; NVIDIA's proprietary
engine owns gaze inference. Nothing in this repo reimplements the neural
network, and no third-party binaries or model weights are redistributed.

## Module map

| File | Responsibility |
|---|---|
| `main.py` | Thin launcher → `src.cli:main`. |
| `src/cli.py` | Argument parsing (`--check`, `--version`, `--input`, `--output`, `--segment-seconds`, `--parallel-segments`, `--keep-temp`) and dispatch to GUI or headless processing. |
| `src/gui.py` | pywebview desktop bridge (`AppApi`): setup checks, settings get/save/reset, preview/metadata, job start/cancel, folder/log opening. **Keep every attribute private** — see the bridge note below. |
| `src/frontend/index.html` | The entire HTML/CSS/JS interface: Studio, Settings, Setup & system, Help; eight themes; segment plan/progress rendering. No build step. |
| `src/pipeline.py` | Core engine: FFprobe inspection, segment planning, codec probe + candidate selection, per-segment normalize → native inference → export workers, segment assembly + audio restoration, weighted monotonic progress, job-folder lifecycle and cleanup. |
| `src/settings.py` | `Settings` dataclass: defaults, coercion/clamping (`validate()`), JSON persistence (`load_settings`/`save_settings`, atomic replace via `.json.tmp`), path resolution, `gaze_flags()` mapping settings → native-engine flags, and the gaze cache key. |
| `src/media_preview.py` | In-memory still-frame extraction and metadata for the GUI preview (no temp files). |
| `src/setup_windows.ps1` | Guided from-scratch setup: consent + key handling (environment-only), dependency install, NVIDIA feature install, sample fetch, Release x64 build. |
| `src/create_shortcut.ps1` | Desktop shortcut creation with the app icon. |
| `src/launch_windows.bat` | Convenience launcher that keeps a console visible for debugging. |
| `src/test_pipeline.py` | Unit + media-stage tests (24). No NVIDIA hardware required; media tests skip without FFmpeg. |

## Data flow

```text
source video ──FFprobe──► inspection (dims/rotation/fps/duration/bitrate/audio)
                              │
                        segment planner (target T, half-target rule)
                              │
                    codec probe (1 s clip → engine → FFprobe validate)
                              │
              ┌── segment worker ×N (parallel, own subfolder) ──┐
              │  FFmpeg normalize (H.264 MP4, CFR, yuv420p)      │
              │  GazeRedirectionApp.exe (offline, settings flags)│
              │  FFmpeg export (source bitrate target / CRF)     │
              └──────────────────────┬───────────────────────────┘
                              │
                    concat join + original-audio mux
                              │
                    FFprobe verification ──► publish output ──► cleanup
```

Key properties:

- **No partial output.** Assembly/verification happen in the temp job
  folder; the destination file is only produced from a verified export.
  Any segment failure aborts the job.
- **Original is sacred.** Inputs are opened read-only; audio is copied
  from the untouched source at the end.
- **Settings are snapshotted per job** (`coerce_settings`), so mid-job
  edits never corrupt a running pipeline.
- **Progress is weighted and monotonic** (overall 8/20/50/20/2;
  per-segment 20/50/20), reported through a callback dict that includes
  a `segments` payload for UIs that want per-worker phase/percentage.

## The native engine boundary

- Invoked directly (no shell): `GazeRedirectionApp.exe` with
  `--model_path`, `--offline_mode=true`, `--redirect_gaze=true`,
  `--temporal`, `--split_screen_view=false`,
  `--draw_visualization=false` (singular — the upstream parser's actual
  flag; this is what suppresses the demo overlay), plus Settings-derived
  gaze flags and the probed `--codec`.
- DLL locations are read from the sample's generated wrapper script at
  runtime; `--in/--out/--model_path` are converted to 8.3 short paths
  so long MSIX/AppData run paths cannot break the engine; the native
  working directory is the writable job folder.
- Codec candidates: `ULY0` → `avc1` → `MJPG` → `H264`, probed and
  validated per job (see USAGE.md §5). Full-size failures retry the
  remaining candidates automatically; everything is logged.

## Desktop bridge safety (important)

pywebview (`webview/util.py:get_functions`) recursively walks every
non-callable, non-`_`-prefixed attribute of the API object to build the
JS bridge. A public attribute referencing the native window walks the
WinForms graph (`…AccessibilityObject.Bounds.Empty.Empty.…`) forever —
the bridge thread never finishes and the UI hangs at “Checking setup”.
**Rule: every attribute on `AppApi` must be private (`_name`) or a
method.** `BridgeApiTests` in the test suite enforces this. The GUI
additionally polls for bridge readiness and times out the setup check
after 20 s so a bridge failure degrades visibly instead of hanging.

## Settings design

`Settings` is a plain dataclass; `update()` coerces types (bool/int/
float/str with NaN guard) and `validate()` clamps to the ranges in
`_INT_RANGES`/`_FLOAT_RANGES` and whitelists themes/presets. Persistence
is atomic (`*.json.tmp` + `os.replace`) and lock-guarded. Adding a
setting = add the field + default + range; persistence, clamping and
per-job snapshotting come for free. `gaze_flags()` maps engine behaviour
settings to native flags, passing threshold flags **only** when they
differ from upstream defaults (20/20/15/25 low, 30/30/25/30 high).

## Themes

Eight CSS-variable themes in `src/frontend/index.html`: `system`
(resolves from the Windows app-mode registry value, live-updated),
`iris-dark`, `iris-light`, `ocean-dark`, `forest-dark`, `ember-dark`,
`porcelain-light`, `sand-light`. Iris accents derive from the app icon.
Design constraints: flat surfaces, 1 px borders, no gradients/glow,
native Segoe UI, hand-drawn inline SVG icons, tabular numerals,
restrained copy. The native window colour is set from the resolved theme
at launch.

## Paths and environment

Project root derives from `main.py`/module locations (no machine paths
in source). Overrides: `EYE_ARSDK_ROOT`, `EYE_GAZE_RELEASE`,
`EYE_MODELS_DIR`, `EYE_FFMPEG`, `EYE_FFPROBE`, `EYE_RUNS_DIR`,
`EYE_SETTINGS_PATH` (relative → project root). Protected installs
(under Program Files) relocate runs/settings to
`%LOCALAPPDATA%\EyeContactStudio\`; portable installs keep them local.

## Extension guidance

- New UI surfaces: extend `src/frontend/index.html` + bridge methods on
  `AppApi` (methods only — keep attributes private).
- New settings: fields on `Settings` (see above) + controls in the
  Settings page + rows in docs/USAGE.md.
- Pipeline changes: keep video/inference logic in `pipeline.py`,
  thumbnails in `media_preview.py`; use the progress callback's
  `segments` payload rather than GUI-specific channels.
- Tests: extend `src/test_pipeline.py`; media tests must stay
  NVIDIA-free and skip cleanly without FFmpeg.
- Never commit: NGC keys, personal media, `settings.json`, logs, SDK
  contents, vendor build trees, or `__pycache__` (`.gitignore` enforces).

## Testing

```powershell
py -3.12 -m unittest src.test_pipeline -v
py -3.12 main.py --check
```

Verified at 2.0.0 on the maintainer machine (RTX 4050 Laptop):
24/24 unit tests; frontend renders audited in headless Chromium at
1440×950 and 960×650 (no overflow/clipping/script errors, contrast
≥ 5.1:1); end-to-end GPU runs on a 20 s 1080p50 slice and a 104 s
720p30 two-segment clip (57 s, exact duration, temp cleanup confirmed).
Clean-machine and guided-setup re-verification remain maintainer TODOs
before announcing a public release.

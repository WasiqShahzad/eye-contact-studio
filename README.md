<p align="center"><img src="data/Icon.png" width="90" alt="Eye Contact Studio icon"></p>
<h1 align="center">Eye Contact Studio</h1>
<p align="center">Version 2.0.0 · Windows x64 · Local gaze correction<br>By Wasiq Shahzad Kamboh · <a href="CHANGELOG.md">Changelog</a></p>
<p align="center"><a href="#installation-from-scratch">Install</a> · <a href="#usage">Use the app</a> · <a href="#whats-new-in-version-200">What's new in 2.0.0</a> · <a href="#troubleshooting">Troubleshoot</a> · <a href="PUBLISHING.md">Publish</a></p>

Eye Contact Studio corrects eye contact in recorded video, locally on your own GPU. It wraps NVIDIA Maxine gaze redirection with FFmpeg media preparation, source-bitrate-targeted export and original-audio restoration — videos longer than ~90 seconds are cut into roughly one-minute segments and corrected **in parallel**, so work starts almost immediately instead of after a whole-video conversion. Select a recording, process it, review the MP4. Your original file is never modified.

> **This is a source distribution, not a standalone installer.** No NVIDIA model weights, SDK binaries or credentials are included — each user downloads the SDK and models with their own (free) NVIDIA Developer Program account, per NVIDIA's licence terms. Setup is guided and takes one sitting; see [Installation](#installation-from-scratch). A compatible NVIDIA Tensor Core GPU is required.

![Studio workspace](data/screenshots/studio.png)
*Actual interface rendered in Chromium with a simulated desktop bridge; the preview frame is from the author's own recording. Not a GPU inference demonstration.*

## Contents

- [What's new in version 2.0.0](#whats-new-in-version-200)
- [Features](#features)
- [System requirements](#system-requirements)
- [Installation from scratch](#installation-from-scratch)
- [Usage](#usage)
- [Settings reference](#settings-reference)
- [Workflow and algorithms](#workflow-and-algorithms)
- [Outputs, settings file and privacy](#outputs-settings-file-and-privacy)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Limitations and responsible use](#limitations-and-responsible-use)
- [Project structure](#project-structure)
- [Attribution, redistribution and licence](#attribution-redistribution-and-licence)
- [Uninstall](#uninstall)
- [Documentation map](#documentation-map)

---

## What's new in version 2.0.0

2.0.0 is a full rebuild of the processing core and interface around the same architecture (Python + pywebview shell, vendored NVIDIA sample engine, FFmpeg). The complete, itemised list is in [CHANGELOG.md](CHANGELOG.md); the outline:

**Segmented parallel processing**
- Videos are planned into ~60-second segments (configurable 15–300 s): a final remainder over half the target stays whole (357 s → 60×5 + 57 s); a remainder of half or less re-divides the video equally (150 s → 50+50+50). Videos ≤90 s stay in one piece.
- 1–4 segments (default 2) are normalized and corrected concurrently, each in its own subfolder of one temporary job folder. First results start in seconds — no upfront whole-video conversion. Any segment failure aborts cleanly; no partial output is published.
- Segments are joined and your original audio restored bit-for-bit where the codec allows. The whole temp job folder is deleted after success (toggleable).

**Settings system**
- A Settings page covering appearance, segmentation/parallelism, every native gaze-engine toggle and all eight gaze/head thresholds, encoding presets/CRFs, and file cleanup. Values are validated, clamped and stored as JSON; processing settings snapshot per job. Reset-all with confirmation; engine thresholds restore to native defaults in one click.

**Redesigned interface, eight themes**
- System (follows Windows light/dark live, mid-session switches included), Iris Dark/Light (accents derived from the app icon), Ocean, Forest, Ember (dark), Porcelain, Sand (light).
- Segment plan chips before processing; per-segment progress bars with live phase labels (Preparing → AI correction → Exporting); still-frame Original/Corrected comparison; metadata card; cancellation; elapsed/ETA.

**Output handling**
- Default output beside your source: `<name>_eyecontact.mp4` (countered, never overwrites), plus `<name>_job.log`; graceful fallbacks when the source folder is read-only.

**Important fixes**
- **“Unable to open the output video file”** (the native engine rejecting the forced `ULY0` codec on the bundled OpenCV 3.4.6 build): a 1-second codec probe now validates the writer *before* any expensive work, with automatic fallback to high-bitrate H.264/MJPEG. Failures that used to surface after minutes of wasted conversion now take ~3 seconds with reasons in `job.log`.
- **Startup hang on “Checking setup”** (desktop bridge walking an endless UI object graph): fixed, regression-tested; launches reach “Ready to process” in ~1 s.
- Theme-card text clipping, pessimistic disk estimates, long-path handling for the native engine, and `--check` reporting all corrected (details in CHANGELOG.md).

**Verified on the maintainer machine (RTX 4050 Laptop):** 24/24 tests; a 20 s 1080p50 slice processed with bit-identical copied audio; a 104 s 720p30 clip finished in 57 s as two parallel segments with exact duration and temp cleanup; interface audited at two window sizes across all pages and themes. A clean-machine install test is still recommended before public announcement — see [Testing](#testing).

---

## Features

- Local, offline gaze correction via NVIDIA Maxine (`GazeRedirectionApp`), FFmpeg preparation/export, original audio preserved.
- Segmented parallel processing (default 2 × ~60 s) with live per-segment phase/percentage progress and cancellation.
- Eight themes including Windows-following System mode; Iris accents from the app icon.
- Still-frame previews, full source metadata, segment-plan preview, Original/Corrected comparison.
- Complete settings: appearance, segmentation, engine behaviour + thresholds, encoding, cleanup — validated JSON, per-job snapshots.
- Output beside the source by default, never overwriting; job log beside output; Setup & system diagnostics with one-click checks.
- Guided from-scratch setup script (SDK, models, native build), desktop-shortcut script, headless CLI.
- Correct native flags (no demo overlay text in output), probed intermediate codec, source-bitrate-targeted H.264 export.

**Documentation:** [README](README.md) (this file) · [Installation guide](docs/INSTALLATION.md) · [Usage & settings](docs/USAGE.md) · [Troubleshooting](docs/TROUBLESHOOTING.md) · [Architecture](docs/ARCHITECTURE.md) · [Changelog](CHANGELOG.md) · [Publishing](PUBLISHING.md).

---

## System requirements

| Component | Requirement |
|---|---|
| OS | Windows 10/11 x64 (verify your SDK version's supported Windows releases) |
| GPU | Supported NVIDIA Tensor Core GPU (e.g. RTX 4050); confirm architecture in NVIDIA's matrix |
| Driver | Current compatible NVIDIA driver (NVIDIA's Windows guide for the referenced SDK family specifies 570.65+) |
| RAM | 16 GB recommended (not a measured minimum) |
| Disk | 20 GB recommended for setup, plus per-job working space; intermediates can be several GB |
| Python | 3.12 x64 |
| Media | FFmpeg/FFprobe with `libx264` (H.264) and AAC — on PATH or in `data\ffmpeg\bin\` |
| Build | Git, Git LFS, CMake, Visual Studio 2022 Desktop development with C++ |
| Other | PowerShell 7, Edge WebView2 Runtime, NVIDIA NGC CLI + entitled developer account |
| Network | Setup only; the app makes no network calls while processing |

No AMD, Intel-only, CPU-only, macOS or Linux inference backend is provided. A compatible GPU alone is not sufficient: NVIDIA access, matched SDK/feature versions and a successful native build are also required. Do not install a separate CUDA Toolkit unless NVIDIA's instructions for your SDK require it — the CUDA version from `nvidia-smi` is driver compatibility, not a toolkit.

---

## Installation from scratch

Full detail: [docs/INSTALLATION.md](docs/INSTALLATION.md). The short version:

### 01 · Clean copy and prerequisites

Extract the release ZIP (or clone) to a permanent writable folder, e.g. `Documents\EyeContactStudio` (Program Files also works; elevated setup, runtime data in `%LOCALAPPDATA%\EyeContactStudio`). Verify `main.py`, `README.md`, `requirements.txt`, `src/`, `data/`, `docs/` sit directly inside. Open PowerShell there (a bare path is not a command — use `cd "path"`):

```powershell
winget install --id Python.Python.3.12 -e
winget install --id Git.Git -e
winget install --id GitHub.GitLFS -e
winget install --id Kitware.CMake -e
winget install --id Gyan.FFmpeg -e
winget install --id Microsoft.PowerShell -e
winget install --id Microsoft.EdgeWebView2Runtime -e
winget install --id Microsoft.VisualStudio.2022.BuildTools -e
```

In Visual Studio Installer choose **Modify → Desktop development with C++** (MSVC v143 x64/x86 tools, Windows 10/11 SDK, C++ CMake tools). Reopen the terminal and verify: `py -3.12 --version`, `git --version`, `git lfs version`, `cmake --version`, `ffmpeg -version`, `pwsh --version`, `nvidia-smi`. Official download links are in the installation guide.

### 02 · NVIDIA access, NGC CLI, SDK Core

1. Enroll in the [NVIDIA Developer Program](https://developer.nvidia.com/developer-program); open the [Maxine AR SDK collection](https://catalog.ngc.nvidia.com/orgs/nvidia/maxine/collections/maxine_ar_sdk/), follow Get Access for the Developer Program route and accept the terms. Confirm Windows SDK Core access (an API key alone grants nothing).
2. Generate an NGC API key ([personal keys](https://org.ngc.nvidia.com/setup/api-keys), Catalog access). **Never store it in this repo, a screenshot or a commit** — each user needs their own; revoke any key ever shared.
3. Install the [NGC CLI](https://org.ngc.nvidia.com/setup/installers/cli) (Windows 64-bit), then `ngc --version` and `ngc config set` (your key hidden-input; default ASCII output; your actual organisation).
4. Download SDK Core — the author's working version was `1.2.0.0_windows` (skip if you already have the ZIP):

   ```powershell
   New-Item -ItemType Directory -Force -Path .\data\downloads | Out-Null
   ngc registry resource download-version nvidia/maxine/ar_sdk_core:1.2.0.0_windows --dest .\data\downloads
   ```

   401/403/subscription errors → revisit steps 1–3. Extract the ZIP **contents** into `data\ar-sdk` (no extra nesting) and verify `Test-Path .\data\ar-sdk\features\install_feature.ps1` and `.\data\ar-sdk\bin` both return `True`. Windows build only — not Linux/ARM.

### 03 · Guided setup: models + engine build

Open **Developer PowerShell for VS 2022** (elevated for Program Files), `cd` to the project root, and run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\src\setup_windows.ps1
```

Type `YES` at NVIDIA's consent prompt (any capitalisation) and enter your NGC key when asked (hidden input; passed via process environment only, never saved to the project). The script installs Python deps, checks tools, installs the `nvargazeredirection` / `nvarlandmarkdetection` / `nvarfaceboxdetection` features, fetches NVIDIA's sample via Git/LFS into `src\vendor\ar-sdk-samples`, and builds `GazeRedirectionApp` (Release x64). Feature downloads are large — don't interrupt. Retry options: `-SkipFeatures` (if features completed), `-SkipFeatures -CMakePolicyCompat` (CMake 4 policy errors only), `-SampleRef <commit>` (pin the sample). A manual equivalent is documented in INSTALLATION.md §7.

### 04 · Check, launch, shortcut

```powershell
py -3.12 main.py --version   # Eye Contact Studio 2.0.0
py -3.12 main.py --check     # per-component OK/MISSING (files exist; not a GPU proof)
py -3.12 -m unittest src.test_pipeline -v
py -3.12 main.py             # GUI — Ready to process in ~1 s on a healthy install
powershell -NoProfile -ExecutionPolicy Bypass -File .\src\create_shortcut.ps1
```

The shortcut script creates a desktop shortcut with the app icon. `src\launch_windows.bat` is the debug-friendly alternative (console stays visible). No admin rights are needed for everyday processing.

### 05 · Acceptance test (do this before trusting it)

Use a 10–20 s 1080p30 H.264 clip, one well-lit person looking slightly away: Studio → Browse → Process. Confirm: no `Redirected Output` text, natural eye motion/blinking, correct orientation/dimensions/fps, synced audio, near-source bitrate, output beside the source with its job log, no temp leftovers. Then run a >90 s clip and confirm segment chips, parallel phase progress and exact joined duration. Edge cases (portrait, silent, spaced paths, cancel, repeat job) and a clean-PC test are in INSTALLATION.md §8. Keep your previous working install until this passes.

---

## Usage

![Settings page](data/screenshots/settings.png)
*Settings page (simulated bridge render). “System” theme follows Windows light/dark.*

Choose a video (MP4/MOV/MKV/AVI/M4V/WMV) with **Browse video**, `Ctrl+O`, or drag-and-drop. The video card shows resolution, frame rate, duration, size, audio, and the segment plan. Leave the destination unset for `<name>_eyecontact.mp4` beside the source, or pick a new `.mp4` with **Change** (existing files are never overwritten). Click **Process video**: stages, per-segment phase bars, elapsed/ETA and errors are live; the status line mirrors running segments (“Running in parallel: #1 Preparing 42%, #2 Preparing 42%”). Compare stills on the Original/Corrected tabs, open the result with **Open video**, locate it with **Open folder**, inspect **Job log**. **Cancel processing** stops FFmpeg/native work cooperatively. Settings changes apply immediately (appearance) or from the next job (processing).

![Setup checklist](data/screenshots/setup.png)
*Setup & system page with simulated installed dependencies.*

CLI:

```powershell
py -3.12 main.py --check
py -3.12 main.py --input 'clip.mp4'
py -3.12 main.py --input 'clip.mp4' --output 'clip-corrected.mp4'
py -3.12 main.py --input 'long.mp4' --segment-seconds 45 --parallel-segments 3 --keep-temp
```

`--segment-seconds` (15–300) and `--parallel-segments` (1–4) override saved settings for one run; `--keep-temp` retains intermediates. Full reference: [docs/USAGE.md](docs/USAGE.md).

---

## Settings reference

Stored as validated JSON (see [Outputs](#outputs-settings-file-and-privacy)). Defaults at 2.0.0:

| Group | Setting | Default | Range / notes |
|---|---|---|---|
| Appearance | Theme | System | System · Iris Dark/Light · Ocean · Forest · Ember · Porcelain · Sand |
| | Animations | On | — |
| Segments | Segment length | 60 s | 15–300 s; live example for your video in the UI |
| | Segments at once | 2 | 1–4; each multiplies GPU memory use |
| Gaze engine | Temporal optimisation | On | native `--temporal` |
| | Multi-person | Off | `--multi_person` |
| | 126-point landmarks | Off | `--landmarks_126` |
| | Look-away correction + offset max | Off · 5 | `--enable_look_away`, offset 0–10 |
| | Eye-size sensitivity | 3 | 1–6 |
| | CUDA graphs / pinned memory | Off / Off | passed only when enabled |
| | Gaze pitch low/high | 20° / 30° | 0–60°; flags sent only when ≠ native defaults |
| | Gaze yaw low/high | 20° / 30° | |
| | Head pitch low/high | 15° / 25° | |
| | Head yaw low/high | 25° / 30° | |
| Encoding | Normalize preset / CRF | `fast` / 12 | x264 presets; CRF 0–30 |
| | Export preset / CRF fallback | `slow` / 15 | CRF fallback only when source bitrate unknown |
| Files | Delete temp after job | On | whole job folder removed on success |
| | Keep job log beside output | On | `<name>_job.log` |
| | Open folder after job | Off | — |

One-click restore exists for engine thresholds; Reset all (confirmed) restores everything.

---

## Workflow and algorithms

1. **Inspect** — FFprobe reads streams, display dimensions (rotation applied), average FPS, duration, audio and source bitrate; cover-art streams are ignored.
2. **Plan segments** — target T (default 60 s). Duration ≤ 1.5T → one segment. Otherwise cut every T, except: remainder **> T/2** stays as the last segment (357 s → 60×5 + 57 s); remainder **≤ T/2** re-divides the whole video equally (150 s → 50+50+50). Up to the configured parallelism (default 2) segments run concurrently, each in its own job subfolder — correction starts almost immediately.
3. **Codec probe** — before normalization, the native writer is tested on a 1-second clip from the source head and validated with FFprobe. Candidates: `ULY0` (lossless, short clips only, where supported) → `avc1` H.264 MP4 → `MJPG` AVI → `H264`. Rationale: the bundled Windows OpenCV 3.4.6 writer cannot encode Ut Video (`ULY0` fails instantly with “Unable to open the output video file”); `avc1` is NVIDIA's documented Windows path (≈43 Mbps at 1080p30, ≈57 dB PSNR; `MJPG` ≈46 dB — negligible next to a ~15 Mbps source). Full-size failures retry remaining codecs; every attempt is logged in `job.log`.
4. **Per segment** — FFmpeg prepares a constant-frame-rate, video-only H.264 MP4 (CRF 12, `fast`, yuv420p, square pixels, even dimensions) for that segment's range only; then `GazeRedirectionApp.exe` runs directly (no shell) in offline mode with your Settings flags, `--draw_visualization=false` (singular — suppresses the demo overlay at source; see the [upstream source](https://github.com/NVIDIA-Maxine/AR-SDK-Samples/blob/main/apps/GazeRedirectionApp/GazeRedirectionApp.cpp)), `--split_screen_view=false`. The Python code orchestrates; gaze inference is NVIDIA's proprietary network.
5. **Export + assemble** — each corrected segment is encoded (Lanczos back to original display dimensions, source fps ratio, two-pass average-bitrate target or CRF 15 fallback), segments are joined (stream-copy when duration matches, else re-encode), and the first compatible audio stream (AAC/MP3/ALAC/AC-3/E-AC-3) is stream-copied from the untouched original (AAC conversion otherwise). FFprobe then verifies readability, dimensions, expected audio, and duration within max(0.5 s, 3 frames) before publishing.
6. **Cleanup** — the temp job folder is deleted on success (default), `job.log` copied beside output; failures keep only the log.

Progress is weighted overall (8/20/50/20/2) and per segment (20/50/20 for prepare/inference/export), monotonic, with live phase + percentage per segment. FFmpeg reports real progress; inference uses frame reports when available, else an elapsed heuristic. ETA is indicative only. `job.log` contains local paths — review before sharing.

---

## Outputs, settings file and privacy

- **Default output:** `<name>_eyecontact.mp4` beside the source (counter if taken) + `<name>_job.log`. Fallbacks if unwritable: `Videos` folder, then the run folder.
- **Temp work:** one job folder under the runs directory (`%LOCALAPPDATA%\EyeContactStudio\runs` on protected installs such as Program Files; `runs\` beside `main.py` on portable installs; `EYE_RUNS_DIR` overrides). Deleted on success by default; Setup & system → Clear finished job folders sweeps interruptions.
- **Settings file:** `%LOCALAPPDATA%\EyeContactStudio\settings.json` (protected) or `settings.json` beside `main.py` (portable); `EYE_SETTINGS_PATH` overrides. Validated/clamped on load and save — delete to reset. The active path is shown in Settings → Files & cleanup.
- **Env overrides:** `EYE_ARSDK_ROOT`, `EYE_GAZE_RELEASE`, `EYE_MODELS_DIR`, `EYE_FFMPEG`, `EYE_FFPROBE`, `EYE_RUNS_DIR`, `EYE_SETTINGS_PATH` (relative values resolve from the project root). A moved native build must be rebuilt (CMake embeds absolute paths).
- **Privacy:** no network calls during processing; originals never modified; cleanup is ordinary deletion, not secure erasure; killed processes may leave temp files until cleared.

---

## Testing

```powershell
py -3.12 -m unittest src.test_pipeline -v   # 24 tests at 2.0.0
py -3.12 main.py --check
```

Covered: metadata parsing (incl. attached-pic streams), codec candidates/probe validation, the segment-planning half-target rule, settings validation/clamping/round-trip and gaze-flag mapping, monotonic progress aggregation, media normalization/assembly with audio restoration, and a desktop-bridge regression test (no public window attribute). Media tests generate their own clip and skip without FFmpeg; none need NVIDIA hardware.

Maintainer-machine verification for 2.0.0 (RTX 4050 Laptop, driver 621.40): codec probe rejects `ULY0` on the bundled OpenCV 3.4.6 build and selects `avc1`; 20 s 1080p50 slice → exit 0 with bit-identical stream-copied audio and change localized to the face/eye region; synthetic 104 s 720p30 clip → two parallel segments in 57 s, exactly 104.00 s at 1280×720 beside the source, job folder deleted; NVIDIA sample clip processed likewise; all four pages audited in headless Chromium at 1440×950 and 960×650 (no overflow/clipping/errors; contrast ≥ 5.1:1); repeated real launches reach “Ready to process” in ~1 s (`check_setup` ~0.05 s). The guided PowerShell setup and a **clean-machine install have not been re-verified end-to-end** — do that before announcing a public release, record GPU/driver/SDK/feature/sample-commit/Python/FFmpeg/package versions (`nvidia-smi`, `py -3.12 --version`, `py -3.12 -m pip show pywebview`, `ffmpeg -version`, `git rev-parse HEAD` in the sample tree), and visually inspect corrected output (eye motion, blinking, artifacts, audio sync, orientation) across landscape/portrait/silent/spaced-path/cancel/repeat cases plus a >5-minute video.

---

## Troubleshooting

Full table with case notes: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md). Essentials:

| Symptom | What to do |
|---|---|
| `C:\Program` not recognised | Bare paths aren't commands: `cd "path"` / `explorer "path"` / `Test-Path "path"`. |
| Subscription required / HTTP 401/403 | Finish NVIDIA Developer Program enrollment + terms; configure NGC with your actual organisation. |
| `ngc`/`pwsh` not recognised | Install official CLI/PowerShell 7; reopen terminal. |
| SDK `Test-Path` = False | Extract SDK **contents** into `data\ar-sdk` (remove extra nesting). |
| Confirmation rejected in setup | Enter `YES` (any capitalisation accepted). |
| CMake 4 compatibility error | Retry `-SkipFeatures -CMakePolicyCompat` or use CMake 3.x; don't redownload finished features. |
| Access denied in Program Files | Elevate install only; runtime uses LocalAppData runs/settings. |
| Overlay text in output | `--draw_visualization=false` + `--split_screen_view=false` are always passed; test the native sample to isolate. |
| Stuck on “Checking setup” at launch | Fixed in 2.0.0 (bridge object-graph bug). Relaunch; run `--check`; use `launch_windows.bat` for console errors. |
| “Unable to open the output video file” | Native writer codec rejected; the app probes and falls back automatically — see per-codec reasons in the error/`job.log` if all fail. |
| GPU out of memory | Lower Settings → Segments at once to 2 or 1 and retry. |
| Output in `Videos`, not beside source | Source folder unwritable → documented fallback. Pick a destination with Change. |
| Theme not following Windows | Theme must be **System**; toggles apply live. |
| Settings appear to reset | Check the path in Settings → Files & cleanup (protected vs portable; `EYE_SETTINGS_PATH`). |
| Progress looks stuck | Per-segment phase labels move continuously; the overall bar averages queued segments. Check `job.log`; Cancel if truly idle. |
| No/insufficient correction | One well-lit face, modest offset; check thresholds/feature packages; test NVIDIA's sample clip. Extreme gaze may legitimately be left unchanged. |
| Missing DLL after moving the project | Rebuild the sample (`-SkipFeatures`); CMake paths are absolute. Don't fetch DLLs from random sites. |
| GUI won't launch | Python 3.12 + pywebview + WebView2; try CLI to separate GUI vs engine faults. |

---

## Limitations and responsible use

This is not a lossless edit: H.264 normalization, the native 8-bit conversion and the final source-bitrate encode can alter pixels outside the corrected region (measured intermediate quality ≈57 dB PSNR for `avc1`, ≈46 dB for `MJPG`, at 1080p30 — generation loss negligible against the final encode, but the bitrate target is a target, not an equality guarantee). Even-dimension rounding, square-pixel/CFR conversion and incompatible-audio transcoding can alter parameters. HDR/colour metadata, non-H.264 sources, subtitles, chapters, multiple audio tracks and variable-frame timing are not preserved reliably. Wide/4K inputs may hit native codec limits — start at 720p/1080p. Artifacts are possible with large head turns, occlusion, glasses, poor light or multiple people. Parallel segments multiply GPU memory; keep 1–2 on smaller cards. Performance is hardware-specific.

Use only recordings you're authorised to modify, and disclose gaze manipulation where authenticity matters (interviews, evidence, research). This is a creative production utility — not evidence of anyone's attention or intent.

---

## Project structure

```text
EyeContactStudio/
  main.py                     # thin launcher
  requirements.txt            # pywebview>=6.0,<7.0
  README.md  CHANGELOG.md  PUBLISHING.md
  .gitignore
  docs/                       # INSTALLATION / USAGE / TROUBLESHOOTING / ARCHITECTURE
  data/
    Icon.ico  Icon.png        # application icon (shipped)
    README.md                 # what data/ holds per-machine
    screenshots/              # README previews (simulated bridge; author's frame)
    ar-sdk/                   # YOUR NVIDIA SDK + models — downloaded, never shipped
    ffmpeg/bin/               # optional local FFmpeg — yours, never shipped
    downloads/                # setup staging — never shipped
  src/
    cli.py                    # CLI + --check dispatch
    gui.py                    # pywebview bridge (keep attributes private!)
    pipeline.py               # inspection, segmentation, probe, workers, assembly
    settings.py               # validated persistent settings (JSON)
    media_preview.py          # in-memory stills/metadata
    frontend/index.html       # UI: 4 pages, 8 themes, Settings
    setup_windows.ps1         # guided SDK/model/build setup
    create_shortcut.ps1       # desktop shortcut
    launch_windows.bat        # console-visible launcher
    test_pipeline.py          # 24 tests
    vendor/ar-sdk-samples/    # YOUR clone+build of NVIDIA's sample — never shipped
  runs/                       # created at runtime (portable installs) — never shipped
```

---

## Attribution, redistribution and licence

Application workflow, interface and integration are original work by **Wasiq Shahzad Kamboh**; 2.0.0 adds segmented parallel processing, the settings system and the themed interface. The AI engine is NVIDIA Maxine AR SDK's `GazeRedirectionApp` sample ([upstream licence](https://github.com/NVIDIA-Maxine/AR-SDK-Samples/blob/main/LICENSE); SDK terms via NGC); FFmpeg handles media ([legal](https://ffmpeg.org/legal.html)); pywebview hosts the interface ([docs](https://pywebview.flowrl.com/)). **No third-party code, binaries or model weights are redistributed in this package**, and nothing here implies NVIDIA endorsement.

No application licence file is included yet: public visibility is not open-source licensing. Before public distribution, review upstream terms, then select a licence for the author's own code (see [PUBLISHING.md](PUBLISHING.md) §6) and add it as `LICENSE`.

---

## Uninstall

Close the app; back up exported videos/logs you need; delete the app folder and desktop shortcut (admin may be required under Program Files); optionally delete `%LOCALAPPDATA%\EyeContactStudio` (runs + settings) or the portable `runs\`/`settings.json`. Leave shared Python, drivers, Git, Visual Studio and the NGC CLI alone. Revoke an unused NGC key if appropriate.

---

## Documentation map

- [docs/INSTALLATION.md](docs/INSTALLATION.md) — from-scratch setup, guided + manual routes, acceptance test, updates, uninstall.
- [docs/USAGE.md](docs/USAGE.md) — pages walkthrough, every setting explained, CLI reference, file locations, workflow deep-dive.
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — symptom table and case notes (startup hang, codec probe, GPU memory…).
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — module map, data flow, bridge-safety rule, extension guidance.
- [CHANGELOG.md](CHANGELOG.md) — what's new in 2.0.0, itemised, with verification record.
- [PUBLISHING.md](PUBLISHING.md) — maintainer's GitHub/release instructions.

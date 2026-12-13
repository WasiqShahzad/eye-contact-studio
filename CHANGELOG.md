# Changelog

All notable changes to Eye Contact Studio are recorded here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

This changelog begins with **2.0.0**.

---

## 2.0.0 — Segmented processing, settings system and redesigned interface

### Highlights

- **Segmented parallel processing.** Videos are cut into roughly
  one-minute segments and corrected concurrently on the GPU, so work
  begins almost immediately instead of waiting for a whole-video
  conversion first.
- **Full settings system.** Appearance, segmentation, native-engine
  behaviour, encoding and cleanup are configurable in-app, validated,
  clamped and persisted as JSON.
- **Redesigned interface with eight themes**, including System mode that
  follows the Windows light/dark setting.
- **Native codec probe.** The engine's output writer is verified before
  any expensive work, eliminating a class of late failures.

### Added

- **Segmentation planner.** Configurable target segment length
  (15–300 s, default 60 s):
  - cuts fall every target length, except a final remainder longer than
    half the target stays as the last segment
    (e.g. 357 s → 60+60+60+60+60+57);
  - a remainder of half the target or less instead re-divides the whole
    video into equal parts (e.g. 150 s → 50+50+50, no short tail);
  - videos up to 1.5× the target (90 s at the default) stay in one piece.
- **Parallel segment execution** (1–4 segments at once, default 2), each
  in its own subfolder of a single temporary job folder. A failed
  segment stops the job cleanly — no partial output is ever published.
- **Segment assembly:** corrected segments are joined (stream copy when
  duration checks out, re-encode otherwise) and the original audio is
  restored from the untouched source.
- **Live segment plan and per-segment progress** in the Studio view:
  plan chips before processing, then per-segment bars showing the
  current phase — *Preparing*, *AI correction*, *Exporting* — with its
  own percentage, mirrored in the status line
  (e.g. “Running in parallel: #1 Preparing 42%, #2 Preparing 42%”).
- **Settings page** with validated, clamped, per-job-snapshotted options:
  - Appearance: theme and interface animations.
  - Segments: target length (with a live example computed for the
    currently loaded video) and parallelism (1–4).
  - Gaze engine: all native toggles (temporal optimisation, multi-person,
    126-point landmarks, look-away correction + offset, eye-size
    sensitivity, CUDA graphs, pinned memory) and all eight gaze/head
    thresholds, with one-click restore of native defaults.
  - Encoding: normalize/export presets and CRF fallbacks.
  - Files & cleanup: delete temp files, keep job log, open output folder
    after the job; reset-all with confirmation.
- **Eight themes:** System, **Iris Dark / Iris Light** (accents derived
  from the app icon's violet iris), **Ocean, Forest, Ember** (dark) and
  **Porcelain, Sand** (light). System follows the Windows app-mode
  setting live, including mid-session switches; the native window colour
  matches the theme at launch.
- **Still-frame previews** (Original / Corrected comparison), source
  metadata card, cancellation, elapsed time and ETA.
- **Guided setup script** (`src/setup_windows.ps1`) and desktop-shortcut
  script (`src/create_shortcut.ps1`) for a complete from-scratch install.
- **Test suite grew to 24 tests**, covering metadata parsing, codec
  candidates, the segment-planning rule, settings
  validation/round-trip, progress aggregation, media round-trips,
  segment assembly with audio restoration, and desktop-bridge safety.

### Changed

- **Default output location:** beside the source video as
  `<name>_eyecontact.mp4` (counter added if taken, never overwrites),
  with a `<name>_job.log` copy beside it when enabled. Falls back to the
  user `Videos` folder, then to the temporary run folder, when the
  source folder is not writable.
- **Temporary file handling:** all intermediate work (per-segment
  subfolders, codec-probe clips, joined video) lives in one job folder
  under the runs directory and is deleted after a successful job by
  default. Failed/cancelled jobs keep only `job.log`. Setup & system →
  Clear finished job folders removes leftovers from interrupted jobs.
- **Default normalize preset is `fast`** (was slower); quality is
  unchanged at the default CRF 12.
- **Progress reporting** is weighted (8/20/50/20/2) and monotonic;
  per-segment aggregation means the overall bar moves with the workers
  and never backwards.
- **Documentation** renewed for 2.0.0 (this changelog plus detailed
  guides under `docs/`); earlier Word installation guide replaced by
  Markdown so it stays reviewable in GitHub.

### Fixed

- **“Unable to open the output video file” from the NVIDIA engine.**
  The app forced `--codec=ULY0` (Ut Video) into an `.avi`; the bundled
  Windows OpenCV 3.4.6 writer has no Ut Video encoder (and no FFmpeg
  plugin DLL), so the writer failed instantly — after minutes of wasted
  normalization. Fix: a 1-second codec probe runs before normalization,
  validating codec/dimensions/duration with FFprobe, with a fallback
  chain `ULY0` (lossless, short clips only) → `avc1` H.264 MP4 →
  `MJPG` AVI → `H264`. Unsupported codecs now fail in ~3 seconds with
  per-codec reasons in `job.log`. Measured on the maintainer machine
  (RTX 4050, 1080p): `avc1` ≈ 43 Mbps / 56.9 dB PSNR, `MJPG` ≈ 46 dB —
  negligible generation loss against a ~15 Mbps source.
- **App window stuck on “Checking setup” / not responding at launch.**
  Root cause: pywebview builds its JavaScript bridge by recursively
  walking every public attribute of the API object; the API held a
  public reference to the native window whose WinForms object graph
  never terminates (`.Empty` creates a new object on each access), so
  bridge generation looped forever and no API call ever reached Python.
  The reference is now private (`_window`, skipped by the bridge walker),
  with a regression test. Verified: real launches reach
  “Ready to process” in ~1 s; `check_setup` answers in ~0.05 s.
  A 20-second setup-check timeout and load-gated bridge polling remain
  as safety nets.
- **Theme cards clipped** (bottom text cut off by ~9 px) on all eight
  themes — an inline wrapper around block spans generated stray line
  boxes. Fixed with proper block/flex layout.
- **Disk-space estimate** now uses the selected codec (the previous
  estimate assumed ~55 GB of raw frames for a 6-minute 1080p clip; the
  real `avc1` intermediate is ~3 GB). Output writability and free space
  are checked before processing, not after.
- **Native engine invocation hardening:** working directory moved to the
  writable job folder; `--in`/`--out`/`--model_path` converted to 8.3
  short paths so long MSIX run paths cannot break the engine; wrapper
  PATH parsing made tolerant with a DLL-directory fallback.
- **Video inspection:** cover-art (attached-pic) streams skipped,
  stream-duration and container-bitrate fallbacks, reader-thread crash
  on cancel fixed.
- **`--check` output** now prints per-component OK/MISSING (including a
  real `libx264` encoder probe and wrapper-DLL checks).
- **`pywebview` pinned** to `>=6.0,<7.0` (6.2.1 was current at release).

### Verification (maintainer machine, RTX 4050 Laptop)

- 24/24 unit tests pass; `--check` all OK; version reports 2.0.0.
- 20-second slice of a 1080p50 recording: exit 0, audio bit-identical
  to source (stream copy verified by hash), pixel change localized to
  the face/eye region.
- 104-second 720p30 clip: two parallel segments (0–60 s, 60–104 s)
  finished in 57 s; output exactly 104.00 s at 1280×720 beside the
  source; temp job folder deleted afterwards.
- NVIDIA's own gaze-away sample clip processed with the same
  localized-change signature.
- Interface audited at 1440×950 and 960×650 on all pages (Studio idle
  and running, Settings, Setup, Help): no overflow, clipped text,
  broken images, nameless buttons, overlaps or script errors; text
  contrast ≥ 5.1:1 in the seven non-system themes.
- Repeated real-window launches (3×) reach “Ready to process” in ~1 s.
- A clean-machine installation test is still recommended before
  announcing a public release; the guided PowerShell setup has not been
  re-verified end-to-end on a second machine.

### Known limitations

- Windows x64 + supported NVIDIA Tensor Core GPU only; no CPU, AMD,
  Intel-only, macOS or Linux backend.
- Parallel segments multiply GPU memory use; on smaller cards keep
  parallelism at 1–2, especially at 1080p and above.
- Output is H.264-targeted at the source average bitrate — not a
  lossless edit (see README → Limitations).
- No application licence file is included yet; the maintainer selects
  one before public redistribution (see PUBLISHING.md).

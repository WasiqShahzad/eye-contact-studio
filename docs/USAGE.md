# Usage guide — interface, settings, outputs

Companion to the [README](../README.md) and
[INSTALLATION.md](INSTALLATION.md). Covers everyday operation: the four
pages, every setting, the command line, and where files go.

---

## 1. The interface at a glance

The window has a sidebar with four pages — **Studio**, **Settings**,
**Setup & system**, **Help** — plus a gear shortcut to Settings in the
top bar. Interface changes (theme, animations) apply immediately;
processing changes apply from the next job.

![Studio](<../data/screenshots/studio.png>)
*Studio workspace. The preview frame is from the author's own recording;
the interface was rendered with a simulated desktop bridge for
documentation.*

### Studio page

1. **Choose a video** — Browse video, `Ctrl+O`, or drag & drop onto the
   preview area. Supported containers: MP4, MOV, MKV, AVI, M4V, WMV.
2. **Review the video card** — resolution, frame rate, duration, file
   size, audio presence, and the **segment plan** the job will use
   (chips such as `60s ×5` + `57s`). The plan updates live when you
   change segment length in Settings.
3. **Destination (optional)** — leave unset to save beside the source as
   `<name>_eyecontact.mp4`. Use Change to pick a different new `.mp4`
   filename. Existing files are never overwritten; a counter is added
   when a name is taken.
4. **Process video** — stages, per-segment bars with live phase labels
   (Preparing → AI correction → Exporting and each segment's own
   percentage), elapsed time, approximate ETA and errors are shown as
   the job runs. “Running in parallel: #1 Preparing 42%, #2 …” is also
   mirrored in the status line. A segment that looks slow is usually
   just the overall bar averaging in queued segments — watch the
   per-segment labels, they move continuously.
5. **Afterwards** — Original / Corrected tabs compare still frames;
   **Open video**/**Play** opens the result in your default player;
   **Open folder** locates the export; **Job log** opens the processing
   log. Choosing a new input resets the output selection.
6. **Cancel processing** stops active FFmpeg/native work. Cancellation
   is cooperative and can take a moment during metadata probes, output
   copies or GPU shutdown. The app prevents closing mid-job; a failed
   or cancelled job never publishes a partial output.

### Settings page

![Settings](<../data/screenshots/settings.png>)
*Settings — Appearance, Segments, Gaze engine, Encoding and
Files & cleanup. Values are validated and clamped on save and on load.*

### Setup & system page

Dependency checklist (FFmpeg/FFprobe incl. `libx264`, SDK, models, gaze
engine, wrapper DLLs, run/output writability) with **Refresh checks**,
plus **Clear finished job folders** to sweep leftovers from interrupted
jobs. The check itself is instant (~0.1 s in the running app); it proves
files exist, not that the GPU infers — see the acceptance test in
INSTALLATION.md §8.

![Setup](<../data/screenshots/setup.png>)

### Help page

In-app summary of usage, shortcuts and where settings/logs live.

---

## 2. Settings reference

Stored as one JSON document (see §4). Every value is coerced and clamped
on load and on save — a hand-edited or damaged file cannot put the app
into an invalid state. Delete the file to return to defaults. Defaults
below are the 2.0.0 factory values; ranges are the enforced clamps.

### Appearance

| Setting | Default | Range / choices | Meaning |
|---|---|---|---|
| Theme | System | System, Iris Dark, Iris Light, Ocean, Forest, Ember, Porcelain, Sand | System follows the Windows light/dark app mode live, including switches made while the app is open. Iris accents derive from the app icon. |
| Animations | On | On/Off | Interface motion effects. |

### Segments

| Setting | Default | Range | Meaning |
|---|---|---|---|
| Segment length | 60 s | 15–300 s | Target segment duration. See the segmentation rule in §5 (the Settings page shows a live example for your loaded video). |
| Segments at the same time | 2 | 1–4 | Parallel GPU workers. Each worker runs its own native engine instance — higher values multiply GPU memory use and disk I/O. |

### Gaze engine (native `GazeRedirectionApp` flags)

| Setting | Default | Meaning |
|---|---|---|
| Temporal optimisation | On | `--temporal` — temporal smoothing in the native engine. |
| Multi-person | Off | `--multi_person` — process additional detected faces. |
| 126-point landmarks | Off | `--landmarks_126` — denser landmark model. |
| Enable look-away correction | Off | `--enable_look_away` — correct even when gaze is far off-axis… |
| Look-away offset max | 5 | …within this offset cap (0–10). |
| Eye-size sensitivity | 3 | `--eyesize_sensitivity` (1–6). |
| CUDA graphs | Off | `--use_cuda_graph=true` when on. Try only if your stack supports it. |
| Pinned memory | Off | `--use_pinned_memory=true` when on. |
| Gaze pitch threshold (low / high) | 20° / 30° | Angles in degrees (0–60) below/above which correction engages. |
| Gaze yaw threshold (low / high) | 20° / 30° | Horizontal gaze angles. |
| Head pitch threshold (low / high) | 15° / 25° | Head-pose angles. |
| Head yaw threshold (low / high) | 25° / 30° | Horizontal head angles. |

“Restore native defaults” resets all eight thresholds at once. Flags are
only passed to the engine when a value differs from the native default,
so default behaviour is exactly the sample's behaviour.

### Encoding

| Setting | Default | Range | Meaning |
|---|---|---|---|
| Normalize preset | `fast` | x264 presets ultrafast…veryslow | Speed/quality of the per-segment preparation encode (H.264 MP4, CRF below, yuv420p, constant frame rate). |
| Normalize CRF | 12 | 0–30 | Near-lossless preparation quality. Lower = bigger intermediate, better input to the engine. |
| Export preset | `slow` | x264 presets | Final encode speed/quality trade-off. |
| Export CRF fallback | 15 | 0–30 | Used only when the source bitrate could not be measured; normally the export targets the source's average video bitrate instead. |

### Files & cleanup

| Setting | Default | Meaning |
|---|---|---|
| Delete temporary segment files after a job | On | Removes the whole temporary job folder on success. Turn off to inspect intermediates. |
| Keep job log beside output | On | Copies `<name>_job.log` next to the finished video. |
| Open output folder after a job | Off | Explorer opens on the result when a job finishes. |

**Reset all settings** (with confirmation) restores every default above.

Processing-relevant settings are **snapshotted per job**: changing them
mid-job affects the next job, never the running one.

---

## 3. Command line

```powershell
py -3.12 main.py                      # GUI (default)
py -3.12 main.py --check              # dependency report, then exit
py -3.12 main.py --version            # prints "Eye Contact Studio 2.0.0"
py -3.12 main.py --input 'clip.mp4'   # process without the GUI
py -3.12 main.py --input 'clip.mp4' --output 'clip-corrected.mp4'
py -3.12 main.py --input 'long.mp4' --segment-seconds 45 --parallel-segments 3 --keep-temp
```

| Flag | Effect |
|---|---|
| `--check` | Prints each required path and per-component OK/MISSING; exits non-zero via the report if essentials are missing. ~0.6 s cold on the maintainer machine. |
| `--input <path>` | Process a video headlessly. |
| `--output <path>` | New `.mp4` destination. Default: beside the input, `<name>_eyecontact.mp4`. |
| `--segment-seconds <n>` | Overrides saved segment length for this run (15–300). |
| `--parallel-segments <n>` | Overrides saved parallelism for this run (1–4). |
| `--keep-temp` | Keeps temporary segment files after the job (debug). |
| `--version` | Print version and exit. |

Progress prints as `percent + stage message` lines. Headless processing
is the fastest way to confirm whether a failure is GUI-side or
engine-side (see TROUBLESHOOTING.md).

---

## 4. Where files live

**Outputs (default):** `<name>_eyecontact.mp4` beside your source video,
plus `<name>_job.log` (when enabled). Counters prevent overwrites
(`<name>_eyecontact_1.mp4`, …). If the source folder is not writable:
fallbacks are your `Videos` folder, then the temporary run folder.

**Temporary work:** one job folder per job under the runs directory —
`%LOCALAPPDATA%\EyeContactStudio\runs` on protected installs (e.g.
Program Files), `runs\` beside `main.py` on portable installs, or
`EYE_RUNS_DIR` if set. Per-segment subfolders, codec-probe clips and the
joined video all live there. On success the folder is deleted (default
setting); failed/cancelled jobs keep only `job.log`. Setup & system →
Clear finished job folders sweeps leftovers.

**Settings:** `%LOCALAPPDATA%\EyeContactStudio\settings.json` (protected)
or `settings.json` beside `main.py` (portable); `EYE_SETTINGS_PATH`
overrides both. The path in use is shown in Settings → Files & cleanup.

**Environment overrides** (set before launch; relative values resolve
from the project root): `EYE_ARSDK_ROOT`, `EYE_GAZE_RELEASE`,
`EYE_MODELS_DIR`, `EYE_FFMPEG`, `EYE_FFPROBE`, `EYE_RUNS_DIR`,
`EYE_SETTINGS_PATH`.

**Privacy:** the app makes no network calls during media processing and
never modifies your original file. `job.log` contains local paths and
engine output — review before sharing. Cleanup is ordinary deletion, not
secure erasure; if the process is killed, intermediates may remain until
you clear them.

---

## 5. How a job runs (workflow)

1. **Inspect.** FFprobe reads streams, display dimensions (rotation
   applied), average frame rate, duration, audio presence and source
   size/bitrate. Cover-art streams are ignored.
2. **Plan segments.** Target length T (default 60 s):
   - duration ≤ 1.5×T → one segment;
   - otherwise cut every T, but if the final remainder is **> T/2** it
     stays as the last segment (357 s → 60×5 + 57 s);
   - if the remainder is **≤ T/2**, the whole video is re-divided into
     equal near-T parts (150 s → 50+50+50 instead of 60+60+30).
3. **Codec probe (once per job).** The native engine is run on a
   1-second clip from the source head and its output validated with
   FFprobe. Candidate order: `ULY0` (lossless Ut Video — short clips
   only, where supported) → `avc1` H.264 MP4 → `MJPG` AVI → `H264`.
   On the bundled OpenCV 3.4.6 Windows build, `ULY0` is unavailable
   (“Unable to open the output video file”) and `avc1` is selected
   (~43 Mbps at 1080p30, ≈57 dB PSNR vs. the unredirected input).
   Every attempt and reason lands in `job.log`; if the full-size run
   fails, remaining codecs are retried automatically.
4. **Per segment (parallel):** FFmpeg prepares a constant-frame-rate,
   video-only H.264 MP4 (default CRF 12, `fast` preset, yuv420p, square
   pixels, even dimensions) for just that segment's range; then the
   native engine corrects gaze locally/offline
   (`--draw_visualization=false`, `--split_screen_view=false`, plus your
   Settings flags); then the corrected segment is encoded toward the
   source frame-rate ratio and original display dimensions (Lanczos).
5. **Assemble.** Segments are joined with FFmpeg's concat (stream copy
   when duration matches, else re-encode) and the first compatible audio
   stream is stream-copied from your untouched original (AAC if
   conversion is unavoidable). The export is verified with FFprobe —
   dimensions, readability, audio presence, and duration within the
   greater of 0.5 s or three frames — before anything is published.
6. **Clean up.** Temp job folder deleted (unless disabled), job log
   copied beside the output, output folder optionally opened.

Progress weights: inspect 8% · prepare/probe 20% · inference 50% ·
assembly/export 20% · finish 2% (per-segment: 20/50/20). ETA is an
estimate, not a guarantee.

Rough speed reference (maintainer machine, RTX 4050 Laptop): a
104-second 720p30 clip finished in 57 s as two parallel segments;
engine throughput and model load dominate short clips. Your mileage
varies with resolution, segment count and parallelism.

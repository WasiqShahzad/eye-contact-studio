# Troubleshooting

Symptom-first table, then longer notes for the recurring cases. Always
start with `job.log` (Job log button, or beside the output) — it records
every native-engine attempt, codec probe result and FFmpeg invocation.

Quick triage commands from the project root:

```powershell
py -3.12 main.py --check        # which components are missing?
py -3.12 main.py --input 'clip.mp4'   # does it work headless? (separates GUI vs engine)
py -3.12 -m unittest src.test_pipeline -v   # backend sanity without NVIDIA
```

---

## Symptom table

| Symptom | What to do |
|---|---|
| `C:\Program` not recognised (PowerShell) | A bare path is not a command. Use `cd "C:\Program Files\EyeContactStudio"`, `explorer "path"`, or `Test-Path "path"` — always quoted. |
| Subscription required / HTTP 401 or 403 from NGC | Complete NVIDIA Developer Program enrollment, accept the Maxine AR SDK terms, and configure NGC with the organisation your account actually has. An API key alone grants nothing. See INSTALLATION.md §2–§3. |
| `ngc` or `pwsh` not recognised | Install the official NGC CLI / PowerShell 7 and reopen the terminal so PATH refreshes. |
| SDK `Test-Path` returns `False` | You extracted one level too deep (or too shallow). SDK contents — `features\`, `bin\` — must sit directly under `data\ar-sdk`. Move the **contents** up. |
| Setup script rejects your confirmation | Type `YES` and Enter (any capitalisation, spaces trimmed). Lowercase `yes` is accepted too. |
| CMake 4 compatibility error during build | Rerun the guided script with `-SkipFeatures -CMakePolicyCompat`, or use CMake 3.x. Do not redownload features that already succeeded. |
| Access denied under Program Files | Elevate **installation only**. At runtime, jobs/settings live in `%LOCALAPPDATA%\EyeContactStudio`; pick a writable export directory. |
| “Unable to open the output video file” from the NVIDIA engine | The native writer cannot encode the requested codec. Since 2.0.0 the app probes codecs before processing and falls back automatically (`avc1` → `MJPG`…). If every probe fails, per-codec reasons are in the error text and `job.log` — check the driver, rebuild the sample, confirm the models dir. |
| Demo overlay text in the output | Confirm `--draw_visualization=false` (singular) and `--split_screen_view=false` are passed (Settings → Gaze engine enabled/disabled states don't control this; it's hard-coded off). Test the native sample directly to isolate app vs engine. |
| App opens but stays on “Checking setup” / window not responding at launch | Fixed in 2.0.0 (desktop-bridge object-graph bug; see CHANGELOG). On 2.0.0: relaunch once, then run `py -3.12 main.py --check`. If it persists, launch via `src\launch_windows.bat` to see console errors. |
| GUI won't launch at all | Confirm Python 3.12 + `pywebview>=6.0,<7.0` installed and WebView2 present. Try CLI processing to split GUI failure from engine failure. |
| Engine runs out of GPU memory | Lower Settings → Segments at the same time to 2 or 1 (each worker loads its own engine instance) and retry. A failed segment stops the job — no partial output is published. |
| Output landed in `Videos`, not beside the source | The source folder isn't writable, so the documented fallback engaged. Choose a destination with Change, or move the source to a writable folder. |
| Theme doesn't follow Windows | Settings → Theme must be **System**. Toggling Windows light/dark while the app is open is picked up immediately. |
| Settings seem to reset / not saving | Check the path shown in Settings → Files & cleanup. Protected installs use `%LOCALAPPDATA%\EyeContactStudio\settings.json`; portable installs use `settings.json` beside `main.py`; `EYE_SETTINGS_PATH` overrides. A read-only folder falls back to defaults. |
| Low or unexpected output bitrate | Bitrate is a target (source average), not an equality guarantee. Check `job.log` for the measured source bitrate and chosen mode (two-pass vs CRF fallback). |
| Progress appears stuck | Watch the per-segment phase labels — Preparing/AI correction/Exporting percentages move continuously even when the overall bar crawls (it averages queued segments too). Model initialisation on the first segment also takes a few seconds. If nothing moves for minutes, check `job.log` timestamps; Cancel if needed. |
| No gaze correction happens | Use one well-lit face, modest gaze offset, no occlusion. Check Settings thresholds (too-strict low thresholds = no correction), feature packages, and test NVIDIA's sample clip through the app. The engine has angular limits and may legitimately leave extreme gaze unchanged. |
| Missing DLL / native startup failure | Rebuild the sample with the correct SDK location; inspect the generated wrapper next to the exe; verify Visual C++ runtime. Never copy arbitrary DLLs from the internet. Moved the tree? CMake embedded absolute paths — rebuild (`-SkipFeatures`). |
| Codec errors on a test clip | Start from a standard H.264 720p clip. Confirm FFmpeg has `libx264` (`ffmpeg -encoders \| findstr libx264`). |
| Rotation wrong / audio out of sync | Compare source vs output with FFprobe (`-show_streams`). Keep the original; test a short clip. Known limits: HDR/colour metadata, subtitles, chapters, multiple audio tracks and VFR timing are not preserved reliably — see README → Limitations. |
| Invalid destination errors | Pick a new `.mp4` name in a writable directory; check free space in the output location and the runs directory (lossless intermediates can be several GB). |
| Job folders pile up in runs | Successful jobs self-clean by default. Leftovers come from killed/cancelled runs — Setup & system → Clear finished job folders, or delete finished folders under the runs path shown in Settings. |

---

## Case notes

### “Checking setup” hang (fixed in 2.0.0)

pywebview builds its JavaScript bridge by recursively walking **every
public attribute** of the API object. A public reference to the native
window led the walker into the WinForms object graph, where `.Empty`
creates a new object on each access — the walk never terminated, no API
call ever reached Python, and the window sat unresponsive on
“Checking setup”. The reference is now private (`_window`), which the
bridge walker skips, and a regression test guards it. If you ever see
this symptom on a self-built tree, check that no public attribute on the
bridge API object references the window or other live UI objects.

### `Unable to open the output video file` (fixed in 2.0.0)

The native engine's OpenCV `VideoWriter` rejected the requested codec
before inference even started — on the bundled OpenCV 3.4.6 Windows
build, Ut Video (`ULY0`) is unavailable (no FFmpeg plugin DLL), so this
error appeared *after* minutes of normalization. The app now probes
each candidate codec on a 1-second clip upfront and validates output
with FFprobe, so this class of failure costs ~3 seconds, not a wasted
job. If all probes fail: read the per-codec reasons in `job.log`, verify
the GPU driver, rebuild the sample (INSTALLATION.md §5/§7), and confirm
`EYE_MODELS_DIR` (if used) points at the real models folder.

### Slow first segment

The first segment pays engine/model initialisation plus the codec probe.
On large (1080p50) sources the normalize step can also dominate early
progress. The segment's own phase label shows exactly which stage is
running; `job.log` timestamps confirm the split.

### Parallelism vs. memory

Segments run as independent native processes. 2 is the safe default;
3–4 only if your GPU has VRAM to spare, and expect diminishing returns
once the GPU saturates. If a job dies with an out-of-memory error,
drop to 1 and retry — correctness is unaffected, only speed.

---

## Reporting a bug

Attach: `job.log`, `py -3.12 main.py --check` output, `nvidia-smi`
output, and the versions of Python/FFmpeg/SDK/sample commit. Remove
local paths/secrets you don't want public before posting. Never attach
an NGC key or your `settings.json` credentials-adjacent files (settings
contain no secrets, but paths may identify you).

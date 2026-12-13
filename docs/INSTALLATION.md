# Installation guide — from scratch to a working app

This guide takes you from a clean Windows machine to a launching
Eye Contact Studio, then through the guided NVIDIA setup, your first
real processing job, and a desktop shortcut. It is the detailed companion
to the [README](../README.md); if you only need the short version, the
README's installation section is sufficient.

> **What this project is:** a Python + pywebview desktop shell around
> NVIDIA's Maxine gaze-redirection engine (`GazeRedirectionApp`) and
> FFmpeg. The app itself is small; most of the setup effort is obtaining
> NVIDIA's SDK and models (licence-bound, so every user downloads them
> with their own account) and building NVIDIA's sample application once.

---

## 0. Before you begin

### System requirements

| Component | Requirement | Notes |
|---|---|---|
| OS | Windows 10/11 x64 | Verify your SDK version's supported Windows releases |
| GPU | Supported NVIDIA Tensor Core GPU (e.g. RTX 4050) | Check NVIDIA's compatibility matrix; a CUDA-capable card is not enough by itself — you also need SDK access and a successful build |
| Driver | Current compatible NVIDIA driver | NVIDIA's Windows guide for the referenced SDK family specifies 570.65 or later |
| RAM | 16 GB recommended | Not a measured minimum |
| Disk | 20 GB recommended for setup | Plus working space per job; lossless intermediates can be large |
| Python | 3.12 x64 | Global or user-site packages both fine |
| Media tools | FFmpeg + FFprobe with `libx264` (H.264) and AAC | On PATH, or placed in `data\ffmpeg\bin\` |
| Build tools | Git, Git LFS, CMake, Visual Studio 2022 “Desktop development with C++” | Only needed to build the NVIDIA sample once |
| Shell | PowerShell 7 | Installed alongside Windows PowerShell 5.1 |
| Runtime | Microsoft Edge WebView2 Runtime | Usually present on Windows 10/11; install if missing |
| NVIDIA access | Developer Program account + NGC CLI + API key | See §4 — required for SDK and model downloads |
| Network | Required during setup | The app makes no network calls while processing video |

**Not supported:** AMD / Intel-only / CPU-only inference, macOS, Linux.
There is no fallback backend.

**Do not install a separate CUDA Toolkit** unless NVIDIA's instructions
for your chosen SDK version specifically require it. The CUDA version
printed by `nvidia-smi` is the driver's compatibility report, not proof
that a toolkit is installed — and none is needed for the guided setup.

### Choose an install location

Extract the release ZIP (or clone the repository) and keep the inner
`EyeContactStudio` folder in a **permanent** location. Two good choices:

- **Recommended — writable:** e.g. `Documents\EyeContactStudio`. Setup,
  rendering and settings all work without elevation.
- **`C:\Program Files\EyeContactStudio`** — also works, but setup steps
  must run in an elevated (Administrator) PowerShell, and at runtime the
  app stores job folders and `settings.json` under
  `%LOCALAPPDATA%\EyeContactStudio\` instead of beside `main.py`.

Either way: keep any previous working installation and your saved SDK
archive outside the new folder until the new one passes the acceptance
test in §9. You do **not** need to uninstall a working Python, driver or
other shared tools to test a fresh app folder.

Verify the layout — these must sit directly inside the project root:

```text
EyeContactStudio/
  main.py
  README.md
  CHANGELOG.md
  requirements.txt
  data/
  src/
  docs/
```

Open PowerShell in that folder (type `powershell` into the File Explorer
address bar, or `cd "path"` in a terminal). **A bare path is not a
command** — `cd "path"` navigates, `explorer "path"` opens, `Test-Path
"path"` checks. All commands below assume you are in the project root.

---

## 1. Install system prerequisites

Install only what is missing. With Windows Package Manager:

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

If a package is unavailable via `winget`, use the official downloads:
[Python](https://www.python.org/downloads/) ·
[Git](https://git-scm.com/install/windows) ·
[Git LFS](https://git-lfs.com/) ·
[CMake](https://cmake.org/download/) ·
[FFmpeg](https://ffmpeg.org/download.html) ·
[PowerShell](https://learn.microsoft.com/powershell/scripting/install/installing-powershell-on-windows) ·
[WebView2](https://developer.microsoft.com/microsoft-edge/webview2/) ·
[Visual Studio](https://visualstudio.microsoft.com/downloads/).

### Visual Studio workload (easy to miss)

The base Build Tools install is **not** enough. In Visual Studio
Installer: **Modify → Desktop development with C++**, and make sure these
components are selected:

- MSVC v143 – VS 2022 C++ x64/x86 build tools
- Windows 10/11 SDK
- C++ CMake tools for Windows

Visual Studio 2022 Community with the same components is also suitable.

Reopen your terminal after installing so `PATH` refreshes, then verify
everything responds:

```powershell
py -3.12 --version
git --version
git lfs version
cmake --version
ffmpeg -version
ffprobe -version
pwsh --version
nvidia-smi
& "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
```

Expect: version output for each tool, your GPU listed by `nvidia-smi`,
and a Visual Studio installation path from the last command. PowerShell 7
(`pwsh`) coexists with Windows PowerShell 5.1; the guided setup launches
from either and invokes NVIDIA's installer using PowerShell 7.

If FFmpeg is not on `PATH`, you may instead place official `ffmpeg.exe`
and `ffprobe.exe` builds in `data\ffmpeg\bin\` — the app checks there too.

---

## 2. Obtain NVIDIA Developer Program access

The SDK and models are not redistributed with this project; each user
downloads them under their own entitlement.

1. Create or sign into an NVIDIA account and enroll in the
   [Developer Program](https://developer.nvidia.com/developer-program);
   complete any verification requests.
2. Open the
   [Maxine AR SDK collection](https://catalog.ngc.nvidia.com/orgs/nvidia/maxine/collections/maxine_ar_sdk/)
   and follow **Get Access / Getting Started** for the Developer Program
   route, accepting the applicable terms. Confirm your account can access
   the **Windows SDK Core**. An API key alone does not grant entitlement.
3. If the site shows “Subscription required”, resolve Developer Program
   access first — do not assume a paid enterprise subscription is needed.
4. Go to [NGC personal API keys](https://org.ngc.nvidia.com/setup/api-keys),
   generate a key with NGC Catalog access, and keep it secret:
   - never save it in a project file, screenshot, commit, issue or chat;
   - never reuse anyone else's key;
   - revoke any key that was ever shared in an archive.
5. Account flows vary by region/organisation; follow what your account shows.

---

## 3. Install and configure the NGC CLI

Download and install the Windows 64-bit CLI from NVIDIA's
[CLI installer page](https://org.ngc.nvidia.com/setup/installers/cli)
(verify the installer hash if one is provided). Close and reopen
PowerShell, return to the project root, then:

```powershell
ngc --version
ngc config set
```

During `ngc config set`:

- enter **your own** API key when prompted (input is hidden — normal);
- accept the default ASCII output format (just press Enter);
- select the organisation actually shown for your entitled account —
  do not copy someone else's ID. If `no-org` is your valid configuration,
  accept it;
- for team, press Enter for `no-team` if that is the only option,
  otherwise select your entitled team.

The CLI stores its configuration outside this repository, in its own
per-user location. Protect it; never paste configuration output that
contains credentials into an issue or screenshot.

---

## 4. Download and extract the SDK Core (Windows)

The author's working installation used SDK Core `1.2.0.0_windows`. If you
already have that SDK ZIP saved, skip the download and go straight to
extraction.

```powershell
New-Item -ItemType Directory -Force -Path .\data\downloads | Out-Null
ngc registry resource download-version nvidia/maxine/ar_sdk_core:1.2.0.0_windows --dest .\data\downloads
explorer .\data\downloads
```

- HTTP 401/403 or a subscription error → revisit §2–§3 and confirm
  entitlement and organisation.
- The exact version may later become unavailable; pick a compatible
  version from NVIDIA only after checking sample/feature compatibility.
- Download the **Windows** build only — not Linux, not Windows ARM.

Now create the target and extract into it:

```powershell
New-Item -ItemType Directory -Force -Path .\data\ar-sdk | Out-Null
explorer .\data\ar-sdk
```

Find the SDK ZIP inside the downloaded resource subfolder and use
**Extract All** into `data\ar-sdk`. If extraction creates a nested
version-named folder, move the **contents** up one level. Do not rename
or delete individual SDK files. Verify:

```powershell
Test-Path .\data\ar-sdk\features\install_feature.ps1
Test-Path .\data\ar-sdk\bin
```

Both must return `True`:

```text
EyeContactStudio/
  data/
    ar-sdk/
      bin/
      features/install_feature.ps1
      ... other NVIDIA files
  src/
  main.py
```

---

## 5. Guided setup: models + native engine build

Open **Developer PowerShell for VS 2022** from the Start menu (for a
Program Files install: Run as administrator). Navigate to the project
root (quoted path), then run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\src\setup_windows.ps1
```

What happens, in order:

1. **License/consent prompt** — read it, type `YES` and press Enter
   (the setup script accepts any capitalisation and trims spaces).
2. **NGC key prompt** — enter your key; hidden input is normal. The key
   is passed to NVIDIA's installer via the process environment for this
   run only. It is **not written to any project file**. (The NGC CLI's
   own stored configuration from §3 is separate and remains yours to
   protect.)
3. Python dependencies install from `requirements.txt`.
4. Tools are checked (Python, Git/LFS, CMake, VS C++ tools, FFmpeg).
5. NVIDIA's feature installer fetches the gaze-redirection, landmark and
   face-box features (`nvargazeredirection`, `nvarlandmarkdetection`,
   `nvarfaceboxdetection`) — GPU-specific pieces are selected by NVIDIA.
   **This takes time and substantial disk space. Do not interrupt it.**
6. The upstream sample (`NVIDIA-Maxine/AR-SDK-Samples`) is fetched via
   Git + Git LFS into `src\vendor\ar-sdk-samples`.
7. `GazeRedirectionApp` is compiled in **Release, x64**.

Useful variations:

- **Retry after features completed but CMake failed:** rerun with
  `-SkipFeatures` (do not skip features if their *download* failed).
- **CMake 4 compatibility-policy error only:** retry with
  `-SkipFeatures -CMakePolicyCompat`, or use a compatible CMake 3.x.
- **Pinned sample revision:** pass `-SampleRef <commit-or-tag>`. The
  default follows upstream `main` and is deliberately not pinned —
  record the commit you actually built with (`git rev-parse HEAD` inside
  the sample clone) for your own reproducibility notes.
- **Rebuild after moving the project:** move the generated `build`
  folder aside and rerun with `-SkipFeatures`. CMake writes absolute
  paths into its generated wrapper; a moved tree must be rebuilt.
  Never mix unrelated SDK and feature versions.

Execution policy note: the script uses a **process-level** bypass only.
Never permanently change PowerShell execution policy for this app.

---

## 6. Check and launch

From the project root:

```powershell
py -3.12 main.py --version
py -3.12 main.py --check
py -3.12 -m unittest src.test_pipeline -v
py -3.12 main.py
```

- `--version` should print `Eye Contact Studio 2.0.0`.
- `--check` lists every required path (FFmpeg, SDK, models, gaze engine,
  wrapper DLLs, run directory) as OK/MISSING, including a real `libx264`
  encoder probe. It proves files exist — it does **not** prove GPU
  inference works; that needs a real video (§8).
- The unit tests generate their own media and need no NVIDIA hardware;
  media portions skip cleanly if FFmpeg is missing. 24 tests at 2.0.0.
- `py -3.12 main.py` launches the GUI. On a healthy install it reaches
  **“Ready to process”** in about a second (the setup check itself is
  ~0.1 s once Python is running; a cold `main.py --check` including
  interpreter startup measured ~0.6 s).

For normal daily use, close any elevated terminal and launch as your
usual Windows user (no administrator rights are needed to process video):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\src\create_shortcut.ps1
```

This creates a desktop shortcut with the app icon using your Python GUI
executable. Alternatives: double-click `src\launch_windows.bat` (leaves a
console visible — useful when debugging launch problems).

Where things live at runtime for a Program Files install: job folders in
`%LOCALAPPDATA%\EyeContactStudio\runs`, settings in
`%LOCALAPPDATA%\EyeContactStudio\settings.json`. Portable writable
installs keep `runs\` and `settings.json` beside `main.py`. See
[USAGE.md](USAGE.md) for details and the `EYE_RUNS_DIR` /
`EYE_SETTINGS_PATH` overrides.

---

## 7. Manual setup (alternative to the guided script)

Prefer doing it yourself? The manual route is: Python packages, FFmpeg,
SDK extraction (as in §4), NVIDIA feature install, then build the sample.

### 7.1 Python and FFmpeg

```powershell
py -3.12 -m pip install -r requirements.txt
```

FFmpeg: install on PATH (`winget install --id Gyan.FFmpeg -e`) or extract
official Windows binaries into `data\ffmpeg\bin\`. Test with
`ffmpeg -version`, or `& .\data\ffmpeg\bin\ffmpeg.exe -version` if local.
The build must include the `libx264` encoder.

### 7.2 NVIDIA features

Follow NVIDIA's
[Windows AR SDK installation guide](https://docs.nvidia.com/maxine/ar/latest/WindowsARSDK/InstalltheARSDK.html)
for your SDK version. With the SDK extracted into `data\ar-sdk` (§4), the
feature installer pattern is:

```powershell
Push-Location .\data\ar-sdk\features
Set-ExecutionPolicy Bypass -Scope Process
$secret = Read-Host 'Your NGC API key' -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
try { $env:NGC_CLI_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
try { .\install_feature.ps1 -features nvargazeredirection,nvarlandmarkdetection,nvarfaceboxdetection }
finally { Remove-Item Env:NGC_CLI_API_KEY -ErrorAction SilentlyContinue; Pop-Location }
```

The key lives only in this shell's environment and is removed afterwards.
If feature names differ in your SDK version, use
`install_feature.ps1 -list_features` and the sample README for that
version. Keep SDK, features and sample revisions mutually compatible;
older packages may use a different installer; never mix GPU-specific
feature packages from different releases.

### 7.3 Build the native sample

Prerequisites: Git, Git LFS, CMake 3.21+, Visual Studio 2022 with
Desktop development with C++. From a **Visual Studio Developer
PowerShell** at the project root:

```powershell
$project = (Get-Location).Path
New-Item -ItemType Directory -Force src\vendor | Out-Null
git clone https://github.com/NVIDIA-Maxine/AR-SDK-Samples.git src/vendor/ar-sdk-samples
Push-Location src\vendor\ar-sdk-samples
git lfs install --local
git lfs pull
cmake -S . -B build -G 'Visual Studio 17 2022' -A x64 "-DARSDK_ROOT=$project\data\ar-sdk"
cmake --build build --config Release --target GazeRedirectionApp
Pop-Location
```

Verify the outputs exist:

- `src\vendor\ar-sdk-samples\build\apps\GazeRedirectionApp\Release\GazeRedirectionApp.exe`
- the generated `run_gazeredirectionapp_offline.bat` wrapper beside it

Keep the full build tree. CMake may embed absolute paths in the wrapper;
rebuild if the SDK or source tree moves. The Python code does not
hard-code such paths — it reads DLL locations from the generated wrapper
at runtime. Upstream details:
<https://github.com/NVIDIA-Maxine/AR-SDK-Samples/tree/main/apps/GazeRedirectionApp>.

---

## 8. First real video — acceptance test

Do this before trusting the app with anything precious.

1. **Short clip first:** 10–20 seconds, 1080p/30 FPS SDR H.264, one
   well-lit person looking *slightly* away from camera. In the app:
   Studio → Browse video → Process video.
2. Play the corrected file (Open video / Play) and compare stills with
   the Original/Corrected tabs. Confirm:
   - no `Redirected Output` demo text (the app always passes
     `--draw_visualization=false` and `--split_screen_view=false`);
   - eyes move naturally, blinking still works;
   - orientation, dimensions and nominal frame rate match the source;
   - audio is in sync; average video bitrate is near the source;
   - output sits beside the source as `<name>_eyecontact.mp4`, your
     original is untouched, and no temp job folder remains (default
     cleanup). A `<name>_job.log` sits beside the output.
3. **Long clip:** run something over 90 seconds. Confirm the segment plan
   chips appear, segments progress **in parallel** with live phase labels
   (Preparing → AI correction → Exporting), and the joined output keeps
   the exact source duration.
4. **Edge cases, as time allows:** portrait video, silent clip, path with
   spaces, cancel mid-job, a second consecutive job, each theme once, and
   a System-theme switch while toggling Windows light/dark.
5. Check `job.log` if anything looks off, and compare specs with FFprobe
   (`ffprobe -hide_banner <file>`).

If the short clip fails, stop and use
[TROUBLESHOOTING.md](TROUBLESHOOTING.md) — do not debug on a long video.

---

## 9. Updating later

- **App code:** replace the `src\` and root files with the new release,
  keeping your `data\ar-sdk\`, `data\ffmpeg\`, `src\vendor\` and settings.
  If the native build is affected, rebuild with `-SkipFeatures` (§5).
- **Settings:** your `settings.json` is version-tolerant — unknown keys
  are ignored and values are clamped on load. Delete it to return to
  defaults.
- **NVIDIA SDK/sample:** only upgrade as a matched set (SDK Core +
  features + sample commit), then rebuild the sample. Record versions:
  `nvidia-smi`, `py -3.12 --version`, `py -3.12 -m pip show pywebview`,
  `ffmpeg -version`, SDK/feature versions, and
  `git rev-parse HEAD` inside the sample clone.

---

## 10. Uninstall

Close the app, back up any exported videos/logs you need, then delete the
application folder and its desktop shortcut (administrator may be
required under Program Files). Optionally delete
`%LOCALAPPDATA%\EyeContactStudio` (runs + settings), or `runs\` and
`settings.json` beside `main.py` on portable installs. Do **not** remove
shared Python, drivers, Git, Visual Studio or the NGC CLI just to
uninstall this app. Revoke an unused NGC key in NVIDIA's console if
appropriate.

<p align="center"><img src="data/Icon.png" width="90" alt="Eye Contact Studio icon"></p>
<h1 align="center">Eye Contact Studio</h1>
<p align="center">Version 1.0.0 · Windows x64 · Local gaze correction<br>By Wasiq Shahzad Kamboh</p>
<p align="center"><a href="#installation-from-scratch">Install</a> · <a href="#usage">Use the app</a> · <a href="#troubleshooting">Troubleshoot</a> · <a href="PUBLISHING.md">Publish</a></p>

Eye Contact Studio is a desktop application for correcting eye contact in recorded video. It integrates NVIDIA Maxine gaze redirection with FFmpeg for media preparation, source-bitrate-targeted export and audio restoration. Select a recording, process it locally and review an MP4. No proprietary model weights or credentials are included in this source distribution.

![Studio workspace](data/screenshots/studio.png)
*Actual interface rendered in Chromium with a simulated desktop bridge. Not a GPU inference demonstration.*

> **Release status:** 1.0.0 is the first intended public version. The author reported successful processing with an earlier build and SDK Core 1.2.0.0. This exact package, its updated native flags, Ut Video codec and fresh Windows installation still require a real GPU test. See the acceptance checklist before publishing. This is not a standalone EXE installer.

## What you get

- A dark violet, navy and cyan interface using the original application icon.
- Still-frame previews, source metadata, export settings, progress and cancellation.
- A guided NVIDIA model acquisition and native build script, diagnostics and a desktop shortcut script.
- Correct native visualization flag; no cropping to remove the demo text.
- Source average bitrate targeting, lossless native intermediate and compatible audio stream copying.
- Unique output directories, preserved original files and CLI operation.

**Documentation:** [Illustrated installation and publishing guide (Word)](data/Installation-Guide.docx) · [Maintainer instructions](PUBLISHING.md).

## System requirements

| Component | Requirement |
|---|---|
| OS | Windows 10/11 x64; verify SDK's supported Windows releases |
| GPU | Supported NVIDIA Tensor Core GPU (e.g. RTX 4050); confirm exact architecture in NVIDIA's matrix |
| Driver | Current compatible NVIDIA driver; NVIDIA's Windows guide specifies 570.65 or later for the referenced SDK family |
| RAM | 16 GB recommended, not a measured minimum |
| Disk | 20 GB recommended for setup, plus working space per job; lossless intermediates can be large |
| Python | Python 3.12 x64, global/user-site packages |
| Media | FFmpeg and FFprobe with H.264 libx264 and AAC support |
| Build | Git, Git LFS, CMake, Visual Studio 2022 Desktop development with C++ |
| Other | PowerShell 7, Microsoft Edge WebView2 Runtime, NVIDIA NGC CLI and entitled developer account |
| Network | Required for setup; application does not upload videos during processing |

No AMD, Intel-only, CPU-only, macOS or Linux inference backend is provided. A compatible GPU is not sufficient by itself: NVIDIA access, compatible SDK/feature versions and a successful native build are also required. Do not install a separate CUDA Toolkit unless NVIDIA's instructions for your chosen SDK specifically require it. The CUDA version reported by `nvidia-smi` is driver compatibility, not proof that a toolkit is installed.

## Installation from scratch

### 01 · Prepare a clean copy

Download `EyeContactStudio-v1.0.0.zip` from the release or download the repository source. Extract the inner `EyeContactStudio` folder to a permanent location. Recommended: `Documents\EyeContactStudio` (a writable location). `C:\Program Files\EyeContactStudio` also works with administrator-assisted setup; ordinary rendering outputs are placed in the current user's LocalAppData in this case. Keep the old working installation and SDK archive outside the new folder until acceptance testing passes. There is no need to uninstall a working GPU driver, Python or other shared tools to test a fresh application folder. If you want a genuinely clean machine test, use a separate compatible Windows computer and its own account.

In File Explorer, open the extracted folder and verify that `main.py`, `README.md`, `requirements.txt`, `src` and `data` are directly inside it. Open PowerShell there (type `powershell` into the address bar and press Enter). For Program Files, open PowerShell as administrator, then run:

```powershell
cd "C:\Program Files\EyeContactStudio"
```

All subsequent relative commands assume this project root. Do not type a directory path by itself; `cd "path"` navigates, `explorer "path"` opens it and `Test-Path "path"` checks it. For protected locations, use the same Windows account for elevation and normal use, not another administrator's account.

### 02 · Install system prerequisites

Install only missing components. Run each applicable command in PowerShell with Windows Package Manager (`winget`); if a package is unavailable use the official download links below. Accept legitimate installer prompts. Some installers require administrator access. Reopen the terminal afterward to refresh PATH.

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

**Visual Studio:** In Visual Studio Installer, choose Modify > Desktop development with C++. Ensure MSVC v143 x64/x86 build tools, Windows 10/11 SDK and C++ CMake tools are installed. The base Build Tools installer alone is not sufficient. Visual Studio 2022 Community with those components is also suitable. Download a compatible driver from [NVIDIA](https://www.nvidia.com/Download/index.aspx) if needed.

Official alternatives: [Python](https://www.python.org/downloads/) · [Git](https://git-scm.com/install/windows) · [Git LFS](https://git-lfs.com/) · [CMake](https://cmake.org/download/) · [FFmpeg](https://ffmpeg.org/download.html) · [PowerShell](https://learn.microsoft.com/powershell/scripting/install/installing-powershell-on-windows) · [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/) · [Visual Studio](https://visualstudio.microsoft.com/downloads/).

Verify the installations:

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

Expect version output, a supported GPU and a Visual Studio path. PowerShell 7 is installed alongside Windows PowerShell 5.1. The guided script is launched from 5.1 or 7 and invokes the NVIDIA installer using PowerShell 7. If FFmpeg is not on PATH, you may place both official binaries in `data\ffmpeg\bin` instead.

### 03 · Obtain NVIDIA Developer Program access

1. Create/sign into your NVIDIA account at the [Developer Program](https://developer.nvidia.com/developer-program). Complete the enrollment and any verification requests.
2. Visit the [Maxine AR SDK collection](https://catalog.ngc.nvidia.com/orgs/nvidia/maxine/collections/maxine_ar_sdk/-). Follow Get Access / Getting Started for the NVIDIA Developer Program route and accept the applicable terms. Check that your account can access the Windows SDK Core. An API key alone does not grant entitlement. If the site displays "Subscription required", resolve Developer Program access before continuing; do not assume a paid enterprise subscription is necessary.
3. Open [NGC personal API keys](https://org.ngc.nvidia.com/setup/api-keys), generate a key with NGC Catalog access and retain it securely. Never put it in a project file, screenshot, terminal command argument, issue or GitHub commit. Revoke any key previously shared in an archive. Each downloader needs their own account and key. NVIDIA's account flow may vary by region or organization.

### 04 · Install and configure the NGC CLI

From [NVIDIA's CLI installer page](https://org.ngc.nvidia.com/setup/installers/cli), download and install Windows 64-bit. Verify the installer hash if provided. Close/reopen PowerShell and navigate back to the project. Run:

```powershell
ngc --version
ngc config set
```

Enter your own key when asked. For CLI output format, press Enter for the default ASCII. For organization, select the organization actually shown for your entitled account; do not copy someone else's ID. If `no-org` is your valid configuration, accept it. For team, press Enter for `no-team` if that is the only available choice, otherwise select your entitled team. Follow any additional prompts. The CLI stores its own configuration outside the repository; protect it. Do not share configuration output containing credentials.

### 05 · Download and extract SDK Core (Windows)

The SDK version used in the author's installation was `1.2.0.0_windows`. If you already have that SDK ZIP, skip the download command and extract the saved archive. Otherwise, run from the project root:

```powershell
New-Item -ItemType Directory -Force -Path .\data\downloads | Out-Null
ngc registry resource download-version nvidia/maxine/ar_sdk_core:1.2.0.0_windows --dest .\data\downloads
explorer .\data\downloads
```

If you receive HTTP 401/403 or a subscription error, revisit Steps 03–04 and confirm entitlement. The exact version may later become unavailable; choose a compatible version from NVIDIA only after verifying the sample and feature versions. Do not download Linux or Windows ARM builds for this project.

Create/open the SDK target:

```powershell
New-Item -ItemType Directory -Force -Path .\data\ar-sdk | Out-Null
explorer .\data\ar-sdk
```

Find the SDK ZIP in the downloaded resource subfolder. Extract it into `data\ar-sdk` (use File Explorer's Extract All). If extraction creates a nested version-named folder, move the **contents** of that folder up one level. Do not rename or remove individual SDK files. Check:

```powershell
Test-Path .\data\ar-sdk\features\install_feature.ps1
Test-Path .\data\ar-sdk\bin
```

Both must return `True`. Example:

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

### 06 · Download models and build the application engine

Open **Developer PowerShell for VS 2022** from Start. For Program Files, use Run as administrator. Navigate to the project root (quoted path), then run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\src\setup_windows.ps1
```

Read the NVIDIA license/consent prompt. Type `YES` and press Enter (lowercase is accepted too). Enter your NGC key when asked; hidden input is normal. The setup script installs Python dependencies, checks tools, invokes NVIDIA's feature installer for `nvargazeredirection`, `nvarlandmarkdetection` and `nvarfaceboxdetection`, fetches the upstream sample via Git/LFS and compiles GazeRedirectionApp in Release x64 mode. GPU-specific features are selected by NVIDIA's installer. Credentials are passed in the process environment temporarily; this does not remove the NGC CLI's own stored configuration. Do not permanently change PowerShell execution policy. The script uses process-level bypass only.

The feature downloads can take time and use substantial disk space. Do not interrupt while files are being installed. If a later CMake step fails but model setup completed, rerun with `-SkipFeatures`. If CMake 4 reports a removed compatibility policy (and only for that error), try `-SkipFeatures -CMakePolicyCompat` or use a compatible CMake 3.x release. Do not skip features if their download failed. A sample checkout can be selected with `-SampleRef` and a verified commit/tag; default upstream main is not pinned because the working commit was not recorded. To rebuild after moving the project, move aside the generated `build` folder and rerun with `-SkipFeatures`. Never mix unrelated SDK and feature versions.

### 07 · Check and launch

From the root, execute:

```powershell
py -3.12 main.py --version
py -3.12 main.py --check
py -3.12 -m unittest src.test_pipeline -v
py -3.12 main.py
```

The version should be `Eye Contact Studio 1.0.0`. The check lists paths and reports missing dependencies; it does not prove that inference works. The tests use generated media, not NVIDIA. For normal use close the elevated terminal and open the application as your usual Windows user. From a normal PowerShell at the project root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\src\create_shortcut.ps1
```

This creates a desktop shortcut with the original icon, using your Python GUI executable. Alternatively double-click `src\launch_windows.bat`; it leaves a console visible if there is an error. If the shortcut does not launch, use that batch file to see errors. No administrator privileges should be needed for output processing. A protected install uses `%LOCALAPPDATA%\EyeContactStudio\runs`; portable writable installs use `runs` beside `main.py`. You can set `EYE_RUNS_DIR` to another writable directory. Native SDK libraries may have additional permissions/runtime requirements; confirm non-admin processing during acceptance.

### 08 · Real video acceptance test

Use a 10–20 second 1080p/30 FPS SDR H.264 clip, one well-lit person looking slightly away. Open Studio > Browse video > Process video. Play the corrected file. Check for absent `Redirected Output` text, natural eye motion and blinking, correct orientation, unchanged display dimensions and nominal frame rate, synchronized audio and near-source average video bitrate. Inspect `job.log` and compare using FFprobe. Test portrait, silent, spaced paths, cancellation, repeated jobs and another compatible clean PC before public announcement. Do not delete the working backup until this passes.

## Architecture

```text
EyeContactStudio/
  data/                       # Local static dependencies and icon
    Icon.ico
    README.md
    Icon.png
    Installation-Guide.docx
    screenshots/              # UI previews from simulated bridge
    ar-sdk/                   # User installs NVIDIA SDK here (not shipped)
    ffmpeg/bin/               # Optional local FFmpeg + FFprobe (not shipped)
  src/
    __init__.py
    cli.py                    # GUI/CLI dispatch and path checks
    gui.py                    # Python bridge to the HTML interface
    media_preview.py          # In-memory video thumbnail and metadata
    setup_windows.ps1         # Guided dependency/model acquisition and build
    create_shortcut.ps1        # Desktop shortcut with original icon
    launch_windows.bat        # Convenience launcher
    pipeline.py               # Media inspection, inference, export, progress
    frontend/index.html       # Redesigned HTML/CSS/JS interface
    vendor/ar-sdk-samples/    # User obtains/builds native sample (not shipped)
    test_pipeline.py          # Unit and media-stage checks
  runs/                       # Created for writable portable installs; not shipped
  main.py                     # Thin launcher
  requirements.txt            # Python package names
  README.md
  .gitignore
```


## Configuration and output locations

The application resolves its project root from `main.py`/module locations. No machine-specific paths are embedded. Optional environment variables (set before launching): `EYE_ARSDK_ROOT`, `EYE_GAZE_RELEASE`, `EYE_MODELS_DIR`, `EYE_FFMPEG`, `EYE_FFPROBE` and `EYE_RUNS_DIR`. Relative values resolve from the project root; absolute values can point to a user-provided installation. The native CMake build may contain absolute paths and must be rebuilt after moving it. The run directory is created on demand. SDK and media tools remain static inputs, never run output. For an exact reproducibility record, retain the SDK and feature versions, upstream commit, GPU/driver, FFmpeg/Python versions and installed Python package versions separately, without keys.

### Manual setup (alternative)

#### 1. Python and FFmpeg

Open PowerShell in the extracted project folder. Install Python from https://www.python.org/downloads/ and WebView2 from https://developer.microsoft.com/microsoft-edge/webview2/ if required.

```powershell
py -3.12 -m pip install -r requirements.txt
```

Get a Windows FFmpeg build from https://ffmpeg.org/download.html (the official page links to Windows build providers). Extract `ffmpeg.exe` and `ffprobe.exe` to `data\ffmpeg\bin\`, or install them on PATH. Test with `ffmpeg -version` if installed on PATH, or `& .\data\ffmpeg\bin\ffmpeg.exe -version` if local.

#### 2. NVIDIA SDK

Follow the official Windows installation guide: https://docs.nvidia.com/maxine/ar/latest/WindowsARSDK/InstalltheARSDK.html . Obtain the SDK Core from https://catalog.ngc.nvidia.com/orgs/nvidia/maxine/collections/maxine_ar_sdk/- and extract its contents into `data\ar-sdk` so its `features` and `bin` folders are immediately below that directory. Check your GPU and driver against https://docs.nvidia.com/maxine/ar/latest/WindowsARSDK/Windows.html . Accept NVIDIA's applicable license terms. The feature installation script may require your personal NGC API key. Set it only in the current shell and never put it in a file or GitHub repository. For example, in PowerShell:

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

These commands follow the SDK installation pattern. If names differ, use `install_feature.ps1 -list_features` and the sample README for the installed version. Obtain an SDK and sample revision that are compatible with each other. Older packages may use a different installer. Do not mix GPU-specific feature packages.

#### 3. Build the native sample

Install Git, Git LFS, CMake 3.21 or newer and Visual Studio 2022 with Desktop development with C++. From a Visual Studio Developer PowerShell, navigate to the project root. Follow the upstream build instructions at https://github.com/NVIDIA-Maxine/AR-SDK-Samples .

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

Check for `src\vendor\ar-sdk-samples\build\apps\GazeRedirectionApp\Release\GazeRedirectionApp.exe` and `run_gazeredirectionapp_offline.bat`. Keep the full build tree. CMake may write absolute paths into its generated wrapper; rebuild if the SDK or source tree is moved. The Python source does not hard-code such paths. See https://github.com/NVIDIA-Maxine/AR-SDK-Samples/tree/main/apps/GazeRedirectionApp for required features and command options.


## Usage

```powershell
py -3.12 main.py --check
py -3.12 main.py
```

Choose a recorded video (MP4, MOV, MKV, AVI, M4V or WMV). For automatic output, leave the destination unset. To save an extra copy, choose a new `.mp4` filename. Click Process video. The UI reports stages, elapsed time, approximate ETA and any errors. Use the Original and Corrected tabs to compare still frames, or Open video / Play to open the video in your default Windows player. Use Open folder to locate the exported copy. Choose Cancel processing to stop active FFmpeg or native inference work; cancellation is cooperative and may take time during a metadata probe, output copy or GPU shutdown. For another clip, choose the input again, which resets the output selection. Existing files are not overwritten. Do not close the app during processing.

CLI alternative:

```powershell
py -3.12 main.py --input 'clip.mp4'
py -3.12 main.py --input 'clip.mp4' --output 'clip-corrected.mp4'
```

The first command writes to an automatically named run. The second creates the same run plus an optional copy at the requested new destination. CLI paths supplied by the user follow normal shell path semantics.

## Workflow and algorithms

1. FFprobe inspects the input streams, frame dimensions, rotation, average FPS, duration, audio availability and source size. Display orientation is derived from rotation metadata.
2. FFmpeg prepares a constant-frame-rate, video-only H.264 MP4 (CRF 12, yuv420p, square pixels). Rotation is handled by FFmpeg; odd dimensions are rounded down to even sizes as needed. The original is not modified.
3. The Python backend reads runtime DLL locations from the generated NVIDIA wrapper, sets the model directory and directly invokes `GazeRedirectionApp.exe` in offline mode. Shell interpolation is avoided. Gaze redirection and temporal optimization are enabled, with split-screen and visualization overlays disabled. The native parser uses the singular `--draw_visualization=false` flag. This disables the demo overlay at its source. See [the upstream native source](https://github.com/NVIDIA-Maxine/AR-SDK-Samples/blob/main/apps/GazeRedirectionApp/GazeRedirectionApp.cpp) and verify against your installed version.
4. NVIDIA's native application estimates gaze and performs inference locally on supported hardware. The Python code is an orchestrator, not a reimplementation of NVIDIA's proprietary neural network.
5. FFmpeg scales the result back to the original display dimensions (even sizes) with Lanczos interpolation, writes an H.264 MP4 at the source nominal frame-rate ratio using two-pass average bitrate targeting the measured source video bitrate, or CRF 15 if unavailable. The first compatible audio stream (AAC, MP3, ALAC, AC-3 or E-AC-3) is stream-copied; other audio is converted to AAC using a bounded source bitrate or a 192 kbps fallback. The original remains untouched. Audio timing and sync still require verification.
6. FFprobe verifies that the export is readable, has expected dimensions and contains audio when expected; gross duration mismatch greater than 0.5 seconds or three frames, whichever is larger, is rejected. The original run is retained with a log; temporary normalized and gaze-only files are removed where possible. Incomplete/unverified MP4s are marked as such on failure.

Progress is weighted by stage (8%, 20%, 50%, 20%, 2%). FFmpeg supplies timestamp progress; the inference progress uses frame reports when available, otherwise file growth and elapsed-time heuristics. ETA is not a performance guarantee. Logs include local source paths, so review them before sharing.

## Outputs and privacy

`<run-root>/YYYYMMDD_HHMMSS_<random>/corrected.mp4` and `job.log` are retained per job. Runs never replace earlier runs. Optional exported copies are written without overwriting existing files. The app makes no deliberate network calls during media processing; SDK acquisition, dependency installation and WebView2 setup can require network access. No claim is made about third-party telemetry. Temporary file cleanup is ordinary deletion, not secure erasure. If the process is killed, intermediate files may remain. Inspect and remove them manually if appropriate.

## Testing and release verification

The following checks were executed on version 1.0.0: Python syntax compilation, helper unit tests, local FFmpeg media round-trip, thumbnail extraction, cancellation helper and browser-based interface state checks against a simulated Python bridge. The browser checks are not a Windows desktop test. The NVIDIA model files, Windows native runtime, actual GPU inference and PowerShell installation script were not available to execute here. Native icon behavior has also not been verified. No GPU speed benchmark or output-quality claim is made. See the release verification checklist below.

![Setup checklist screen](data/screenshots/setup.png)

*Setup interface preview with simulated installed dependencies.*


Run `py -3.12 -m unittest src.test_pipeline -v`. The media tests require FFmpeg/FFprobe; tests skip that portion if missing. They validate metadata parsing, media normalization and audio restoration using a generated test clip, not AI output. Test the native sample separately on Windows, then use this app with a short 720p or 1080p clip of yourself looking slightly away from the camera. Verify visible correction, natural blinking, duration, orientation, audio sync and absence of overlays. Test landscape, portrait, silent clips, paths containing spaces and a second run. Confirm no source is overwritten. Test on a separate clean compatible computer before promoting this as a public release. Record GPU, driver, SDK/core/feature versions, Git commit (`git rev-parse HEAD` inside the sample tree), FFmpeg version, Python version and installed package versions. This is needed for reproducibility because the original dependency versions were not fully captured.

## Troubleshooting

| Symptom | What to do |
|---|---|
| `C:\Program` not recognized | Use `cd "C:\Program Files\EyeContactStudio"` or `explorer "path"`; paths are not commands. |
| Subscription required / HTTP 401 or 403 | Complete NVIDIA Developer Program access, accept terms and configure NGC using the correct entitled organization. |
| `ngc` or `pwsh` not recognized | Install the official CLI or PowerShell 7 and reopen the terminal. |
| SDK `Test-Path` returns False | Extract SDK contents into `data/ar-sdk`; remove one extra nesting level, if present. |
| Confirmation rejected | Enter YES; v1 accepts any capitalization and trims spaces. |
| CMake 4 compatibility error | Use `-CMakePolicyCompat` on retry or a compatible CMake 3.x version; do not redownload successful features. |
| Access denied in Program Files | Elevate installation only. For runtime confirm the run root is LocalAppData and choose a writable export directory. |
| Overlay in output | Confirm `--draw_visualization=false` (singular) and `--split_screen_view=false` in `src/pipeline.py`; test the native version. |
| Low or different bitrate | Check `job.log`; bitrate is a target and exact equality is not guaranteed. |


- Missing file: run `main.py --check`, verify the printed paths and copy/install the missing dependencies. If models are located elsewhere, set `EYE_MODELS_DIR`.
- Missing DLL or native startup failure: rebuild the sample with the correct SDK location; inspect its generated wrapper and check the Visual C++ runtime and OpenCV dependencies. Do not copy arbitrary DLLs from the internet.
- No gaze correction: use a single well-lit face with a modest gaze offset. Check native sample flags and feature packages. The algorithm has permitted angular limits and may leave gaze unchanged outside them.
- Codec errors: use a standard H.264 720p clip as an initial test. Confirm FFmpeg has `libx264`. Native sample codec support varies by build. Version 1.0.0 requests `--codec=ULY0` and rejects an output that is not Ut Video, rather than silently falling back to a lossy intermediate. If the Windows build cannot encode it, report the complete native error.
- GUI not launching: check the correct Python installation, pywebview and WebView2. Try CLI processing to distinguish a frontend error from a native engine failure.
- Invalid destination: choose a new filename and a writable directory; check free space in both project and optional output locations.
- Rotation or audio mismatch: compare metadata with FFprobe, and test a short clip first. Keep the source.
- Progress appears stuck: native inference may be slow, especially when models initialize. Review diagnostics and job.log. Use Cancel processing if necessary; the application prevents closing while a job is active. If forcibly stopped, partial files may remain.

## Limitations and responsible use

This is not an end-to-end lossless edit. High-quality H.264 normalization, the native 8-bit color conversion and final H.264 re-encoding can alter pixels outside the corrected region. The native output uses lossless Ut Video (ULY0, YUV 4:2:0 AVI), verified by FFprobe. The original average video bitrate is a target, not an exact guarantee. Even-dimension rounding, square-pixel conversion, constant FPS conversion and incompatible audio transcoding can alter parameters. HDR, color metadata, source codecs other than H.264, subtitles, chapters, multiple audio tracks and variable frame timing are not preserved reliably. Gaze artifacts are possible with large head turns, occlusion, glasses, poor lighting or multiple people. Native codec limits can prevent processing wide or 4K inputs; start with 720p or 1080p and downscale separately if needed. Performance is hardware-specific. Use only recordings you are authorized to modify and disclose gaze manipulation when authenticity matters (for example, interviews, evidence or research). This is a creative production utility, not evidence of a person's attention or intent.

## Attribution and redistribution

Application-level workflow, interface and integration are the original project by Wasiq Shahzad Kamboh; version 1.0.0 incorporates portability and validation changes. NVIDIA Maxine AR SDK and its GazeRedirectionApp sample supply the AI engine. FFmpeg handles media and pywebview hosts the interface. See https://github.com/NVIDIA-Maxine/AR-SDK-Samples/blob/main/LICENSE and the NVIDIA SDK terms on NGC; see https://ffmpeg.org/legal.html and https://pywebview.flowrl.com/ . Third-party code, binaries and model weights are not redistributed in this archive. This package does not grant an open-source license to the author's code; the author should select a license and confirm rights before public distribution. Do not imply endorsement by NVIDIA.

## Extension guidance

Keep video/inference logic in `src/pipeline.py`, thumbnail extraction in `src/media_preview.py`, UI interactions in `src/gui.py` and HTML in `src/frontend`. Use the progress callback for new interfaces. A future installer could validate official package checksums, pin tested SDK/sample revisions and provide a native self-test. Add explicit frame-count and audio-sync validation, configurable encoding, true before/after video playback and a signed installer only after a tested baseline. Never include an NGC token, private video or a local build cache in the public repository.


## Maintainer checklist before a stable public release

- Run the guided setup on a clean Windows x64 system with a compatible GPU and its own NGC credentials.
- Confirm `main.py --check` passes. Run a real 10–20 second video and visually inspect eye movement, blinking, facial artifacts, audio sync and original orientation.
- Test a portrait video, a silent video, a clip with spaces in its path, cancellation, repeated processing and an optional output copy. Inspect `runs/` and confirm originals are unchanged.
- Record driver (`nvidia-smi`), Python (`py -3.12 --version`), Python packages (`py -3.12 -m pip show pywebview`), FFmpeg (`ffmpeg -version`), SDK Core/feature versions and the upstream Git commit. Note any known errors or unsupported codecs.
- Rebuild the native sample if moving the installed tree causes stale CMake or DLL paths. The source ZIP is portable; a compiled third-party build is not necessarily relocatable.
- Keep third-party files, keys, logs, personal media and generated runs out of public Git history. Select an application license after reviewing rights and upstream terms. Keep the release draft unpublished until actual end-to-end validation is complete.

## Publishing this repository

See [PUBLISHING.md](PUBLISHING.md) for the author's step-by-step instructions to create a public GitHub repository and downloadable release ZIP. End users only need this README to install and use the application.


## Uninstall

Close the application. Back up exported videos and logs you wish to retain. Delete the application directory and its desktop shortcut; for Program Files an administrator may be required. Delete `%LOCALAPPDATA%\EyeContactStudio` only if you no longer need its runs. Do not remove shared Python, drivers, Git, Visual Studio or NGC CLI merely to uninstall this app. Revoke an unused NGC key through NVIDIA if appropriate.

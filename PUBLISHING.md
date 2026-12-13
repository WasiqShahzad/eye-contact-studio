# Publishing Eye Contact Studio on GitHub (maintainer guide)

For Wasiq Shahzad Kamboh, the repository maintainer. End users only need
[README.md](README.md) and the guides under [`docs/`](docs/).

This document describes publishing **version 2.0.0**: segmented parallel
processing, the settings system and the redesigned themed interface
(see [CHANGELOG.md](CHANGELOG.md) for the full change list).

> **Release-readiness, honestly:** 2.0.0 is verified end-to-end on the
> maintainer machine (RTX 4050 Laptop): 24/24 unit tests, `--check` all
> OK, GUI launches to “Ready to process” in ~1 s, a 104-second clip
> processed as two parallel segments in 57 s with exact duration and
> temp cleanup, codec probe and fallbacks exercised, and the interface
> audited in headless Chromium at two window sizes. **Still outstanding
> before announcing publicly:** the guided PowerShell setup and a full
> installation on a second, clean machine. Keep the GitHub release as a
> **draft** until that clean-machine test passes, and do not describe
> 2.0.0 as a turnkey installer — it is a source distribution; every user
> obtains the NVIDIA SDK/models themselves.

---

## 1. What ships — and what must never ship

**Ship (the release ZIP and the repo):**

```text
EyeContactStudio-v2.0.0.zip
└── EyeContactStudio/
    ├── main.py
    ├── README.md  CHANGELOG.md  PUBLISHING.md
    ├── requirements.txt
    ├── .gitignore
    ├── docs/                  INSTALLATION / USAGE / TROUBLESHOOTING / ARCHITECTURE
    ├── data/
    │   ├── Icon.ico  Icon.png
    │   ├── README.md
    │   ├── screenshots/       studio.png  settings.png  setup.png
    │   ├── ar-sdk/.gitkeep    (placeholder only)
    │   └── ffmpeg/bin/.gitkeep (placeholder only)
    └── src/
        ├── cli.py  gui.py  pipeline.py  settings.py  media_preview.py
        ├── frontend/index.html
        ├── setup_windows.ps1  create_shortcut.ps1  launch_windows.bat
        ├── test_pipeline.py
        └── vendor/.gitkeep    (placeholder only)
```

**Never ship** (large, licence-bound, machine-specific, or secret):

- `data/ar-sdk/` contents — NVIDIA SDK binaries, CUDA DLLs, **model
  weights** (`bin/models/`)
- `src/vendor/ar-sdk-samples/` — upstream clone, OpenCV tree, build
  outputs, sample media
- `data/ffmpeg/`, `data/downloads/` contents
- NGC API keys in **any** file (including stray `*api*.txt` notes) —
  revoke any key that ever sat in a shared folder or archive
- `settings.json`, `runs/`, `*.log`, `__pycache__/`, `.venv/`, `.env`
- Personal videos, job outputs, screenshots of terminals with keys

`.gitignore` enforces all of the above for Git. For ZIP uploads through
a browser there is no `.gitignore` filtering — stage from the release
ZIP (or a fresh clone), never by dragging your installed tree.

Security hygiene before the first public push:

1. Revoke the old NGC key and generate a fresh one for your own machine
   if any key file ever lived alongside the project.
2. Grep the tree you will upload:
   `rg -i "api[_-]?key|bearer|password|secret" --glob '!*.md'` and eyeball
   hits (the setup script legitimately references the `NGC_CLI_API_KEY`
   *environment variable name* — that's fine; an actual key value is not).
3. Confirm `git status` shows only the ship-list above as untracked.

---

## 2. Create the repository

1. Sign in to GitHub → <https://github.com/new>.
2. Name: `eye-contact-studio`.
3. Description: `Local GPU-accelerated eye contact correction for recorded videos, powered by NVIDIA Maxine and FFmpeg.`
4. Visibility: **Public** (browsable/downloadable by anyone; users still
   need compatible hardware and their own NVIDIA entitlement to run it).
5. Leave “Add a README” and “Add .gitignore” **unchecked** — both already
   exist. Leave the licence dropdown empty for now (see §6).
6. Create repository.

## 3. Upload the source

**Preferred — Git clone (respects `.gitignore`):**

```powershell
git clone https://github.com/<you>/eye-contact-studio.git
# copy the contents of the release ZIP's inner EyeContactStudio\ folder
# into the clone, then:
git add -A
git status            # MUST show only the ship-list in §1 — stop if you see DLLs, models, vendor/, keys, settings.json, logs
git commit -m "Eye Contact Studio v2.0.0"
git push origin main
```

**Alternative — browser upload:** open the new repository → *Add file →
Upload files*. Drag the **contents** of the ZIP's inner `EyeContactStudio`
folder (not the ZIP, not the outer folder), including hidden `.gitignore`
(enable hidden files if needed) and the `data/`, `docs/`, `src/` trees.
Review the staged list against §1 carefully — browser uploads do **not**
apply `.gitignore`, so a single stray `ar-sdk` folder would publish
gigabytes of NVIDIA binaries and breach their licence. Commit message:
`Initial release of Eye Contact Studio v2.0.0`.

**Alternative — GitHub Desktop:** <https://desktop.github.com/> — clone
the empty repo, copy the ZIP contents in, review staged files, commit,
Publish repository (leave private unchecked).

After pushing, verify on the repo page: README renders with screenshots,
`src/frontend/index.html` and `data/Icon.ico` are browsable, the tree
matches §1, and repo size is a few MB (screenshots + icon), not GB.

Reference: <https://docs.github.com/en/repositories/working-with-files/managing-files/adding-a-file-to-a-repository>

---

## 4. Publish the downloadable release

1. Repository → **Releases → Draft a new release**.
2. Tag: `v2.0.0` (target the default branch).
3. Title: `Eye Contact Studio v2.0.0`.
4. Attach `EyeContactStudio-v2.0.0.zip` (built from the exact tagged
   tree, §1 ship-list, no models). GitHub also auto-attaches a source
   archive from the tag — that's fine.
5. Keep as **draft** until the clean-machine test (README → Testing)
   passes. Then uncheck “pre-release” and publish.

Suggested release notes (adapt only verified details; paste your actual
tested GPU/driver/SDK/sample-commit):

> Eye Contact Studio is a Windows desktop app that integrates NVIDIA
> Maxine gaze redirection with FFmpeg preparation/export. v2.0.0 adds
> segmented parallel processing (≈60 s segments, 1–4 at a time, live
> per-segment progress), a validated settings system (8 themes incl.
> Windows-following System mode, engine toggles + thresholds, encoding,
> cleanup), a pre-flight native codec probe with automatic fallback,
> and startup-hang/theme-clipping fixes. Output defaults to beside your
> video as `<name>_eyecontact.mp4`; the original is never modified and
> temp files are deleted after each job. The NVIDIA AR SDK and models
> are downloaded separately under your own NVIDIA Developer Program
> account — Windows x64 + supported NVIDIA Tensor Core GPU required.
> Source distribution, not an installer. Setup: see README.

Reference: <https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository>

---

## 5. Repository presentation

About section topics: `python`, `computer-vision`, `gaze-redirection`,
`video-processing`, `ffmpeg`, `nvidia-maxine`, `desktop-application`,
`ai`, `windows`. Link the repo/release from your GitHub profile and
LinkedIn Featured/Projects. In any announcement, clearly separate your
application engineering (orchestration, segmentation, UI, settings)
from NVIDIA's pretrained gaze model, and only share a before/after
example after verifying inference on footage you're permitted to share.

## 6. Licence and third-party terms

Public visibility does **not** make code open source. Before inviting
reuse/redistribution:

1. Choose a licence for *your* code (MIT is a common permissive option
   **if** you own the applicable rights and agree to its terms) and add
   it via GitHub's licence template as `LICENSE`, in its own commit.
2. Remember the boundary: NVIDIA's SDK, feature weights and sample code
   and FFmpeg remain under their own terms; your licence cannot override
   them, and it must never be read as redistributing their binaries or
   models (you don't — see §1).
3. Don't imply NVIDIA endorsement of this project.

## 7. Pre-announcement checklist

- [ ] Clean-machine guided setup completed (second PC, own NGC account);
      `--check` passes; 10–20 s clip corrected and eyeballed (no overlay
      text, natural blinking, sync, orientation, bitrate).
- [ ] >90 s and >5 min clips: segment plan rule, parallel progress,
      exact duration, audio at joins; parallelism 1–4 sanity on your GPU.
- [ ] Portrait, silent, spaced-path, cancel, repeat-job cases; originals
      unchanged; finished job folders gone.
- [ ] All 8 themes cycled; System follows a live Windows light/dark
      toggle; settings persist across restart; reset returns defaults.
- [ ] Versions recorded: `nvidia-smi`, Python, `pip show pywebview`,
      FFmpeg, SDK Core + feature versions, sample `git rev-parse HEAD`.
- [ ] `git status` clean of DLLs/models/vendor/keys/logs/settings;
      old NGC key revoked/rotated.
- [ ] Licence file added (§6); release notes carry the real tested
      configuration; draft → publish.

## 8. Test the public download

In a signed-out browser window: confirm source access, README images,
and the release asset. Download the ZIP into a fresh folder on the clean
test machine and follow the README exactly as a stranger would — no
reused paths, packages or credentials from your dev machine. Record exact
versions, results and any failure modes (update README/TROUBLESHOOTING)
before announcing.

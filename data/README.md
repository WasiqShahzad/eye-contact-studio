# `data/` — local, per-machine content

Most of this folder is **created on your machine during setup** and is
deliberately not part of the Git repository or the release ZIP:

| Path | What it is | Shipped? |
|---|---|---|
| `Icon.ico`, `Icon.png` | Application icon (shortcut + README header) | Yes |
| `screenshots/` | README interface previews | Yes |
| `ar-sdk/` | NVIDIA Maxine AR SDK you download yourself from NGC, including its feature models under `bin/models/` | **No — download per user** |
| `ffmpeg/bin/` | Optional local `ffmpeg.exe` / `ffprobe.exe` (otherwise FFmpeg on your PATH is used) | No |
| `downloads/` | Staging folder for the SDK download during setup | No |

Rules for this folder:

- **Never commit or share** anything under `ar-sdk/`, `ffmpeg/`, or
  `downloads/` — they contain large third-party binaries, licence-bound
  model weights, or both. `.gitignore` enforces this.
- **Never store API keys or credentials here** (or anywhere in the repo).
  The NGC CLI keeps its own key in its own configuration outside the
  project; the guided setup reads your key interactively at runtime and
  does not save it.
- The `.gitkeep` placeholders exist only so the expected folder structure
  is visible in a fresh clone. Replace them by following
  [`docs/INSTALLATION.md`](../docs/INSTALLATION.md).

See the [main README](../README.md) for the full installation walkthrough.

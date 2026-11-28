# Publishing Eye Contact Studio on GitHub

This guide is for Wasiq Shahzad Kamboh, the repository maintainer. Users installing the application should follow [README.md](README.md).

## 1. Check the package before publishing

This is version 1.0.0, the first intended public source release. The earlier build was reported to work by the author. This exact package must pass Windows GUI, clean installation, overlay removal, Ut Video and non-admin GPU inference checks before you publish. Keep the release as a draft until then. Do not describe it as a fully tested, self-contained installer. The ZIP contains application code, its original icon, screenshots, setup instructions and a model-acquisition script. SDK Core, NVIDIA weights, FFmpeg and native sample builds are separately acquired by each user. No account credentials are bundled.

Revoke the NGC key from your old archive if it was exposed or shared. Never upload the original ZIP. Do not use your personal key in any publicly distributed script. The provided ZIP has deliberately omitted credentials, private inputs, generated files, native dependencies and virtual environments.

## 2. Create the repository

1. Sign into GitHub. Open https://github.com/new.
2. Name the repository `eye-contact-studio`.
3. Enter the description: `Local GPU-accelerated eye contact correction for recorded videos, powered by NVIDIA Maxine and FFmpeg.`
4. Set visibility to **Public**. Public means people can browse and download the source without being invited; they still require compatible hardware and third-party access to use it.
5. Leave Add README and Add .gitignore unchecked because the package already contains these. Leave the license selection empty until you choose a license after reviewing rights and dependencies. Click Create repository.

## 3. Upload the actual source, not just a ZIP

1. Extract the supplied `EyeContactStudio-v1.0.0.zip` to a new folder.
2. Open the inner `EyeContactStudio` folder. You should see `main.py`, `README.md`, `PUBLISHING.md`, `requirements.txt`, `.gitignore`, `data/` and `src/` at the same level.
3. On GitHub's new empty repository page, click the link to upload existing files. In an existing repository, choose **Add file > Upload files**.
4. Drag the contents of the inner folder into the browser upload area, including the `data` and `src` directories. Do not drag just the outer ZIP or outer folder. Enable hidden files in File Explorer if necessary so `.gitignore` is visible.
5. Review the staged file list. There must be no `ngc api.txt`, `.venv/`, `.env`, `runs/`, `src/vendor/`, `data/ar-sdk/`, `data/ffmpeg/`, `data/downloads/`, personal videos or large SDK archives. If you installed the app before uploading, extract a separate clean copy from the supplied ZIP instead of dragging the installed tree. Browser uploads do not apply your local `.gitignore` filtering automatically.
6. Set the commit message to `Initial release of Eye Contact Studio v1.0.0` and click Commit changes.
7. Return to the repository root. `README.md` should render automatically with the real UI screenshots and installation guide. Confirm that `src/frontend/index.html` and `data/Icon.ico` are browsable and the project tree is intact.

Reference: https://docs.github.com/en/repositories/working-with-files/managing-files/adding-a-file-to-a-repository

### Alternative: GitHub Desktop

Install GitHub Desktop from https://desktop.github.com/. Add the extracted folder as a local repository (initialize it if needed), commit the source files, then Publish repository. Disable the private repository checkbox. If you already created an empty remote repository, clone it first, copy the clean package contents into the clone and commit/push instead. Review staged files carefully. Do not commit dependencies downloaded during setup.

## 4. Publish a downloadable release

A release provides a clear place for users to download the entire package with versioned notes. The source tree remains visible separately.

1. Open the repository and select **Releases** > **Create a new release** (or Draft a new release).
2. Choose a tag and create `v1.0.0` on the default branch.
3. Release title: `Eye Contact Studio v1.0.0`.
4. Add the notes below (adapt only verified details).
5. Drag the supplied ZIP into the release assets area. Do not upload a ZIP containing NVIDIA weights or user data. GitHub also automatically supplies a source archive from the tag.
6. Save as draft until the acceptance checklist in README.md passes. Once verified, leave **This is a pre-release** unchecked and publish the v1.0.0 release. Record the actual tested configuration in the notes.

Suggested release notes:

> Eye Contact Studio is a Windows desktop application that integrates NVIDIA Maxine gaze redirection with FFmpeg video preparation and export. Version 1.0.0 includes a redesigned interface, still-frame previews, progress tracking, cancellation, dependency diagnostics and guided model installation. The original video is not modified. The NVIDIA AR SDK and its models are obtained separately from NVIDIA NGC. Windows x64 with a supported NVIDIA Tensor Core GPU is required. This is a source distribution. See README.md for requirements, setup and limitations. Add your actual validated GPU and SDK configuration before publishing.

Reference: https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository

## 5. Repository presentation

In the About section, add topics such as `python`, `computer-vision`, `gaze-redirection`, `video-processing`, `ffmpeg`, `nvidia-maxine`, `desktop-application`, `ai` and `windows`. Use the public repository URL in your GitHub profile and LinkedIn Featured/Projects sections. Link the release page for downloads. In the LinkedIn post, distinguish your application engineering from NVIDIA's pretrained model. Include a real before/after example only after you verify inference and have permission to share the footage.

## 6. License and third-party dependencies

Public visibility alone does not make the code open source. Select an application license if you want others to use, modify and redistribute your own code. MIT is one common permissive option if you own the applicable rights and agree to its terms. This package does not presume your license choice. Add the selected license through GitHub's license template or in a later commit. NVIDIA's proprietary SDK, feature weights, sample code and FFmpeg remain subject to their own terms; no license for your Python/HTML code can override those terms. Do not claim the entire technology stack is yours.

## 7. Test the public download

Open the repository in a signed-out browser window. Verify source access, README images and the release asset download. Download into a new directory and follow the README on a clean compatible Windows computer. Do not use paths or pre-installed packages from your development machine for that clean test. A person who downloads the ZIP can inspect its code anywhere, but installation and inference require the supported environment and NVIDIA access. Document exact versions, test results and known limitations before announcing the release.

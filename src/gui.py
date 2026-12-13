"""Desktop bridge. All media and inference work is delegated to pipeline modules."""
from __future__ import annotations
import os
import threading
from pathlib import Path
from typing import Any
import webview
from . import __version__, pipeline, media_preview, settings as settings_module

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_HTML = Path(__file__).parent / 'frontend' / 'index.html'


def dialog(kind: str) -> Any:
    return getattr(webview.FileDialog, kind) if hasattr(webview, 'FileDialog') else getattr(webview, kind + '_DIALOG')


class AppApi:
    def __init__(self) -> None:
        # NOTE: must stay private. pywebview recursively walks every public
        # attribute of the JS API object to build the bridge; a public
        # `window` reference leads into the WinForms object graph
        # (window.native.AccessibilityObject.Bounds.Empty...) which never
        # terminates, wedging bridge generation and leaving the UI stuck
        # on "Checking setup".
        self._window: webview.Window | None = None
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._state: dict[str, Any] = dict(busy=False, done=False, success=False, stage='idle', message='No active job.', detail='', overall_progress=0.0, stage_progress=0.0, elapsed_text='00:00', eta_text='—', error='', input_path='', output_path='', result_path='', source=None, result=None, cancelling=False, segments=[])

    def _snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def _update(self, **values: Any) -> None:
        with self._lock:
            self._state.update(values)

    def get_state(self) -> dict:
        return self._snapshot()

    def check_setup(self) -> dict:
        checks = pipeline.dependency_report()
        return {'ready': all(c['ok'] for c in checks), 'checks': checks, 'version': __version__}

    # --- Settings -----------------------------------------------------
    # Applied settings are snapshotted when a job starts, so changing a
    # toggle mid-job never alters a running pipeline. Appearance (theme)
    # applies immediately in the frontend regardless.

    def get_settings(self) -> dict:
        cfg = settings_module.load_settings()
        return {'ok': True, 'settings': cfg.to_dict(),
                'path': str(settings_module.default_settings_path()),
                'temp_dir': str(pipeline.TEMP_JOBS_DIR)}

    def save_settings(self, patch: dict) -> dict:
        try:
            cfg = settings_module.load_settings()
            if isinstance(patch, dict):
                cfg.update(patch)
            cfg = settings_module.save_settings(cfg)
            return {'ok': True, 'settings': cfg.to_dict()}
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}

    def reset_settings(self) -> dict:
        try:
            cfg = settings_module.save_settings(settings_module.Settings())
            return {'ok': True, 'settings': cfg.to_dict()}
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}

    def clear_temp(self) -> dict:
        """Delete finished job folders under the runs directory.

        Only folders named like our own job dirs are removed, and never
        while a job is running.
        """
        if self._snapshot()['busy']:
            return {'ok': False, 'error': 'Finish the current job first.'}
        import re as _re
        import shutil as _shutil
        pattern = _re.compile(r'^\d{8}_\d{6}_[0-9a-f]{8}$')
        removed = 0
        root = pipeline.TEMP_JOBS_DIR
        try:
            if root.is_dir():
                for entry in root.iterdir():
                    if entry.is_dir() and pattern.match(entry.name):
                        _shutil.rmtree(entry, ignore_errors=True)
                        removed += 1
        except OSError as exc:
            return {'ok': False, 'error': str(exc)}
        return {'ok': True, 'removed': removed}

    def _load_source(self, path: str) -> dict:
        try:
            source = Path(path).resolve()
            if source.suffix.lower() not in pipeline.VIDEO_EXTENSIONS or not source.is_file():
                raise ValueError('Choose a supported video file.')
            info = media_preview.describe_video(source)
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}
        self._update(input_path=str(source), source=info, output_path='', result_path='', result=None, done=False, success=False, stage='idle', error='', overall_progress=0.0, stage_progress=0.0, elapsed_text='00:00', eta_text='—', message='No active job.', detail='', segments=[])
        return {'ok': True}

    def pick_input(self) -> dict:
        if self._snapshot()['busy'] or self._window is None:
            return {'ok': False, 'error': 'Finish the current job first.'}
        selected = self._window.create_file_dialog(dialog('OPEN'), allow_multiple=False, file_types=('Video files (*.mp4;*.mov;*.mkv;*.avi;*.m4v;*.wmv)', 'All files (*.*)'))
        path = pipeline.normalize_dialog_result(selected)
        if not path:
            return {'ok': False, 'cancelled': True}
        return self._load_source(path)

    def pick_input_path(self, path: str) -> dict:
        """Load a video by path (used when the shell provides one, e.g. drag & drop)."""
        if self._snapshot()['busy']:
            return {'ok': False, 'error': 'Finish the current job first.'}
        if not path:
            return {'ok': False, 'cancelled': True}
        return self._load_source(str(path))

    def pick_output(self) -> dict:
        state = self._snapshot()
        if state['busy'] or not state['source'] or self._window is None:
            return {'ok': False, 'error': 'Choose a video first.'}
        source = Path(state['input_path'])
        selected = self._window.create_file_dialog(dialog('SAVE'), directory=str(source.parent), save_filename=source.stem + '_eyecontact.mp4', file_types=('MP4 video (*.mp4)',))
        path = pipeline.normalize_dialog_result(selected)
        if not path:
            return {'ok': False, 'cancelled': True}
        target = Path(path)
        if target.suffix.lower() != '.mp4':
            target = target.with_suffix('.mp4')
        if target.exists():
            return {'ok': False, 'error': 'Choose a new file name. Existing files are never replaced.'}
        self._update(output_path=str(target.resolve()))
        return {'ok': True}

    def reset_output(self) -> dict:
        if not self._snapshot()['busy']:
            self._update(output_path='')
        return {'ok': True}

    def start_processing(self) -> dict:
        try:
            pipeline.ensure_required_paths()
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}
        with self._lock:
            if self._state['busy'] or not self._state['source']:
                return {'ok': False, 'error': 'Choose a video and finish any existing job first.'}
            source, destination = self._state['input_path'], self._state['output_path']
            # A previous run's export is not reused as a destination.
            if destination and Path(destination).exists():
                destination = ''
            self._cancel.clear()
            self._state.update(busy=True, done=False, success=False, stage='preparing', message='Getting things ready', detail='', overall_progress=0.0, stage_progress=0.0, elapsed_text='00:00', eta_text='—', error='', result_path='', result=None, cancelling=False, output_path=destination, segments=[])
            # Snapshot settings for this job; later edits apply to the next job.
            job_settings = settings_module.load_settings().to_dict()
        threading.Thread(target=self._worker, args=(source, destination, job_settings), daemon=True).start()
        return {'ok': True}

    def _worker(self, source: str, destination: str, job_settings: dict | None = None) -> None:
        def report(values: dict) -> None:
            # Keep the user's optional copy preference independent of internal paths.
            values = {k: v for k, v in values.items() if k not in ('input_path', 'output_path', 'result_path', 'busy', 'done', 'success')}
            self._update(**values)
        try:
            result = pipeline.process_video(input_path=source, output_path=destination, progress_callback=report, cancel_event=self._cancel, settings=job_settings)
            try:
                info = media_preview.describe_video(result)
            except Exception:
                info = None
            self._update(busy=False, done=True, success=True, stage='done', message='Export complete.', detail='Open it to review the eye contact before sharing.', overall_progress=100.0, stage_progress=100.0, eta_text='00:00', result_path=str(result), result=info, cancelling=False)
            if job_settings and job_settings.get('open_folder_after'):
                try:
                    os.startfile(str(result.parent))  # noqa: S606 - user opted in
                except (OSError, AttributeError):
                    pass
        except pipeline.ProcessingCancelled as exc:
            self._update(busy=False, done=True, success=False, stage='cancelled', message='Processing cancelled.', detail=str(exc), cancelling=False, eta_text='—')
        except Exception as exc:
            self._update(busy=False, done=True, success=False, stage='error', message='Something interrupted processing.', detail='Review the details below or check the setup guide.', error=str(exc), cancelling=False, eta_text='—')

    def cancel(self) -> dict:
        if self._snapshot()['busy']:
            self._cancel.set()
            self._update(cancelling=True)
        return {'ok': True}

    def open_item(self, kind: str) -> dict:
        state = self._snapshot()
        sidecar_log = ''
        if state['result_path']:
            candidate = Path(state['result_path']).with_name(f"{Path(state['result_path']).stem}_job.log")
            sidecar_log = str(candidate) if candidate.is_file() else ''
        mapping = {'input': state['input_path'], 'result': state['result_path'], 'folder': str(Path(state['result_path']).parent) if state['result_path'] else '', 'runs': str(pipeline.TEMP_JOBS_DIR), 'guide': str(PROJECT_ROOT / 'README.md'), 'log': sidecar_log, 'settings': str(settings_module.default_settings_path())}
        value = mapping.get(kind)
        if not value or not Path(value).exists():
            return {'ok': False, 'error': 'This file or folder is not available yet.'}
        try:
            os.startfile(value)
            return {'ok': True}
        except (OSError, AttributeError) as exc:
            return {'ok': False, 'error': str(exc)}


def _system_light() -> bool:
    """True when Windows is in light mode (best effort, registry read)."""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize')
        with key:
            value, _ = winreg.QueryValueEx(key, 'AppsUseLightTheme')
        return bool(value)
    except Exception:
        return False


def main() -> None:
    if os.name != 'nt':
        raise RuntimeError('This desktop release targets Windows x64. See README.md.')
    api = AppApi()
    try:
        theme = settings_module.load_settings().theme
    except Exception:
        theme = 'system'
    resolved_light = _system_light() if theme == 'system' else theme.endswith('-light')
    bg = '#f4f4f7' if resolved_light else '#14151d'
    window = webview.create_window(f'Eye Contact Studio {__version__}', url=str(FRONTEND_HTML), js_api=api, width=1280, height=850, min_size=(960, 650), background_color=bg, text_select=True, resizable=True)
    api._window = window
    def closing() -> bool:
        if api.get_state()['busy']:
            return False
        return True
    window.events.closing += closing
    def set_native_icon() -> None:
        # On Windows the native window is a WinForms Form. The in-app icon is
        # always available, even when the renderer does not expose that Form.
        try:
            import clr
            clr.AddReference('System.Drawing')
            from System.Drawing import Icon
            if window.native is not None:
                window.native.Icon = Icon(str(PROJECT_ROOT / 'data' / 'Icon.ico'))
        except Exception:
            pass
    window.events.shown += set_native_icon
    webview.start(gui='edgechromium', http_server=True, debug=False, private_mode=True)


if __name__ == '__main__':
    main()

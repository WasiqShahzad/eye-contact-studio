"""Desktop bridge. All media and inference work is delegated to pipeline modules."""
from __future__ import annotations
import os
import threading
from pathlib import Path
from typing import Any
import webview
from . import pipeline, media_preview

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_HTML = Path(__file__).parent / 'frontend' / 'index.html'


def dialog(kind: str) -> Any:
    return getattr(webview.FileDialog, kind) if hasattr(webview, 'FileDialog') else getattr(webview, kind + '_DIALOG')


class AppApi:
    def __init__(self) -> None:
        self.window: webview.Window | None = None
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._state: dict[str, Any] = dict(busy=False, done=False, success=False, stage='idle', message='No active job.', detail='', overall_progress=0.0, stage_progress=0.0, elapsed_text='00:00', eta_text='—', error='', input_path='', output_path='', result_path='', source=None, result=None, cancelling=False)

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
        return {'ready': all(c['ok'] for c in checks), 'checks': checks}

    def pick_input(self) -> dict:
        if self._snapshot()['busy'] or self.window is None:
            return {'ok': False, 'error': 'Finish the current job first.'}
        selected = self.window.create_file_dialog(dialog('OPEN'), allow_multiple=False, file_types=('Video files (*.mp4;*.mov;*.mkv;*.avi;*.m4v;*.wmv)', 'All files (*.*)'))
        path = pipeline.normalize_dialog_result(selected)
        if not path:
            return {'ok': False, 'cancelled': True}
        try:
            source = Path(path).resolve()
            if source.suffix.lower() not in pipeline.VIDEO_EXTENSIONS or not source.is_file():
                raise ValueError('Choose a supported video file.')
            info = media_preview.describe_video(source)
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}
        self._update(input_path=str(source), source=info, output_path='', result_path='', result=None, done=False, success=False, stage='idle', error='', overall_progress=0.0, stage_progress=0.0, elapsed_text='00:00', eta_text='—', message='No active job.', detail='')
        return {'ok': True}

    def pick_output(self) -> dict:
        state = self._snapshot()
        if state['busy'] or not state['source'] or self.window is None:
            return {'ok': False, 'error': 'Choose a video first.'}
        source = Path(state['input_path'])
        selected = self.window.create_file_dialog(dialog('SAVE'), directory=str(source.parent), save_filename=source.stem + '_eyecontact.mp4', file_types=('MP4 video (*.mp4)',))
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
            self._state.update(busy=True, done=False, success=False, stage='preparing', message='Getting things ready', detail='', overall_progress=0.0, stage_progress=0.0, elapsed_text='00:00', eta_text='—', error='', result_path='', result=None, cancelling=False, output_path=destination)
        threading.Thread(target=self._worker, args=(source, destination), daemon=True).start()
        return {'ok': True}

    def _worker(self, source: str, destination: str) -> None:
        def report(values: dict) -> None:
            # Keep the user's optional copy preference independent of internal paths.
            values = {k: v for k, v in values.items() if k not in ('input_path', 'output_path', 'result_path', 'busy', 'done', 'success')}
            self._update(**values)
        try:
            result = pipeline.process_video(input_path=source, output_path=destination, progress_callback=report, cancel_event=self._cancel)
            try:
                info = media_preview.describe_video(result)
            except Exception:
                info = None
            self._update(busy=False, done=True, success=True, stage='done', message='Export complete.', detail='Open it to review the eye contact before sharing.', overall_progress=100.0, stage_progress=100.0, eta_text='00:00', result_path=str(result), result=info, cancelling=False)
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
        mapping = {'input': state['input_path'], 'result': state['result_path'], 'folder': str(Path(state['result_path']).parent) if state['result_path'] else '', 'runs': str(pipeline.TEMP_JOBS_DIR), 'guide': str(PROJECT_ROOT / 'README.md')}
        value = mapping.get(kind)
        if not value or not Path(value).exists():
            return {'ok': False, 'error': 'This file or folder is not available yet.'}
        try:
            os.startfile(value)
            return {'ok': True}
        except (OSError, AttributeError) as exc:
            return {'ok': False, 'error': str(exc)}


def main() -> None:
    if os.name != 'nt':
        raise RuntimeError('This desktop release targets Windows x64. See README.md.')
    api = AppApi()
    window = webview.create_window('Eye Contact Studio', url=str(FRONTEND_HTML), js_api=api, width=1280, height=850, min_size=(960, 650), background_color='#11121c', text_select=True, resizable=True)
    api.window = window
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

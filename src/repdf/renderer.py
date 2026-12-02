from __future__ import annotations

from repdf.strings import tr

import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import tempfile
import time
from collections import OrderedDict
from pathlib import Path
from typing import TextIO

from PySide6.QtCore import QObject, QTimer, Signal

FROZEN_START_TIMEOUT = 120
BACKEND_START_TIMEOUT = 120


def start_render_backend() -> subprocess.Popen[str]:
    if getattr(sys, "frozen", False):
        return _start_frozen_backend()
    creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    process = subprocess.Popen(
        [sys.executable, "-m", "repdf.render_worker", "--server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        bufsize=1,
        creationflags=creation_flags,
    )
    assert process.stdout is not None
    received = threading.Event()
    startup = []
    def read_ready():
        try:
            startup.append(process.stdout.readline())
        except (OSError, ValueError):
            pass
        finally:
            received.set()
    threading.Thread(target=read_ready, daemon=True).start()
    if not received.wait(BACKEND_START_TIMEOUT):
        close_render_backend(process, terminate_tree=True)
        raise RuntimeError(tr('PDF 預覽後端啟動逾時。'))
    try:
        ready = json.loads(startup[0] if startup else '')
    except json.JSONDecodeError as exc:
        close_render_backend(process, terminate_tree=True)
        raise RuntimeError(tr('無法啟動 PDF 預覽後端。')) from exc
    if ready.get("type") != "ready":
        close_render_backend(process, terminate_tree=True)
        raise RuntimeError(tr('PDF 預覽後端未正確啟動。'))
    return process


def _start_frozen_backend() -> subprocess.Popen[str]:
    # Windowed executables have no stdin/stdout; use an authenticated local socket.
    token = secrets.token_hex(32)
    with tempfile.TemporaryFile() as diagnostics, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(.25)
        port = listener.getsockname()[1]
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        environment = os.environ.copy()
        environment.pop('PYINSTALLER_RESET_ENVIRONMENT', None)
        process = subprocess.Popen(
            [sys.executable, "--render-server", str(port), token],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=diagnostics,
            creationflags=flags,
            env=environment,
        )
        try:
            deadline = time.monotonic() + FROZEN_START_TIMEOUT
            while True:
                if process.poll() is not None:
                    raise RuntimeError(f'PDF worker exited with code {process.returncode}.')
                if time.monotonic() >= deadline:
                    raise TimeoutError(f'PDF worker did not connect within {FROZEN_START_TIMEOUT} seconds.')
                try:
                    connection, _address = listener.accept()
                    break
                except socket.timeout:
                    continue
            with connection:
                connection.settimeout(max(.1, deadline - time.monotonic()))
                process.stdin = connection.makefile("w", encoding="utf-8")
                process.stdout = connection.makefile("r", encoding="utf-8")
                ready = json.loads(process.stdout.readline())
                if ready.get('type') == 'starting' and ready.get('token') == token:
                    connection.settimeout(max(.1, deadline - time.monotonic()))
                    ready = json.loads(process.stdout.readline())
                if ready.get('type') == 'startup_error' and ready.get('token') == token:
                    raise RuntimeError(ready.get('message', 'PDF worker failed to load.'))
                if ready.get("type") != "ready" or ready.get("token") != token:
                    raise RuntimeError(tr('PDF 預覽後端驗證失敗。'))
                connection.settimeout(None)
            return process
        except Exception as exc:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            for stream in (process.stdin, process.stdout):
                if stream is not None:
                    stream.close()
            diagnostics.seek(0)
            details = diagnostics.read()[-8000:].decode('utf-8', errors='replace').replace(token, '[token]')
            raise RuntimeError(tr('無法啟動封裝版 PDF 預覽後端。') + '\n' + str(exc)
                               + ('\n' + details if details else '')) from exc


class RenderService(QObject):
    message = Signal(object)
    ready = Signal()
    startup_failed = Signal(str)

    def __init__(self, process: subprocess.Popen[str] | None = None, parent: QObject | None = None,
                 *, start_backend=None) -> None:
        super().__init__(parent)
        self.process = process
        self._lock = threading.Lock()
        self._busy = False
        self._active_payload = None
        self._pending: OrderedDict[object, dict[str, object]] = OrderedDict()
        self._closed = False
        self._starting = process is None
        self._startup_error = None
        self._backend_factory = start_backend or start_render_backend
        self._reader = threading.Thread(target=self._start_backend if self._starting else self._read_loop,
                                        daemon=True)
        if self._starting:
            # Let callers connect signals and enqueue requests before starting.
            QTimer.singleShot(0, self._begin_startup)
        else:
            self._reader.start()

    def _begin_startup(self):
        if not self._closed:
            self._reader.start()

    @property
    def closed(self):
        return self._closed

    @property
    def unavailable(self):
        return (self._closed or self._startup_error is not None
                or (self.process is not None and self.process.poll() is not None))

    def _start_backend(self):
        try:
            process = self._backend_factory()
        except Exception as exc:
            with self._lock:
                self._starting = False
                self._startup_error = str(exc)
                if self._closed:
                    return
                self.startup_failed.emit(self._startup_error)
                self._start_next()
            return
        with self._lock:
            self._starting = False
            self.process = process
            closed = self._closed
            if not closed:
                self.ready.emit()
                self._start_next()
        if closed:
            close_render_backend(process, terminate_tree=True)
        else:
            self._read_loop()

    def request(
        self, source: Path, scale: float, output_dir: Path, generation: int,
        *, document_id: int = 0, pages: list[int] | None = None, password: str | None = None,
        background: bool = False,
    ) -> None:
        payload: dict[str, object] = {
            "source": str(source),
            "scale": scale,
            "output_dir": str(output_dir),
            "generation": generation,
        }
        if pages is not None:
            payload["pages"] = list(pages)
        if password is not None:
            payload['password'] = password
        if background:
            payload['background'] = True
        with self._lock:
            if self._closed:
                return
            self._pending[document_id] = payload
            self._pending.move_to_end(document_id, last=background)
            self._start_next()

    def request_print(self, source, page, output_dir, generation, *, password=None, preview=False, annotation_changes=()):
        payload = {'type': 'print_preview' if preview else 'print_page', 'source': str(source), 'pages': [page],
                   'output_dir': str(output_dir), 'scale': (150 if preview else 300) / 72, 'generation': generation}
        payload['annotation_changes'] = annotation_changes
        if password is not None:
            payload['password'] = password
        with self._lock:
            if not self._closed:
                self._pending['print'] = payload
                self._start_next()

    def request_text(self, source: Path, page: int, start: tuple[float, float],
                     end: tuple[float, float], generation: int, document_id: int,
                     *, allow_ocr: bool = False, region_ocr: bool = False, password: str | None = None,
                     ocr_profile: str = 'builtin') -> None:
        payload: dict[str, object] = {
            "type": "ocr_region" if region_ocr else "copy_text", "source": str(source), "page": page,
            "start": start, "end": end, "generation": generation,
            "allow_ocr": allow_ocr,
            "ocr_profile": ocr_profile,
        }
        if password is not None:
            payload['password'] = password
        with self._lock:
            if self._closed:
                return
            self._pending[document_id] = payload
            self._pending.move_to_end(document_id, last=False)
            self._start_next()

    def cancel_pending(self, document_id: int) -> None:
        with self._lock:
            self._pending.pop(document_id, None)

    def release_document(self, document_id, source):
        with self._lock:
            self._pending[('release', document_id)] = {
                'type': 'release_document', 'source': str(source), 'generation': -1,
            }
            self._start_next()

    def request_search(self, payload):
        with self._lock:
            if self._closed:
                return
            self._pending[payload['document_id']] = payload
            self._start_next()

    def request_navigation(self, source, document_id, generation, kind, *, destination=None, password=None):
        payload = {'type': kind, 'source': str(source), 'generation': generation,
                   'document_id': document_id}
        if destination is not None:
            payload['destination'] = destination
        if password is not None:
            payload['password'] = password
        key = {'bookmarks': -3_000_000, 'navigate': -4_000_000, 'annotations': -5_000_000,
               'book_page': -6_000_000}[kind] - document_id
        with self._lock:
            self._pending[key] = payload
            self._pending.move_to_end(key, last=False)
            self._start_next()

    def request_image(self, source: Path, page: int, point, output_dir: Path,
                      generation: int, document_id: int, *, password: str | None = None,
                      region=None, annotation_changes=()) -> None:
        payload = {"type": "extract_image", "source": str(source), "page": page,
                   "point": point, "output_dir": str(output_dir), "generation": generation}
        if region is not None:
            payload["region"] = region
            payload["annotation_changes"] = annotation_changes
        if password is not None:
            payload['password'] = password
        with self._lock:
            if self._closed:
                return
            self._pending[document_id] = payload
            self._pending.move_to_end(document_id, last=False)
            self._start_next()

    def prioritize(self, document_id: int) -> None:
        with self._lock:
            if document_id in self._pending:
                self._pending.move_to_end(document_id, last=False)

    def _start_next(self) -> None:
        if self._starting:
            return
        while self._pending and not self._busy and not self._closed:
            key = next((key for key, value in self._pending.items() if not value.get('background')),
                       next(iter(self._pending)))
            payload = self._pending.pop(key)
            self._active_payload = payload
            self._busy = self._write(payload)
            if not self._busy:
                self._active_payload = None

    def _write(self, payload: dict[str, object]) -> bool:
        stream = self.process.stdin if self.process is not None else None
        if stream is None or self.process.poll() is not None:
            self.message.emit({
                "type": "error", "generation": payload["generation"],
                "message": self._startup_error or tr('PDF 預覽後端已停止。'),
                "document_id": payload.get('document_id'),
            })
            return False
        try:
            stream.write(json.dumps(payload) + "\n")
            stream.flush()
            return True
        except (OSError, ValueError) as exc:
            self.message.emit({"type": "error", "generation": payload["generation"],
                               "message": str(exc), "document_id": payload.get('document_id')})
            return False

    def _read_loop(self) -> None:
        stream: TextIO | None = self.process.stdout
        if stream is None:
            return
        try:
            for line in stream:
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                self.message.emit(payload)
                if payload.get("type") in {"done", "error"}:
                    with self._lock:
                        self._busy = False
                        self._active_payload = None
                        self._start_next()
        except (OSError, ValueError):
            pass
        finally:
            with self._lock:
                requests = [] if self._closed else list(self._pending.values())
                if not self._closed and self._active_payload is not None:
                    requests.append(self._active_payload)
                self._pending.clear()
                self._active_payload = None
                self._busy = False
            for request in requests:
                self.message.emit({'type': 'error', 'generation': request['generation'],
                                   'document_id': request.get('document_id'),
                                   'message': tr('PDF 預覽後端已停止。')})

    def close(self, *, terminate_tree: bool = False) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._pending.clear()
            self._active_payload = None
            process = self.process
        if process is None:
            return  # A startup in flight disposes its process when it returns.
        close_render_backend(process, terminate_tree=terminate_tree)


def close_render_backend(process, *, terminate_tree=False):
    if process.poll() is None:
        # Windows venv python.exe can launch a real interpreter child.
        if terminate_tree and sys.platform == 'win32':
            try:
                subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
                               timeout=5, check=False)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
    for stream in (process.stdin, process.stdout, process.stderr):
        if stream is not None:
            stream.close()

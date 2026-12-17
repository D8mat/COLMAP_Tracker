"""Optional disk proxies for frame-based playback. Originals stay in the edit cache."""
import hashlib
import threading
import tempfile
from pathlib import Path
from PySide6.QtCore import QObject, QStandardPaths, QTimer, QSize, Signal, Slot
from preview_cache import FrameCache


def build(paths, root, stop, progress):
    root.mkdir(parents=True, exist_ok=True)
    result = {}
    for index, (frame, name) in enumerate(paths.items(), 1):
        if stop.is_set():
            return {}
        source = Path(name).resolve()
        stat = source.stat()
        key = hashlib.sha256(f'{source}:{stat.st_size}:{stat.st_mtime_ns}'.encode()).hexdigest()
        target = root / (key + '.jpg')
        if not target.is_file():
            image = FrameCache.decode(name, (960, 960))
            if image.isNull():
                raise ValueError('Cannot decode ' + name)
            with tempfile.NamedTemporaryFile(dir=root, delete=False) as out:
                temp = Path(out.name)
            try:
                if not image.save(str(temp), 'JPG', 90):
                    raise OSError('Cannot write proxy for ' + name)
                temp.replace(target)
            finally:
                temp.unlink(missing_ok=True)
        result[frame] = str(target)
        if index % 10 == 0:
            progress(index * 100 // len(paths))
    return result


class ProxyPreview(QObject):
    finished = Signal(object, object, str)
    progress = Signal(int)

    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.cache = FrameCache(self, budget=128*1024*1024, ahead=40)
        self.cache.ready.connect(self.ready)
        self.owner = self.pending = None
        self.stop = threading.Event()
        self.root = Path(QStandardPaths.writableLocation(QStandardPaths.GenericCacheLocation)) / 'AlienTracker' / 'proxy960'
        menu = w.workspace.menu.addMenu('Playback proxies')
        self.action = menu.addAction('Build proxies (Solved / sequence)', self.start)
        self.use = menu.addAction('Use proxies during playback')
        self.use.setCheckable(True)
        self.use.setEnabled(False)
        self.use.triggered.connect(self.toggle)
        self.clear_action = menu.addAction('Clear disk proxies', self.clear)
        self.finished.connect(self.complete)
        self.progress.connect(self.report)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(200)
        self.buffered = ()

    @Slot(int)
    def report(self, percent):
        self.action.setText(f'Cancel build ({percent}%)')
        if self.w.status.text().startswith('Building playback proxies'):
            self.w.status.setText(f'Building playback proxies - {percent}%')

    def clear(self):
        if self.pending is not None:
            return
        if self.active():
            self.w.pause()
        self.owner = None
        self.use.setChecked(False)
        self.cache.configure(None, [])
        self.refresh()
        try:
            for path in self.root.glob('*.jpg'):
                if len(path.stem) == 64 and all(c in '0123456789abcdef' for c in path.stem):
                    path.unlink(missing_ok=True)
            self.w.status.setText('Disk proxies cleared')
        except OSError as exc:
            self.w.status.setText(str(exc))

    def toggle(self, enabled):
        w = self.w
        w.pause()
        if enabled:
            self.warm()
        elif w.sequence.active:
            w.sequence.request(w.sequence.frame)
        elif not w.source_mode and w.poses:
            w.request_solved(w.frame, immediate=True)
        self.refresh()

    def original(self):
        if self.w.sequence.active:
            return self.w.sequence.cache
        if not self.w.source_mode:
            return self.w.frame_cache

    def active(self):
        original = self.original()
        return original is not None and original.paths is self.owner and self.use.isChecked()

    def start(self):
        if self.pending is not None:
            self.stop.set()
            return
        original = self.original()
        if not original or not original.paths:
            self.w.status.setText('Switch to Solved frames or open an image sequence first.')
            return
        self.w.pause()
        paths = self.pending = original.paths
        self.clear_action.setEnabled(False)
        self.stop.clear()
        self.action.setText('Cancel build (0%)')
        self.w.status.setText('Building playback proxies in background...')
        def worker():
            try:
                result = build(paths, self.root, self.stop, self.progress.emit)
                self.finished.emit(paths, result, '')
            except Exception as exc:
                self.finished.emit(paths, {}, str(exc))
        self.worker = threading.Thread(target=worker, daemon=True)
        self.worker.start()

    def complete(self, paths, result, error):
        self.pending = None
        self.clear_action.setEnabled(True)
        self.action.setText('Build proxies (Solved / sequence)')
        original = self.original()
        if not original or original.paths is not paths:
            return
        if self.stop.is_set() or not result:
            self.w.status.setText(error or 'Proxy build cancelled')
            return
        self.w.pause()
        self.owner = paths
        self.cache.configure(self.root, [dict(frame=f, name=p) for f,p in result.items()])
        self.use.setEnabled(True)
        self.use.setChecked(True)
        self.w.status.setText(f'{len(result)} playback proxies ready')
        self.warm()
        self.refresh()

    def warm(self):
        if self.active():
            self.cache.request(self.w.sequence.frame if self.w.sequence.active else self.w.frame, QSize(960,960))

    def ready(self, generation, frame):
        w = self.w
        if generation != self.cache.generation or not self.active() or w.preview_export.running:
            return
        seq = w.sequence
        if seq.active and seq.playing and seq.requested == frame:
            seq.request(frame)
        elif not w.source_mode and w.playing and w._requested_frame == frame:
            w.request_solved(frame)

    def refresh(self):
        original = self.original()
        if self.pending is not None and (not original or original.paths is not self.pending):
            self.stop.set()
        self.use.setEnabled(bool(original and original.paths is self.owner))
        cache = self.cache if self.active() else original
        frames = ()
        if cache:
            with cache.condition:
                frames = tuple(sorted(f for f,img in cache.cache.items() if not img.isNull()))
        if frames != self.buffered:
            self.buffered = frames
            self.w.mask_timeline.update()

    def close(self):
        self.timer.stop()
        self.stop.set()
        self.cache.close()

"""Lightweight playback counters; timing is wall time, not GPU utilization."""
import time
from collections import deque,defaultdict
from functools import wraps
from PySide6.QtCore import QTimer,Qt
from PySide6.QtWidgets import QDockWidget,QLabel,QSizePolicy


def timed(stage):
    def decorate(function):
        @wraps(function)
        def call(self,*args,**kwargs):
            start=time.perf_counter()
            try:return function(self,*args,**kwargs)
            finally:
                diagnostics=getattr(self,'playback_diagnostics',None)
                if diagnostics:
                    diagnostics.samples[stage].append((time.perf_counter()-start)*1000)
                    if stage=='Image paint':diagnostics.painted(self)
        return call
    return decorate


class PlaybackDiagnostics:
    def __init__(self,w):
        self.w=w;self.samples=defaultdict(lambda:deque(maxlen=120));self.frames=deque(maxlen=240)
        self.last=None;self.dropped=0;self.was_playing=False
        self.label=QLabel();self.label.setWordWrap(True);self.label.setMinimumWidth(0);self.label.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred);self.label.setMargin(8);self.label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.dock=QDockWidget('Playback diagnostics',w);self.dock.setWidget(self.label)
        w.addDockWidget(Qt.BottomDockWidgetArea,self.dock)
        w.menuBar().addMenu('Diagnostics').addAction(self.dock.toggleViewAction())
        for widget in (w.image,w.video_widget,w.viewport):widget.playback_diagnostics=self
        for cache in (w.frame_cache,w.sequence.cache) if hasattr(w,'sequence') else (w.frame_cache,):
            original=cache.decode
            def decode(*args,_original=original,**kwargs):
                start=time.perf_counter()
                try:return _original(*args,**kwargs)
                finally:self.samples['Image decode'].append((time.perf_counter()-start)*1000)
            cache.decode=decode
        self.timer=QTimer(w);self.timer.timeout.connect(self.refresh);self.timer.start(500);self.refresh()

    def reset(self):
        self.frames.clear();self.last=None;self.dropped=0;self.was_playing=False
        self.samples.clear()

    def playing(self):
        w=self.w
        if hasattr(w,'sequence') and w.sequence.active:return w.sequence.playing
        if w.source_mode:return w.player.playbackState()==w.player.PlaybackState.PlayingState
        return w.playing

    def painted(self,widget):
        w=self.w
        if widget is not w.active_image() or not self.playing():return
        pixmap=widget.pixmap()
        if pixmap is None or pixmap.isNull():return
        if w.source_mode and not w.sequence.active and not w.transport.stamps:return
        frame=(w.sequence.frame if hasattr(w,'sequence') and w.sequence.active else w.transport.source_frame) if w.source_mode else w.frame
        now=time.perf_counter()
        if not self.was_playing:
            self.frames.clear();self.last=None;self.dropped=0;self.was_playing=True
        if self.last is not None and frame<self.last:
            self.frames.clear();self.last=None;self.dropped=0
        if frame==self.last:return
        if self.last is not None:self.dropped+=max(0,frame-self.last-1)
        self.last=frame;self.frames.append((now,frame))

    def refresh(self):
        playing=self.playing()
        if not playing:self.was_playing=False
        now=time.perf_counter();recent=[t for t,f in self.frames if now-t<=2]
        fps=(len(recent)-1)/(now-recent[0]) if playing and len(recent)>1 and recent[-1]>recent[0] else 0
        values=[]
        for name in ('Image decode','Video convert','Image paint','3D paint'):
            sample=list(self.samples[name]);values.append(f'{name}: {sum(sample)/len(sample):.1f} ms' if sample else name+': \u2014')
        self.label.setText(('Playing' if playing else 'Paused')+f' \u00b7 Displayed: {fps:.1f} fps \u00b7 Skipped frame IDs: {self.dropped}\n'+' | '.join(values)+'\nDistinct image paints; skips include missing solved frames. Video convert excludes codec decoding. Paint timings measure CPU submission, not GPU completion.')

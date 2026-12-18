"""Read-only previews of a running reconstruction, independent of the edit scene."""
import math
import re
import sqlite3
import struct
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QPixmap, QPainter, QColor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                               QPushButton, QStackedWidget, QProgressBar)
from desktop_viewport import Viewport
from preview_cache import FrameCache


def snapshot(folder):
    poses, points = [], []
    with (folder/'images.bin').open('rb') as f:
        count, = struct.unpack('<Q', f.read(8))
        for _ in range(count):
            values = struct.unpack('<I7dI', f.read(64))
            name = bytearray()
            while True:
                byte = f.read(1)
                if not byte or len(name)>1024:
                    raise ValueError('Incomplete image record')
                if byte==b'\0':
                    break
                name.extend(byte)
            size, = struct.unpack('<Q', f.read(8))
            f.seek(24*size, 1)
            filename = Path(name.decode()).name
            poses.append(dict(image_id=values[0],name=filename, frame=int(Path(filename).stem.split('_')[-1]),
                              camera=values[-1], q=values[1:5], t=values[5:8]))
        if f.tell()>f.seek(0,2):
            raise ValueError('Incomplete observations')
    with (folder/'points3D.bin').open('rb') as f:
        total, = struct.unpack('<Q', f.read(8))
        stride = max(1, math.ceil(total/40000))
        for i in range(total):
            row = struct.unpack('<Q3d3BdQ', f.read(51))
            if i%stride==0:
                points.append((row[1:4], tuple(c/255 for c in row[4:7]), row[7]))
            f.seek(row[-1]*8, 1)
        if f.tell()>f.seek(0,2):
            raise ValueError('Incomplete point tracks')
    return points, sorted(poses,key=lambda p:p['frame']), total


def preview(folder, stage, previous, storage=None):
    images = folder/'images'
    files = sorted(images.glob('frame_*.jpg'))
    if not files:
        return None
    count = len(files)
    path = files[-1]
    model = keys = None
    info = f'{count} frames'
    token = (stage,count)
    if stage in (2,3):
        with closing(sqlite3.connect((folder/'database.db').as_uri()+'?mode=ro', uri=True, timeout=.05)) as db:
            if stage==2:
                n = db.execute('SELECT count(*) FROM keypoints').fetchone()[0]
                row = db.execute('SELECT name,rows,cols,data FROM images JOIN keypoints USING(image_id) ORDER BY image_id DESC LIMIT 1').fetchone()
                if not row:
                    return None
                path = images/Path(row[0]).name
                info = f'{n}/{count} frames   |   {row[1]} features'
                keys = row[1:]
                token = (stage,n)
            else:
                n, pair = db.execute('SELECT count(*),max(pair_id) FROM two_view_geometries').fetchone()
                if pair:
                    name = db.execute('SELECT name FROM images WHERE image_id=?',(pair%2147483647,)).fetchone()
                    if name:
                        path = images/Path(name[0]).name
                info = f'{n} processed pairs'
                token = (stage,n)
    elif stage>=4:
        candidates = sorted(Path(storage.name).glob('*/points3D.bin')) if storage else []
        final = list((folder/'sparse').glob('*/points3D.bin'))
        if final:
            candidates.append(max(final,key=lambda p:p.stat().st_size))
        if not candidates:
            return None
        source = candidates[-1]
        token = (stage,source,source.stat().st_size)
        if previous==token:
            return None
        model = snapshot(source.parent)
        points, poses, total = model
        if not poses or not points:
            return None
        by_id = {p['image_id']:p for p in poses}
        with (folder/'tracking.log').open('rb') as log:
            log.seek(max(0,log.seek(0,2)-65536))
            ids = re.findall(rb'Registering image #(\d+)',log.read())
        current = next((by_id[int(i)] for i in reversed(ids) if int(i) in by_id),poses[-1])
        model = points,poses,current
        path = images/current['name']
        info = f'{len(poses)}/{count} cameras   |   {total:,} points'
    if token==previous:
        return None
    image = FrameCache.decode(str(path),(960,720))
    if image.isNull():
        return None
    if keys and keys[0]:
        from PySide6.QtGui import QImageReader
        size = QImageReader(str(path)).size()
        sx,sy = image.width()/max(1,size.width()), image.height()/max(1,size.height())
        painter = QPainter(image)
        try:
            painter.setPen(QColor('#40ffdb'))
            for i in range(0,keys[0],max(1,math.ceil(keys[0]/1800))):
                x,y = struct.unpack_from('<ff',keys[2],i*keys[1]*4)
                painter.drawEllipse(round(x*sx)-1,round(y*sy)-1,2,2)
        finally:
            painter.end()
    return token,info+'   |   '+path.name,image,model


class LiveTracking(QWidget):
    def __init__(self):
        super().__init__()
        self.pool = ThreadPoolExecutor(max_workers=1,thread_name_prefix='Tracking preview')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.title = QLabel()
        row.addWidget(self.title,1)
        self.switch = QPushButton('Frame')
        self.switch.clicked.connect(self.toggle)
        row.addWidget(self.switch)
        self.fit = QPushButton('Fit scene')
        row.addWidget(self.fit)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        self.bar.setRange(0,6)
        layout.addWidget(self.bar)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack,1)
        self.frame = QLabel()
        self.frame.setAlignment(Qt.AlignCenter)
        self.frame.setMinimumSize(1,1)
        self.stack.addWidget(self.frame)
        self.scene = Viewport()
        self.scene.installEventFilter(self)
        self.scene.gizmo.installEventFilter(self)
        self.stack.addWidget(self.scene)
        self.fit.clicked.connect(self.scene.fit)
        self.inset = QLabel(self.scene)
        self.inset.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.inset.setStyleSheet('border: 1px solid #55cbde')
        self.info = QLabel()
        layout.addWidget(self.info)
        self.future = self.image = None

    def eventFilter(self,obj,event):
        from PySide6.QtCore import QEvent
        if event.type() in (QEvent.MouseButtonPress,QEvent.Wheel):
            self.manual_view = True
        return False

    def begin(self):
        self.manual_view = False
        self.end()
        self.start = time.monotonic()
        self.next = 0
        self.token = None
        self.frame.setText('Waiting for frames...')
        self.info.clear()
        self.stack.setCurrentIndex(0)
        self.switch.setEnabled(False)
        self.fit.setEnabled(False)
        self.bar.setValue(0)
        self.title.setText('Starting tracking')

    def end(self):
        if self.future:
            self.future.cancel()
        self.future = self.image = None
        self.inset.clear()
        self.frame.clear()

    def toggle(self):
        self.stack.setCurrentIndex(1-self.stack.currentIndex())
        self.switch.setText('Frame' if self.stack.currentIndex() else '3D track')
        self.render_image()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.render_image()

    def render_image(self):
        if self.image is None:
            return
        w,h = self.stack.width(),self.stack.height()
        small = self.stack.currentIndex()==1
        size = QSize(max(1,w//4),max(1,h//3)) if small else QSize(max(1,w-2),max(1,h-2))
        pix = QPixmap.fromImage(self.image).scaled(size,Qt.KeepAspectRatio,Qt.SmoothTransformation)
        if small:
            self.inset.setPixmap(pix)
            self.inset.resize(pix.size()+QSize(2,2))
            self.inset.move(w-pix.width()-12,h-pix.height()-12)
            self.inset.raise_()
        else:
            self.frame.setPixmap(pix)

    def poll(self,job):
        now = time.monotonic()
        if now<self.next:
            return
        self.next = now+.2
        self.title.setText(f'{job.message}   |   {int(now-self.start)} s')
        self.bar.setValue(max(0,job.index-1))
        if self.future and not self.future.done():
            return
        if self.future:
            try:
                result = self.future.result()
            except (OSError,ValueError,sqlite3.Error,struct.error,OverflowError):
                result = None
            if result and result[0][0]==job.index:
                self.token,info,self.image,model = result
                self.info.setText(info)
                if model:
                    points,poses,current = model
                    first = not self.switch.isEnabled()
                    scene = self.scene
                    view = scene.yaw,scene.pitch,scene.center,scene.distance,scene.orthographic
                    scene.set_model(points,poses)
                    scene.set_pose(current)
                    if first:
                        self.switch.setEnabled(True)
                        self.fit.setEnabled(True)
                        self.switch.setText('Frame')
                        self.stack.setCurrentIndex(1)
                    elif self.manual_view:
                        scene.yaw,scene.pitch,scene.center,scene.distance,scene.orthographic = view
                self.render_image()
        self.future = self.pool.submit(preview,job.folder,job.index,self.token,getattr(job,'preview_storage',None))

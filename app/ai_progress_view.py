"""Read-only live AI preview; never changes the source playhead or project masks."""
from PySide6.QtCore import Qt,QRectF
from PySide6.QtGui import QImage,QPainter,QColor
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QProgressBar,QSizePolicy
from ai_progress_data import duration_text

class PreviewCanvas(QWidget):
    def __init__(self):
        super().__init__();self.image=QImage();self.message='Waiting for the first AI mask';self.setFixedHeight(160);self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
    def paintEvent(self,event):
        painter=QPainter(self);painter.fillRect(self.rect(),QColor('#171717'))
        if self.image.isNull():
            painter.setPen(QColor('#bbbbbb'));painter.drawText(self.rect(),Qt.AlignCenter,self.message);return
        size=self.image.size().scaled(self.size(),Qt.KeepAspectRatio)
        target=QRectF((self.width()-size.width())/2,(self.height()-size.height())/2,size.width(),size.height())
        painter.setRenderHint(QPainter.SmoothPixmapTransform);painter.drawImage(target,self.image)

class AIProgressView(QWidget):
    def __init__(self):
        super().__init__();self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        layout=QVBoxLayout(self);layout.setContentsMargins(0,4,0,4)
        self.heading=QLabel('AI preview - latest completed frame');layout.addWidget(self.heading)
        self.canvas=PreviewCanvas();layout.addWidget(self.canvas)
        self.bar=QProgressBar();layout.addWidget(self.bar)
        self.details=QLabel();self.details.setWordWrap(True);layout.addWidget(self.details)
        self.details.setToolTip('ETA estimates the remaining inference from elapsed inference time and completed frames. Media preparation and model loading have no reliable ETA.')
        self.running=False;self.last=None;self.hide()
    def begin(self):
        self.running=True;self.last=None;self.canvas.image=QImage();self.canvas.message='Waiting for the first AI mask';self.canvas.update()
        self.heading.setText('AI preview - latest completed frame');self.bar.setRange(0,0)
        self.details.setText('Preparing frames / loading model. ETA: estimating...');self.show()
    def stage(self,text):
        if self.running and self.last is None:self.details.setText(text+'\nETA: estimating...')
    def present(self,snapshot):
        if not self.running:return
        self.last=snapshot;self.canvas.image=snapshot['image'];self.canvas.update()
        completed,total=snapshot['completed'],snapshot['total'];percentage=100*completed/total
        self.bar.setRange(0,1000);self.bar.setValue(round(percentage*10));self.bar.setFormat(f'{percentage:.1f}%')
        self.details.setText(f'{completed}/{total} frames | source {snapshot["source_time"]:.3f} s | {snapshot["device"].upper()}\n'
                             f'{snapshot["rate"]:.2f} frames/s | remaining ~{duration_text(snapshot["eta"])}')
    def finish(self,success,message):
        self.running=False;self.bar.setRange(0,1000)
        if success:
            self.bar.setValue(1000);self.bar.setFormat('100%');self.heading.setText('AI preview - completed')
            self.details.setText('Complete - remaining 0s')
        else:
            self.bar.setValue(0);self.bar.setFormat('Stopped');self.heading.setText('AI preview - stopped')
            self.canvas.image=QImage();self.canvas.message='Provisional preview discarded';self.canvas.update();self.details.setText(message)
    def clear(self):
        self.running=False;self.last=None;self.canvas.image=QImage();self.canvas.update();self.hide()

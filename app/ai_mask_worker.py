"""Media preparation and isolated AI process with cancellation."""
import os,sys,json,time,subprocess,tempfile,shutil,uuid,copy
from pathlib import Path
from PySide6.QtCore import QThread,Signal
from PySide6.QtGui import QImage
from pipeline import ROOT,CONFIG

def ai_python():return ROOT/'.venv-ai'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
def ai_ready():return ai_python().is_file() and (ROOT/'models/sam2.1_hiera_tiny.pt').is_file()

class AIMaskWorker(QThread):
    result=Signal(object,str);progress=Signal(str);preview_ready=Signal(object)
    def __init__(self,path,sequence,start,end,rate,points,seed_image,seed_mask='',device='auto',samples=None):
        super().__init__();self.path=path;self.sequence=copy.deepcopy(sequence);self.start_time=start;self.end_time=end;self.samples=copy.deepcopy(samples)
        self.points=copy.deepcopy(points);self.seed_image=seed_image.copy();self.seed_mask=seed_mask;self.device=device
    def read_preview(self,path):
        if self.isInterruptionRequested():return
        try:
            snapshot=json.loads(path.read_text(encoding='utf-8'))
            if snapshot['completed']<=self.last_preview:return
            from PySide6.QtCore import Qt,QRectF
            from PySide6.QtGui import QPainter
            from ai_raster import tinted_mask
            image=QImage(snapshot['frame_path'])
            if image.isNull():return
            image=image.scaled(480,270,Qt.KeepAspectRatio,Qt.SmoothTransformation).convertToFormat(QImage.Format_ARGB32_Premultiplied)
            overlay=tinted_mask(snapshot['mask_path'])
            painter=QPainter(image);painter.drawImage(QRectF(0,0,image.width(),image.height()),overlay);painter.end()
            snapshot['image']=image;self.last_preview=snapshot['completed'];self.preview_ready.emit(snapshot)
        except (OSError,ValueError,KeyError):
            pass  # The preview is optional; a partially observed update can be retried.
    def process(self,command,log,preview_file=None):
        env=os.environ.copy();env.pop('PYTHONPATH',None);env.pop('QT_PLUGIN_PATH',None);env.pop('QT_QPA_PLATFORM_PLUGIN_PATH',None)
        with log.open('w',encoding='utf-8') as stream:
            process=subprocess.Popen(command,stdout=stream,stderr=subprocess.STDOUT,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            try:
                while process.poll() is None:
                    if self.isInterruptionRequested():
                        process.terminate();raise InterruptedError('AI cancelled; previous masks kept.')
                    time.sleep(.1)
                    if preview_file is not None:self.read_preview(preview_file)
                    with log.open('rb') as recent:
                        recent.seek(max(0,log.stat().st_size-2000));text=recent.read().decode('utf-8',errors='replace')
                    lines=[line for line in text.splitlines() if line.startswith(('FRAME ','DEVICE '))]
                    if lines:self.progress.emit(lines[-1])
                if preview_file is not None:self.read_preview(preview_file)
                if process.returncode:raise ValueError(log.read_text(encoding='utf-8',errors='replace')[-1800:])
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:process.wait(timeout=3)
                    except subprocess.TimeoutExpired:process.kill();process.wait()
    def run(self):
        self.last_preview=0
        output=ROOT/'projects/.ai_masks'/uuid.uuid4().hex;output.mkdir(parents=True)
        try:
            direction=1 if self.end_time>=self.start_time else -1
            from mask_frames import frame_samples,source_stamps,frame_filter
            samples=self.samples if self.samples is not None else frame_samples(source_stamps(self.path,self.sequence,self.isInterruptionRequested),self.start_time,self.end_time)
            times=[t for index,t in samples];count=len(times)
            with tempfile.TemporaryDirectory(prefix='alien-ai-') as temp:
                folder=Path(temp);frames=[]
                if self.sequence:
                    from preview_cache import FrameCache
                    for i,t in enumerate(times):
                        if self.isInterruptionRequested():raise InterruptedError('AI cancelled')
                        index=samples[i][0]
                        image=FrameCache.decode(str(Path(self.path)/self.sequence['files'][index]),(768,768))
                        dest=folder/f'{i:06}.jpg'
                        if image.isNull() or not image.save(str(dest),'JPG',95):raise ValueError('Cannot prepare AI frame.')
                        frames.append(str(dest))
                        if i%10==0 or i==count-1:self.progress.emit(f'Preparing AI frames: {i+1}/{count}')
                else:
                    self.progress.emit('Preparing video frames…')
                    self.process([CONFIG['ffmpeg'],'-v','error','-nostdin','-i',self.path,
                        '-vf',frame_filter(samples,768),'-vsync','0',
                        '-frames:v',str(count),str(folder/'%06d.jpg')],output/'decode.log')
                    frames=[str(p) for p in sorted(folder.glob('*.jpg'))]
                    if direction<0:frames.reverse()
                    if len(frames)!=count:raise ValueError('Cannot decode requested AI range. Shorten it.')
                # Use exactly the frame the user clicked for the initial segmentation.
                from PySide6.QtCore import Qt
                size=QImage(frames[0]).size()
                image=self.seed_image.scaled(size,Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
                if image.isNull() or not image.save(frames[0],'JPG',95):raise ValueError('Cannot prepare clicked image.')
                request=dict(frames=frames,times=times,coverage=[min(self.start_time,self.end_time),max(self.start_time,self.end_time)],points=self.points,seed_mask=self.seed_mask,output=str(output),device=self.device)
                file=folder/'request.json';file.write_text(json.dumps(request),encoding='utf-8')
                self.progress.emit('Loading SAM 2.1 Tiny…')
                command=[str(ai_python()),str(ROOT/'app/ai_inference.py'),str(file)]
                try:self.process(command,output/'inference.log',output/'progress.json')
                except ValueError:
                    if sys.platform!='darwin' or self.device!='auto' or self.isInterruptionRequested():raise
                    self.progress.emit('AI Auto failed. Retrying on CPU...')
                    request['device']='cpu';file.write_text(json.dumps(request),encoding='utf-8')
                    (output/'progress.json').unlink(missing_ok=True);self.last_preview=0
                    self.process(command,output/'cpu-retry.log',output/'progress.json')
                if self.isInterruptionRequested():raise InterruptedError('AI cancelled')
                result=json.loads((output/'result.json').read_text(encoding='utf-8'))
            self.result.emit(result,'AI masks ready')
        except Exception as exc:
            # Keep diagnostics, but never attach partial masks to the project.
            self.result.emit(None,str(exc))

"""Media preparation and isolated AI process with cancellation."""
import os,sys,json,time,subprocess,tempfile,shutil,uuid,copy
from pathlib import Path
from PySide6.QtCore import QThread,Signal
from PySide6.QtGui import QImage
from pipeline import ROOT,CONFIG

def ai_python():return ROOT/'.venv-ai'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
def ai_ready():return ai_python().is_file() and (ROOT/'models/sam2.1_hiera_tiny.pt').is_file()

class AIMaskWorker(QThread):
    result=Signal(object,str);progress=Signal(str)
    def __init__(self,path,sequence,start,end,rate,points,seed_image,seed_mask='',device='auto'):
        super().__init__();self.path=path;self.sequence=copy.deepcopy(sequence);self.start_time=start;self.end_time=end;self.rate=rate
        self.points=copy.deepcopy(points);self.seed_image=seed_image.copy();self.seed_mask=seed_mask;self.device=device
    def process(self,command,log):
        env=os.environ.copy();env.pop('PYTHONPATH',None);env.pop('QT_PLUGIN_PATH',None);env.pop('QT_QPA_PLATFORM_PLUGIN_PATH',None)
        with log.open('w',encoding='utf-8') as stream:
            process=subprocess.Popen(command,stdout=stream,stderr=subprocess.STDOUT,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            try:
                while process.poll() is None:
                    if self.isInterruptionRequested():
                        process.terminate();raise InterruptedError('AI cancelled; previous masks kept.')
                    time.sleep(.1)
                    text=log.read_text(encoding='utf-8',errors='replace')[-1000:]
                    lines=[line for line in text.splitlines() if line.startswith(('FRAME ','DEVICE '))]
                    if lines:self.progress.emit(lines[-1])
                if process.returncode:raise ValueError(log.read_text(encoding='utf-8',errors='replace')[-1800:])
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:process.wait(timeout=3)
                    except subprocess.TimeoutExpired:process.kill();process.wait()
    def run(self):
        output=ROOT/'projects/.ai_masks'/uuid.uuid4().hex;output.mkdir(parents=True)
        try:
            direction=1 if self.end_time>=self.start_time else -1
            count=min(301,int(abs(self.end_time-self.start_time)*self.rate+1e-5)+1)
            times=[max(0.,self.start_time+direction*i/self.rate) for i in range(count)]
            with tempfile.TemporaryDirectory(prefix='alien-ai-') as temp:
                folder=Path(temp);frames=[]
                if self.sequence:
                    from preview_cache import FrameCache
                    for i,t in enumerate(times):
                        if self.isInterruptionRequested():raise InterruptedError('AI cancelled')
                        index=min(len(self.sequence['files'])-1,max(0,int(t*self.sequence['fps']+1e-6)))
                        image=FrameCache.decode(str(Path(self.path)/self.sequence['files'][index]),(768,768))
                        dest=folder/f'{i:06}.jpg'
                        if image.isNull() or not image.save(str(dest),'JPG',95):raise ValueError('Cannot prepare AI frame.')
                        frames.append(str(dest))
                else:
                    self.progress.emit('Preparing video frames…')
                    self.process([CONFIG['ffmpeg'],'-v','error','-nostdin','-ss',str(min(times)),'-i',self.path,
                        '-vf',f'fps={self.rate}:start_time=0,scale=768:768:force_original_aspect_ratio=decrease',
                        '-frames:v',str(count),str(folder/'%06d.jpg')],output/'decode.log')
                    frames=[str(p) for p in sorted(folder.glob('*.jpg'))]
                    if direction<0:frames.reverse()
                    if len(frames)!=count:raise ValueError('Cannot decode requested AI range. Shorten it.')
                # Use exactly the frame the user clicked for the initial segmentation.
                from PySide6.QtCore import Qt
                size=QImage(frames[0]).size()
                image=self.seed_image.scaled(size,Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
                if image.isNull() or not image.save(frames[0],'JPG',95):raise ValueError('Cannot prepare clicked image.')
                request=dict(frames=frames,times=times,points=self.points,seed_mask=self.seed_mask,output=str(output),device=self.device)
                file=folder/'request.json';file.write_text(json.dumps(request),encoding='utf-8')
                self.progress.emit('Loading SAM 2.1 Tiny…')
                self.process([str(ai_python()),str(ROOT/'app/ai_inference.py'),str(file)],output/'inference.log')
                if self.isInterruptionRequested():raise InterruptedError('AI cancelled')
                result=json.loads((output/'result.json').read_text(encoding='utf-8'))
            self.result.emit(result,'AI masks ready')
        except Exception as exc:
            # Keep diagnostics, but never attach partial masks to the project.
            self.result.emit(None,str(exc))

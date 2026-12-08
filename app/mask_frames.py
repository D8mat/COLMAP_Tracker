"""Exact source-frame plans; no FPS resampling or skipped frame indices."""
import bisect
import os
import subprocess
import tempfile
import time
from pathlib import Path


def frame_samples(stamps,start,end,limit=0):
    if not stamps:raise ValueError('Wait for video frame indexing before tracking masks.')
    i=bisect.bisect_left(stamps,start);i=min(len(stamps)-1,i)
    if i and abs(stamps[i-1]-start)<=abs(stamps[i]-start):i-=1
    direction=1 if end>=start else -1
    indices=range(i,len(stamps)) if direction>0 else range(i,-1,-1)
    result=[]
    for index in indices:
        if index!=i and (stamps[index]-end)*direction>1e-6:break
        result.append((index,stamps[index]))
        if limit and len(result)>=limit+1:break
    return result


def source_stamps(path,sequence,cancel=lambda:False):
    if sequence:return [i/sequence['fps'] for i in range(len(sequence['files']))]
    from pipeline import CONFIG
    probe=Path(CONFIG['ffmpeg']).with_name('ffprobe.exe' if os.name=='nt' else 'ffprobe')
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as error:
        p=subprocess.Popen([str(probe),'-v','error','-select_streams','v:0','-show_entries',
            'frame=best_effort_timestamp_time','-of','csv=p=0',str(path)],stdout=output,stderr=error,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            while p.poll() is None:
                if cancel():raise InterruptedError('Tracking cancelled')
                time.sleep(.04)
            if p.returncode:raise ValueError('Cannot index source video frames.')
            output.seek(0);stamps=[]
            for line in output.read().decode().splitlines():
                try:stamps.append(float(line.split(',')[0]))
                except ValueError:continue
            if not stamps:raise ValueError('Source video has no frame timestamps.')
            return [t-stamps[0] for t in stamps]
        finally:
            if p.poll() is None:p.kill();p.wait()


def frame_filter(samples,size):
    first=min(i for i,t in samples);last=max(i for i,t in samples)
    return f'trim=start_frame={first}:end_frame={last+1},setpts=PTS-STARTPTS,scale={size}:{size}:force_original_aspect_ratio=decrease'

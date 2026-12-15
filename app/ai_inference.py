"""SAM 2.1 Tiny subprocess. Only this process imports PyTorch; results are atomic."""
import os
os.environ.setdefault('PYTORCH_ENABLE_MPS_FALLBACK','1')
import sys,json,shutil,tempfile,gc,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def device_for(torch,requested):
    if requested=='cpu':return 'cpu'
    if requested=='mps':
        if not torch.backends.mps.is_available():raise ValueError('MPS is unavailable. Select Auto or CPU.')
        return 'mps'
    if torch.backends.mps.is_available():return 'mps'
    return 'cuda' if torch.cuda.is_available() else 'cpu'

def infer(request):
    import torch,numpy as np
    from PIL import Image
    from sam2.build_sam import build_sam2_video_predictor
    torch.set_num_threads(min(4,os.cpu_count() or 1))
    device=device_for(torch,request.get('device','auto'))
    print('DEVICE '+device,flush=True)
    predictor=build_sam2_video_predictor('configs/sam2.1/sam2.1_hiera_t.yaml',str(ROOT/'models/sam2.1_hiera_tiny.pt'),device=device,apply_postprocessing=False)
    frames=request['frames'];times=request['times'];output=Path(request['output']);output.mkdir(exist_ok=True)
    seed=np.asarray(Image.open(request['seed_mask']).convert('L'))>0 if request.get('seed_mask') else None
    from ai_progress_data import progress_snapshot
    inference_started=time.monotonic()
    keys=[];previous=seed
    # Fixed batches bound video/state memory on shared-memory MacBook Air machines.
    offset=0
    while offset<len(frames):
        start=max(0,offset-1);end=min(len(frames),start+16)
        with tempfile.TemporaryDirectory(prefix='sam2-batch-',dir=output) as temp:
            for i,path in enumerate(frames[start:end]):shutil.copyfile(path,Path(temp)/f'{i:06}.jpg')
            with torch.inference_mode():
                state=predictor.init_state(video_path=temp,offload_video_to_cpu=True,offload_state_to_cpu=True,async_loading_frames=False)
                if previous is not None:predictor.add_new_mask(state,0,1,previous)
                else:
                    prompts=request['points'];points=np.array([[p[0],p[1]] for p in prompts],dtype=np.float32)
                    labels=np.array([p[2] for p in prompts],dtype=np.int32)
                    predictor.add_new_points_or_box(state,0,1,points=points,labels=labels,normalize_coords=False)
                for local,ids,logits in predictor.propagate_in_video(state):
                    absolute=start+local
                    pixels=(logits[0,0]>0).cpu().numpy();previous=pixels
                    if absolute<offset:continue
                    name=f'{absolute:06}.png';Image.fromarray(pixels.astype(np.uint8)*255).save(output/name)
                    snapshot=progress_snapshot(absolute+1,len(frames),time.monotonic()-inference_started,times[absolute],device)
                    snapshot.update(frame_path=frames[absolute],mask_path=str(output/name))
                    pending=output/'progress.tmp';pending.write_text(json.dumps(snapshot),encoding='utf-8')
                    try:pending.replace(output/'progress.json')
                    except PermissionError:pass  # A reader may briefly hold the file on Windows; next frame retries.
                    keys.append([times[absolute],name]);print(f'FRAME {absolute+1}/{len(frames)}',flush=True)
                del state,logits
        offset=end;gc.collect()
        if device=='mps':torch.mps.empty_cache()
    keys.sort(key=lambda k:k[0])
    coverage=request.get('coverage',[keys[0][0],keys[-1][0]])
    result=dict(shape='raster',name='AI object',enabled=True,start=coverage[0],end=coverage[1],keys=keys,coverage=[coverage],cache=str(output.resolve()),model='SAM 2.1 Hiera Tiny',device=device)
    temp=output/'result.tmp';temp.write_text(json.dumps(result),encoding='utf-8');temp.replace(output/'result.json')
    return result
if __name__=='__main__':
    if sys.argv[1]=='--check':
        from PIL import Image,ImageDraw
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);frames=[]
            for i in range(2):
                image=Image.new('RGB',(192,128),'white')
                ImageDraw.Draw(image).ellipse((60+i,30,130+i,100),fill='red')
                path=folder/f'{i}.jpg';image.save(path);frames.append(str(path))
            request=dict(frames=frames,times=[0.,.04],output=temp,points=[[.5,.5,1]],device='cpu')
            result=infer(request)
            if len(result['keys'])!=2:raise RuntimeError('SAM 2 tracking check failed')
            print('SAM 2 ready: CPU segmentation and tracking passed.')
    else:
        try:infer(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')))
        except Exception:
            import traceback;traceback.print_exc();sys.exit(1)

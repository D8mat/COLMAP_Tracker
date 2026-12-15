"""Optional SAM 2 environment; never changes the GUI Python dependencies."""
import os,sys,subprocess,urllib.request,venv,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SHA256='7402e0d864fa82708a20fbd15bc84245c2f26dff0eb43a4b5b93452deb34be69'
REV='2b90b9f5ceec907a1c18123530e92e794ad901a4'
def main():
    if not (3,10)<=sys.version_info[:2]<=(3,12):raise SystemExit('Use Python 3.10, 3.11 or 3.12 for AI setup.')
    env=ROOT/'.venv-ai';venv.EnvBuilder(with_pip=True,symlinks=sys.platform=='darwin').create(env)
    python=env/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    def pip(*args):subprocess.run([str(python),'-m','pip',*args],check=True)
    pip('install','--upgrade','pip','setuptools','wheel')
    pip('install','numpy==1.26.4','pillow==11.1.0','hydra-core==1.3.2','tqdm==4.67.1','iopath==0.1.10')
    args=['install','torch==2.5.1','torchvision==0.20.1']
    if sys.platform=='win32':args+=['--index-url','https://download.pytorch.org/whl/cpu']
    pip(*args)
    os.environ['SAM2_BUILD_CUDA']='0'
    pip('install','--no-build-isolation','--no-deps','git+https://github.com/facebookresearch/sam2.git@'+REV)
    model=ROOT/'models/sam2.1_hiera_tiny.pt';model.parent.mkdir(exist_ok=True)
    def checksum(path):
        digest=hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
        return digest.hexdigest()
    if not model.is_file() or checksum(model)!=SHA256:
        temporary=model.with_suffix('.download')
        print('Downloading SAM 2.1 Tiny weights (~156 MB)...',flush=True)
        urllib.request.urlretrieve('https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_tiny.pt',temporary)
        if checksum(temporary)!=SHA256:raise ValueError('Checkpoint checksum mismatch; download was not accepted.')
        temporary.replace(model)
    subprocess.run([str(python),str(ROOT/'app/ai_inference.py'),'--check'],check=True)
    print('AI setup complete. Restart ALIEN TRACKER.',flush=True)
if __name__=='__main__':main()

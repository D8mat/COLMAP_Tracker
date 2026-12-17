from pathlib import Path
import hashlib,os,shutil,subprocess,tempfile,urllib.request,zipfile

def windows_tool(root,key,value):
    path=Path(value)
    if not path.is_absolute():path=root/path
    if path.is_file():return str(path.resolve())
    name=key+'.exe'
    for folder in ('tools/colmap-glomap','tools/colmap/bin','tools/colmap','tools/ffmpeg/bin','tools/ffmpeg','colmap/bin','bin'):
        candidate=root/folder/name
        if candidate.is_file():return str(candidate.resolve())
    if key in ('colmap','glomap'):
        for base in (root/'tools',root/'colmap'):
            if base.is_dir():
                for candidate in sorted(base.rglob(name)):
                    if candidate.is_file() and not any(part.startswith('.install-') for part in candidate.parts):
                        return str(candidate.resolve())
    return shutil.which(name) or value

def blender_binary(path):
    p=Path(path)
    if p.suffix.lower()=='.app':p=p/'Contents/MacOS/Blender'
    return str(p) if p.is_file() and os.access(p,os.X_OK) else None

def mac_blender(value):
    found=blender_binary(value) or shutil.which('blender')
    if found:return found
    for folder in (Path('/Applications'),Path.home()/'Applications',Path.home()/'Library/Application Support/Steam/steamapps/common/Blender'):
        for pattern in ('Blender*.app','Blender*/*.app'):
            for app in sorted(folder.glob(pattern),reverse=True):
                if app.stem.lower().startswith('blender') and blender_binary(app):return blender_binary(app)
    return value

def install_colmap(root):
    target=root/'tools/colmap'
    # Preserve partially extracted packages and any user files.
    if target.exists():
        target=root/'tools/colmap-cpu'
        if target.exists():target=root/('tools/colmap-cpu-'+os.urandom(4).hex())
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent,prefix='.install-') as tmp:
        archive=Path(tmp)/'colmap.zip'
        print('Downloading COLMAP 3.12.3 for Windows (CPU)...',flush=True)
        urllib.request.urlretrieve('https://github.com/colmap/colmap/releases/download/3.12.3/colmap-x64-windows-nocuda.zip',archive)
        if hashlib.sha256(archive.read_bytes()).hexdigest()!='6a71b34fb4f0af600a5229db3c593eb888e3da7c214e42d6eea8c5ecec724e5e':
            raise ValueError('COLMAP archive checksum mismatch')
        with zipfile.ZipFile(archive) as z:z.extractall(Path(tmp)/'package')
        exe=next((Path(tmp)/'package').rglob('colmap.exe'))
        folder=exe.parent.parent if exe.parent.name.lower()=='bin' else exe.parent
        subprocess.run([str(exe),'-h'],check=True,stdout=subprocess.DEVNULL)
        folder.rename(target)

if __name__=='__main__':
    import sys
    from pipeline import ROOT,load_config
    config=load_config()
    if '--startup' in sys.argv and Path(config['colmap']).is_file():
        sys.exit(0)
    if not Path(config['colmap']).is_file():install_colmap(ROOT)
    config=load_config()
    subprocess.run([config['colmap'],'-h'],check=True,stdout=subprocess.DEVNULL)
    print('COLMAP ready:',config['colmap'])
    if not Path(config['ffmpeg']).is_file():print('Install FFmpeg and ffprobe in tools/ffmpeg/bin or add them to PATH.')

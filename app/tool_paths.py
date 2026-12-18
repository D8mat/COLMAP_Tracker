from pathlib import Path
import hashlib,os,shutil,subprocess,tempfile,urllib.request,zipfile

def ffmpeg_pair(path):
    exe=Path(path)
    return exe.is_file() and exe.with_name('ffprobe.exe').is_file()

def windows_tool(root,key,value):
    path=Path(value)
    if not path.is_absolute():path=root/path
    valid=ffmpeg_pair if key=="ffmpeg" else Path.is_file
    if valid(path):return str(path.resolve())
    name=key+'.exe'
    for folder in ('tools/colmap-glomap','tools/colmap/bin','tools/colmap','tools/ffmpeg/bin','tools/ffmpeg','colmap/bin','bin'):
        candidate=root/folder/name
        if valid(candidate):return str(candidate.resolve())
    if key in ('colmap','glomap','ffmpeg'):
        for base in (root/'tools',root/key):
            if base.is_dir():
                for candidate in sorted(base.rglob(name)):
                    if valid(candidate) and not any(part.startswith('.install-') for part in candidate.parts):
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
        from colmap_compat import colmap_env
        subprocess.run([str(exe),'-h'],env=colmap_env(exe),check=True,stdout=subprocess.DEVNULL)
        folder.rename(target)

FFMPEG_URL='https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip'
FFMPEG_SHA256='b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'


def check_ffmpeg(exe):
    for tool in (Path(exe),Path(exe).with_name('ffprobe.exe')):
        subprocess.run([str(tool),'-version'],check=True,timeout=15,stdout=subprocess.DEVNULL,
                       creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))


def install_ffmpeg(root):
    target=root/'tools/ffmpeg'
    target.parent.mkdir(exist_ok=True)
    if target.exists():
        target=target.with_name('ffmpeg-9.1-'+os.urandom(4).hex())
    with tempfile.TemporaryDirectory(dir=target.parent,prefix='.install-') as tmp:
        archive=Path(tmp)/'ffmpeg.zip'
        print('Downloading FFmpeg and ffprobe for Windows...',flush=True)
        digest=hashlib.sha256()
        with urllib.request.urlopen(FFMPEG_URL,timeout=60) as response, archive.open('wb') as out:
            for chunk in iter(lambda:response.read(1024*1024),b''):
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest()!=FFMPEG_SHA256:
            raise ValueError('FFmpeg archive checksum mismatch')
        package=Path(tmp)/'package'
        with zipfile.ZipFile(archive) as z:
            z.extractall(package)
        exe=next(package.rglob('ffmpeg.exe'))
        check_ffmpeg(exe)
        exe.parent.parent.rename(target)


if __name__=='__main__':
    import sys
    from pipeline import ROOT,load_config
    failed=False
    for key,valid,install in [('ffmpeg',ffmpeg_pair,install_ffmpeg),
                              ('colmap',lambda path:Path(path).is_file(),install_colmap)]:
        try:
            path=load_config()[key]
            if not valid(path):
                install(ROOT)
                path=load_config()[key]
            elif '--startup' in sys.argv:
                continue
            if key=='ffmpeg':
                check_ffmpeg(path)
            else:
                from colmap_compat import colmap_env
                subprocess.run([path,'-h'],env=colmap_env(path),check=True,stdout=subprocess.DEVNULL)
            print(key,'ready:',path)
        except Exception as exc:
            failed=True
            print(f'{key} setup failed: {exc}',file=sys.stderr)
    sys.exit(int(failed))

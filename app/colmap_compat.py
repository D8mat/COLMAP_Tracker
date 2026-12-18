"""Resolve renamed COLMAP options from the installed executable's help."""
import os
from pathlib import Path
import re
import subprocess


def select_option(help_text,modern,legacy):
    options=set(re.findall(r'--([A-Za-z0-9_.]+)',help_text))
    for name in (modern,legacy):
        if name in options:return '--'+name
    raise ValueError(f'COLMAP does not advertise {modern} or {legacy}. Check the configured executable.')


def windows_platforms(executable):
    """Only use Qt plugins shipped with this COLMAP distribution."""
    binary = Path(executable).resolve().parent
    roots = [binary]
    if binary.name.lower() == 'bin':
        roots.append(binary.parent)
    for root in roots:
        for folder in (root/'plugins'/'platforms', root/'platforms'):
            if (folder/'qwindows.dll').is_file():
                return folder
    return None


def colmap_env(executable):
    env = os.environ.copy()
    for key in ('QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH'):
        env.pop(key,None)
    if os.name == 'nt':
        binary = Path(executable).resolve().parent
        env['PATH'] = str(binary) + os.pathsep + env.get('PATH','')
        env.pop('QT_QPA_PLATFORM',None)
        platforms = windows_platforms(executable)
        if platforms:
            env['QT_PLUGIN_PATH'] = str(platforms.parent)
            env['QT_QPA_PLATFORM_PLUGIN_PATH'] = str(platforms)
    return env


def feature_options(executable):
    env=colmap_env(executable)
    def help_for(command):
        result=subprocess.run([str(executable),command,'-h'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
            text=True,encoding='utf-8',errors='replace',timeout=10,env=env,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode:raise ValueError(f'Cannot inspect COLMAP {command}: {result.stdout[-1200:]}')
        return result.stdout
    extraction=help_for('feature_extractor');matching=help_for('sequential_matcher')
    return (select_option(extraction,'FeatureExtraction.use_gpu','SiftExtraction.use_gpu'),
            select_option(extraction,'FeatureExtraction.max_image_size','SiftExtraction.max_image_size'),
            select_option(matching,'FeatureMatching.use_gpu','SiftMatching.use_gpu'))

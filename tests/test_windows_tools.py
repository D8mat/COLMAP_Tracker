import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from tool_paths import windows_tool, install_ffmpeg


class WindowsTools(unittest.TestCase):
    def test_incomplete_custom_install_falls_back_to_complete_package(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old = root / 'ffmpeg.exe'
            old.touch()
            exe = root / 'tools/ffmpeg/package/bin/ffmpeg.exe'
            exe.parent.mkdir(parents=True)
            exe.touch()
            exe.with_name('ffprobe.exe').touch()
            self.assertEqual(windows_tool(root, 'ffmpeg', str(old)), str(exe.resolve()))
            old.with_name('ffprobe.exe').touch()
            self.assertEqual(windows_tool(root, 'ffmpeg', str(old)), str(old.resolve()))

    def test_bad_archive_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            archive = root / 'bad.zip'
            archive.write_bytes(b'bad archive')
            with patch('tool_paths.FFMPEG_URL', archive.as_uri()):
                with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                    install_ffmpeg(root)
            self.assertFalse((root / 'tools/ffmpeg').exists())

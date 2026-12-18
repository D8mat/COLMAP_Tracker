import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from colmap_compat import feature_options,select_option

class CompatibilityTests(unittest.TestCase):
    def test_old_and_new_commands(self):
        for extraction,matching in [('SiftExtraction','SiftMatching'),('FeatureExtraction','FeatureMatching')]:
            with patch('colmap_compat.subprocess.run',side_effect=[
                SimpleNamespace(returncode=0,stdout=f'--{extraction}.use_gpu arg\n--{extraction}.max_image_size arg'),
                SimpleNamespace(returncode=0,stdout=f'--{matching}.use_gpu arg')]):
                self.assertEqual(feature_options('colmap'),(f'--{extraction}.use_gpu',f'--{extraction}.max_image_size',f'--{matching}.use_gpu'))
    def test_unknown_options_fail_clearly(self):
        with self.assertRaises(ValueError):select_option('--Other.option','FeatureExtraction.use_gpu','SiftExtraction.use_gpu')
        with patch('colmap_compat.subprocess.run',return_value=SimpleNamespace(returncode=1,stdout='failed')):
            with self.assertRaises(ValueError):feature_options('colmap')


    def test_windows_plugin_layouts(self):
        from tempfile import TemporaryDirectory
        from colmap_compat import windows_platforms
        for layout in ('plugins/platforms','bin/plugins/platforms','bin/platforms'):
            with self.subTest(layout=layout), TemporaryDirectory() as tmp:
                root=Path(tmp).resolve()
                exe=root/'bin/colmap.exe'
                folder=root/layout
                folder.mkdir(parents=True)
                self.assertIsNone(windows_platforms(exe))
                (folder/'qwindows.dll').touch()
                self.assertEqual(windows_platforms(exe),folder)

    @unittest.skipUnless(sys.platform=='win32','Windows Qt only')
    def test_child_does_not_inherit_tracker_qt(self):
        import os
        from tempfile import TemporaryDirectory
        from colmap_compat import colmap_env
        with TemporaryDirectory() as tmp, patch.dict(os.environ,QT_PLUGIN_PATH='tracker',QT_QPA_PLATFORM='broken'):
            root=Path(tmp).resolve()
            plugins=root/'plugins'
            (plugins/'platforms').mkdir(parents=True)
            (plugins/'platforms/qwindows.dll').touch()
            env=colmap_env(root/'bin/colmap.exe')
            self.assertEqual(env['QT_PLUGIN_PATH'],str(plugins))
            self.assertEqual(env['QT_QPA_PLATFORM_PLUGIN_PATH'],str(plugins/'platforms'))
            self.assertNotIn('QT_QPA_PLATFORM',env)
            self.assertEqual(os.environ['QT_PLUGIN_PATH'],'tracker')

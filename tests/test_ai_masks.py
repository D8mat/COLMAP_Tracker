import sys,unittest,copy
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ai_inference import device_for
from ai_raster import raster_path
from motion_masks import validate_masks,active

class AIMaskContracts(unittest.TestCase):
    def test_full_clip_sampling_has_no_301_frame_cap(self):
        from mask_sampling import sample_times
        forward=sample_times(.3,12.,29)
        self.assertEqual(len(forward),340);self.assertGreater(len(forward),301)
        self.assertLess(12-forward[-1],1/29)
        backward=sample_times(12.,0.,29)
        self.assertEqual(len(backward),349);self.assertEqual(backward[-1],0)
        self.assertEqual(sample_times(1,1,29),[1])
    def test_device_selection(self):
        def torch(mps,cuda=False):return SimpleNamespace(backends=SimpleNamespace(mps=SimpleNamespace(is_available=lambda:mps)),cuda=SimpleNamespace(is_available=lambda:cuda))
        self.assertEqual(device_for(torch(True),'auto'),'mps')
        self.assertEqual(device_for(torch(True),'cpu'),'cpu')
        self.assertEqual(device_for(torch(False),'auto'),'cpu')
        self.assertEqual(device_for(torch(False,True),'auto'),'cuda')
        with self.assertRaises(ValueError):device_for(torch(False),'mps')
    def test_raster_keys_and_nearest_sampling(self):
        m=dict(name='AI',shape='raster',enabled=True,start=0,end=.2,cache='/cache',keys=[[0.,'000000.png'],[.2,'000001.png']])
        validate_masks([m]);self.assertEqual(raster_path(m,.09).name,'000000.png');self.assertEqual(raster_path(m,.19).name,'000001.png')
        for bad in ['../mask.png','nested/mask.png','x.jpg','..\\mask.png']:
            broken=copy.deepcopy(m);broken['keys'][0][1]=bad
            with self.assertRaises(ValueError):validate_masks([broken])
        m['coverage']=[[0.,0.],[.2,.2]]
        validate_masks([m]);self.assertFalse(active(m,.1));self.assertTrue(active(m,.2))
        broken=copy.deepcopy(m);broken['keys'][1][0]=0
        with self.assertRaises(ValueError):validate_masks([broken])
if __name__=='__main__':unittest.main()

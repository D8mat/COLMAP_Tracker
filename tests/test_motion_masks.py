import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import copy
import unittest
import numpy as np
from motion_masks import validate_masks,rectangle,put_key,active,track_rectangle,geometry,vertices


class MotionMaskTests(unittest.TestCase):
    def mask(self):return dict(name='person',enabled=True,start=0.,end=2.,keys=[[0.,.1,.2,.2,.3],[2.,.5,.4,.3,.2]])
    def test_interpolation_and_endpoint_hold(self):
        m=self.mask();np.testing.assert_allclose(rectangle(m,1),[.3,.3,.25,.25])
        self.assertEqual(rectangle(m,4),m['keys'][-1][1:]);self.assertFalse(active(m,3))
        put_key(m,1,[.2,.2,.3,.3]);put_key(m,1,[.3,.2,.3,.3])
        self.assertEqual(len(m['keys']),3);self.assertEqual(rectangle(m,1),[.3,.2,.3,.3]);validate_masks([m])
    def test_invalid_documents(self):
        for field,value in [('end',-1),('enabled',1),('keys',[[0,0,0,-2,1]]),('keys',[[float('nan'),0,0,1,1]]),('keys',[[0,0,0,1,1],[0,0,0,1,1]])]:
            m=self.mask();m[field]=value
            with self.assertRaises(ValueError):validate_masks([m])
    def test_translation_and_reverse(self):
        rng=np.random.default_rng(42);patch=rng.integers(30,240,(24,32)).astype(np.uint8)
        a=np.zeros((100,160),np.uint8);b=a.copy();a[30:54,40:72]=patch;b[34:58,47:79]=patch
        moved,score=track_rectangle(a,b,[40/160,30/100,32/160,24/100])
        np.testing.assert_allclose(moved,[47/160,34/100,32/160,24/100]);self.assertGreater(score,.99)
        restored,_=track_rectangle(b,a,moved);np.testing.assert_allclose(restored,[.25,.3,.2,.24])
    def test_polygon_outside_and_interpolation(self):
        mask=dict(name='polygon',shape='polygon',enabled=True,start=0,end=2,keys=[[0,-.2,.1,.4,.1,.3,.8],[2,.2,.1,.8,.1,.7,.8]])
        validate_masks([mask]);np.testing.assert_allclose(geometry(mask,1),[0,.1,.6,.1,.5,.8],atol=1e-10)
        np.testing.assert_allclose(rectangle(mask,0),[-.2,.1,.6,.7])
        bad=copy.deepcopy(mask);bad['keys'][1].extend([1,1])
        with self.assertRaises(ValueError):validate_masks([bad])
        outside=self.mask();outside['keys']=[[0,-2,3,.2,.3]];validate_masks([outside])
        with self.assertRaisesRegex(ValueError,'left the image'):track_rectangle(np.zeros((100,160)),np.zeros((100,160)),[-2,3,.2,.3])
    def test_tracking_can_cross_image_edge(self):
        rng=np.random.default_rng(42);texture=rng.integers(0,255,(100,200),dtype=np.uint8)
        a=texture[:,:160].copy();b=np.zeros_like(a);b[:,4:]=a[:,:-4]
        moved,_=track_rectangle(a,b,[.84,.2,.15,.4])
        self.assertAlmostEqual(moved[0],.865);self.assertGreater(moved[0]+moved[2],1)
    def test_texture_loss_and_ambiguity_stop(self):
        a=np.zeros((100,160),np.uint8)
        with self.assertRaises(ValueError):track_rectangle(a,a,[.2,.2,.2,.2])
        rng=np.random.default_rng(7);a[20:40,32:64]=rng.integers(0,255,(20,32))
        with self.assertRaises(ValueError):track_rectangle(a,np.zeros_like(a),[.2,.2,.2,.2])

if __name__=='__main__':unittest.main()

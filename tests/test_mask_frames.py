import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from mask_frames import frame_samples,frame_filter
class MaskFrameTests(unittest.TestCase):
    def test_fractional_fps_all_frames(self):
        stamps=[i/(30000/1001) for i in range(500)]
        self.assertEqual([i for i,t in frame_samples(stamps,stamps[4],stamps[-1])],list(range(4,500)))
    def test_variable_rate_and_reverse(self):
        stamps=[0,.03,.07,.08,.2,.205,.4]
        self.assertEqual(frame_samples(stamps,.031,.4),list(enumerate(stamps))[1:])
        self.assertEqual(frame_samples(stamps,.4,.03),list(reversed(list(enumerate(stamps))[1:])))
    def test_limit_counts_frames_not_time(self):
        stamps=[0,.03,.07,.08,.2]
        self.assertEqual(frame_samples(stamps,0,.2,2),[(0,0),(1,.03),(2,.07)])
        self.assertEqual(frame_samples(stamps,.2,0,2),[(4,.2),(3,.08),(2,.07)])
    def test_exact_decoder_range(self):
        vf=frame_filter([(8,.3),(7,.2),(6,.1)],768)
        self.assertIn('start_frame=6:end_frame=9',vf);self.assertNotIn('fps=',vf)
    def test_no_index_no_guessed_frames(self):
        with self.assertRaises(ValueError):frame_samples([],0,10)
if __name__=='__main__':unittest.main()

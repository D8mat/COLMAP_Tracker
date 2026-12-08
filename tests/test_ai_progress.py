import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ai_progress_data import progress_snapshot,duration_text

class AIProgressTests(unittest.TestCase):
    def test_eta_warmup_and_completion(self):
        self.assertIsNone(progress_snapshot(0,20,0,1,'cpu')['eta'])
        self.assertIsNone(progress_snapshot(2,20,10,1,'cpu')['eta'])
        progress=progress_snapshot(3,10,6,.2,'cpu')
        self.assertEqual(progress['eta'],14);self.assertEqual(progress['rate'],.5)
        self.assertEqual(progress_snapshot(10,10,60,1,'cpu')['eta'],0)
    def test_backward_time_does_not_reverse_progress(self):
        a=progress_snapshot(3,10,6,12,'mps');b=progress_snapshot(4,10,16,11,'mps')
        self.assertGreater(b['completed'],a['completed']);self.assertLess(b['source_time'],a['source_time'])
        self.assertGreater(b['eta'],a['eta']) # slowdown updates the estimate
    def test_invalid_and_format(self):
        with self.assertRaises(ValueError):progress_snapshot(11,10,1,0,'cpu')
        with self.assertRaises(ValueError):progress_snapshot(1,10,float('nan'),0,'cpu')
        self.assertEqual(duration_text(None),'estimating...')
        self.assertEqual(duration_text(61.2),'1m 02s')
        self.assertEqual(duration_text(3600),'1h 00m')
if __name__=='__main__':unittest.main()

"""Tracking time samples independent of UI step limits."""
import math

def sample_times(start,end,rate):
    if any(not math.isfinite(v) for v in (start,end,rate)) or min(start,end)<0 or rate<=0:
        raise ValueError('Invalid tracking interval or sample rate.')
    direction=1 if end>=start else -1
    count=int(abs(end-start)*rate+1e-5)+1
    return [max(0.,start+direction*i/rate) for i in range(count)]

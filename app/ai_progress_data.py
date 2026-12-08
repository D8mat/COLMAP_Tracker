"""Progress math shared by inference and diagnostics; no Qt or torch dependency."""
import math

def progress_snapshot(completed,total,elapsed,source_time,device):
    if total<1 or not 0<=completed<=total or not math.isfinite(elapsed) or elapsed<0:
        raise ValueError('Invalid AI progress counters.')
    rate=completed/elapsed if elapsed>0 and completed else 0.
    eta=0. if completed==total else ((total-completed)/rate if completed>=3 and rate>0 else None)
    return dict(completed=completed,total=total,elapsed=elapsed,rate=rate,eta=eta,
                source_time=source_time,device=device)

def duration_text(seconds):
    if seconds is None:return 'estimating...'
    seconds=max(0,math.ceil(seconds));hours,seconds=divmod(seconds,3600);minutes,seconds=divmod(seconds,60)
    return f'{hours}h {minutes:02}m' if hours else (f'{minutes}m {seconds:02}s' if minutes else f'{seconds}s')

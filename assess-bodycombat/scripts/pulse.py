"""Generate candidate audio pulses from an already bounded mono 16 kHz float32 LE clip.
Requires numpy. Estimates are not validated musical beats. No identity or visual input.
"""
import argparse,json,math
import numpy as np

def estimate(x,start,bpm_min=65,bpm_max=215):
    if not (0<=start and math.isfinite(start) and 30<=bpm_min<bpm_max<=360):
        raise ValueError("检查起点和 BPM 范围")
    if len(x)<48000 or not np.isfinite(x).all() or np.ptp(x)<1e-6:
        return {"status":"insufficient","reason":"片段过短、静音或采样无效"}
    hz=np.fft.rfftfreq(1024,1/16000)
    win=np.hanning(1025)[:-1]
    frames=np.lib.stride_tricks.sliding_window_view(np.pad(x,(512,512)),1024)[::80]
    grid=np.arange(bpm_min,bpm_max+.001,.1)
    def band(lo,hi):
        sel=(hz>lo)&(hz<hi)
        chunks=[]
        for j in range(0,len(frames),512):
            spect=np.abs(np.fft.rfft(frames[j:j+512]*win))[:,sel]/win.sum()
            chunks.append(np.log1p(200*spect))
        y=np.concatenate(chunks)
        flux=np.maximum(0,np.diff(y,axis=0)).sum(axis=1)
        if flux.sum()<1e-8:
            return []
        t=np.arange(len(flux))*.005
        centered=flux-flux.mean()
        z=np.concatenate([np.exp(2j*np.pi*g[:,None]*t/60)@centered for g in np.array_split(grid,math.ceil(len(grid)/50))])/flux.sum()
        peaks=[]
        for j in np.argsort(-np.abs(z)):
            bpm=float(grid[j])
            if any(abs(bpm-a["bpm"])<max(2,30/(len(x)/16000)) for a in peaks):
                continue
            phase=float(np.angle(z[j])%(2*np.pi)/(2*np.pi)*60/bpm)
            peaks.append(dict(bpm=round(bpm,1),first_pulse=round(start+phase,4),strength=round(float(abs(z[j])),4)))
            if len(peaks)==4:
                break
        return peaks
    low,mid=band(25,155),band(160,7000)
    return dict(status="candidates_only" if low or mid else "insufficient",low=low,mid=mid)

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("clip")
    ap.add_argument("start",type=float,help="PTS of first audio sample in source seconds")
    ap.add_argument("--bpm",nargs=2,type=float,default=(65,215))
    args=ap.parse_args()
    print(json.dumps(estimate(np.fromfile(args.clip,dtype="<f4"),args.start,*args.bpm),ensure_ascii=False))

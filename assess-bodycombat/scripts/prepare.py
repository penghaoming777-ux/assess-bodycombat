"""Decode only designated windows. Input plan JSON and a fresh output directory."""
import sys,subprocess,json,re
from pathlib import Path
import numpy as np
from PIL import Image
from pulse import estimate

def read(f):
    return json.loads(Path(f).read_text(encoding="utf-8"))

def save(f,obj):
    Path(f).write_text(json.dumps(obj,ensure_ascii=False,indent=1,allow_nan=False),encoding="utf-8")

def frame(root,meta,i):
    return Path(root)/meta['folder']/f"{i:07d}.jpg"

def boxok(box,size):
    x,y,r,b=box
    if any(type(k)!=int for k in box) or not (0<=x<r<=size[0] and 0<=y<b<=size[1]):
        raise ValueError(f"裁剪框超界 {box} / {size}")
    return tuple(box)

def extract(plan,root):
    root=Path(root)
    root.mkdir(parents=True,exist_ok=False)
    items={}
    for n,(key,seg) in enumerate(plan['segments'].items()):
        source,a,b,move=seg
        if not 0<=a<b or not np.isfinite(b):
            raise ValueError(seg)
        path=Path(plan['files'][source]).resolve(strict=True)
        folder=f"s{n:03d}"
        dst=root/folder
        dst.mkdir()
        base=["ffmpeg","-y","-nostdin","-hide_banner","-loglevel","info","-threads","3",
              "-ss",str(a),"-t",str(b-a),"-i",str(path)]
        video=subprocess.run(base+["-map","0:v:0","-vf",f"trim=start=0:end={b-a},showinfo,settb=1/1000,setpts=N*40",
                "-fps_mode","passthrough","-q:v","2","-threads","2","-start_number","0",
                str(dst/"%07d.jpg")],capture_output=True)
        log=video.stderr.decode(errors='replace')
        times=[round(a+float(t),8) for t in re.findall(r"n:\s*\d+\s+pts:\s*-?\d+\s+pts_time:(\S+)",log)]
        if video.returncode or not times or len(times)!=len(list(dst.glob('*.jpg'))) or min(times)<a or max(times)>=b or any(np.diff(times)<0):
            raise ValueError(f"{key} 解码或时间核验失败，检查窗口与帧时间。"+log[-1200:])
        prev=None
        mad=[]
        for i,t in enumerate(times):
            with Image.open(dst/f"{i:07d}.jpg") as im:
                if i==0:
                    w,h=im.size
                    rect=boxok(plan.get('regions',{}).get(source,[int(w*.05),int(h*.12),int(w*.95),int(h*.95)]),im.size)
                x=np.asarray(im.crop(rect).convert("L"),dtype=np.int16)[::3,::3]
                mad.append(None if prev is None else float(np.abs(x-prev).mean()))
                prev=x
        near=[j for j,v in enumerate(mad) if v is not None and v<plan.get('threshold',0.4)]
        kept=np.delete(np.asarray(times),near)
        audio=dst/"audio.raw"
        ar=subprocess.run(base+["-map","0:a:0","-af",f"atrim=start=0:end={b-a},aresample=16000,ashowinfo",
                        "-ac","1","-f","f32le",str(audio)],capture_output=True)
        alog=ar.stderr.decode(errors="replace")
        onset=re.search(r"pts_time:(\S+)",alog)
        info={"status":"no_stream" if "matches no streams" in alog else "audio_unavailable"}
        if ar.returncode==0 and onset and audio.exists():
            start=a+float(onset[1])
            signal=np.fromfile(audio,dtype='<f4')
            info=dict(start=start,samples=len(signal),**estimate(signal,start))
        items[key]=dict(segment=seg,folder=folder,size=[w,h],pts=times,near=near,
            region=rect,threshold=plan.get('threshold',0.4),audio=info,
            max_gap=round(float(max(np.diff(kept),default=0)),6))
        save(root/'index.json',items)
        print(key,len(times),len(near),info["status"],flush=True)

if __name__=="__main__":
    extract(read(sys.argv[1]),sys.argv[2])

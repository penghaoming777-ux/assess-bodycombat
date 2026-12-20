"""ROI template recall; sheets preserve the true PTS. Never score these peaks directly."""
from pathlib import Path
import sys
from PIL import Image,ImageDraw,ImageFont
import numpy as np
from prepare import frame,read,save,boxok

def near(meta,t):
    if not meta["segment"][1]<=t<meta["segment"][2]:
        raise ValueError(f"取样超出窗口 {t}")
    return int(np.argmin(abs(np.asarray(meta["pts"])-t)))

def run(root,jobs,out):
    out=Path(out)
    out.mkdir(parents=True,exist_ok=False)
    index=read(Path(root)/"index.json")
    result=[]
    for num,j in enumerate(jobs):
        seg=j['segment']
        meta=index[seg]
        box=boxok(j.get("box",[0,0,*meta['size']]),meta["size"])
        t=meta['pts']
        def crop(i):
            with Image.open(frame(root,meta,i)) as im:
                return im.crop(box).convert("RGB")
        record=dict(person=j["person"],segment=seg,box=box,candidates=[],frames=[])
        positions=[near(meta,a) for a in j.get('times',[])]
        if 'template' in j:
            from scipy.signal import find_peaks
            from scipy.ndimage import gaussian_filter
            a,b=j.get("range",meta["segment"][1:3])
            if not meta["segment"][1]<=a<b<=meta["segment"][2]:
                raise ValueError("搜索范围超界")
            ids=np.array([i for i,s in enumerate(t) if a<=s<b])
            ref=near(meta,j['template'])
            if ref not in ids:
                raise ValueError("模板必须在搜索范围内")
            def vect(i):
                x=crop(i).convert("L")
                x.thumbnail((128,128))
                x=np.asarray(x,dtype=np.float32)
                return (gaussian_filter(x,1.2)-gaussian_filter(x,6))[::2,::2].ravel()
            X=np.stack([vect(i) for i in ids])
            X-=X.mean(axis=0)
            X/=np.linalg.norm(X,axis=1)[:,None]+.01
            sim=X@X[np.where(ids==ref)[0][0]]
            record["template"]=t[ref]
            pk=find_peaks(sim,prominence=j.get("prominence",.18))[0]
            skip=set(meta['near'])
            for p in sorted(pk,key=lambda k:-sim[k]):
                i=int(ids[p])
                if i in skip or float(sim[p])<j.get("min_sim",.23) or abs(t[i]-t[ref])<=.07:
                    continue
                if any(abs(t[i]-v["time"])<j.get('spacing',.20) for v in record['candidates']):
                    continue
                record["candidates"].append(dict(time=t[i],frame=i,similarity=round(float(sim[p]),4)))
            record['candidates'].sort(key=lambda x:x["time"])
            positions.extend(v['frame'] for v in record['candidates'])
        positions=sorted(set(positions))
        record['frames']=[[i,t[i]] for i in positions]
        for offset in range(0,len(positions),18):
            part=positions[offset:offset+18]
            cols=min(6,len(part))
            canvas=Image.new('RGB',(cols*210,((len(part)+cols-1)//cols)*285),'#132b37')
            draw=ImageDraw.Draw(canvas)
            for m,i in enumerate(part):
                im=crop(i)
                scale=min(206/im.width,255/im.height)
                im=im.resize((max(1,int(im.width*scale)),max(1,int(im.height*scale))))
                x,y=m%cols*210,m//cols*285
                canvas.paste(im,(x+(210-im.width)//2,y+(255-im.height)//2))
                draw.text((x+6,y+258),f"{t[i]:.4f} s  /  #{i}",fill="white",font=ImageFont.load_default(size=15))
            canvas.save(out/f"job{num:03d}-{offset//18+1}.jpg",quality=94)
        result.append(record)
    save(out/"candidates.json",result)

if __name__=="__main__":
    run(sys.argv[1],read(sys.argv[2]),sys.argv[3])

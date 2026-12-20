"""Score a timestamped BODYCOMBAT observation ledger, never video pixels."""
import sys, json, math, statistics, itertools, re

DIMS = "技术 动力链 控制 节奏 协调 爆发 表现力 经济性".split()
WEIGHTS = [20,20,15,15,10,10,5,5]

def require(test, msg):
    if not test:
        raise ValueError(msg)

def number(x):
    return type(x) in (int, float) and math.isfinite(x)

def check(data):
    ids, segments = data["people"], data["segments"]
    require(isinstance(ids, list) and ids and all(isinstance(p,str) and p.strip() for p in ids)
            and len(set(ids)) == len(ids), "人物用非空且不重复的字符串数组")
    require(isinstance(segments,dict) and segments, "片段为空")
    seen = {}
    for key, (src, start, end, move) in segments.items():
        require(key and src and move and number(start) and number(end) and 0<=start<end, key+" 片段无效")
        for a,b in seen.setdefault(src,[]):
            require(end<=a or start>=b, key+" 与同源片段重叠，先合并或去重")
        seen[src].append((start,end))
    obs = {}
    for rec in data["rows"]:
        person,seg,cells,notes = rec
        k = (person,seg)
        require(person in ids and seg in segments and k not in obs, f"重复或未指定的记录 {k}")
        require(isinstance(cells,list) and len(cells)==8, f"{k} 需要八项")
        row = []
        for i,cell in enumerate(cells):
            tag = f"{k} {DIMS[i]}"
            require(isinstance(cell,str) and re.fullmatch(r"([1-5][DI]|U)@[^\s@]+",cell),tag+" 分值或证据码错误")
            grade,key = cell.split("@")
            require(key in notes,tag+" 缺证据")
            a,b,direct,infer = notes[key]
            _,start,end,_ = segments[seg]
            require(number(a) and number(b) and start<=a<=b<end,tag+" 证据时间越界")
            require(isinstance(direct,str) and direct.strip() and isinstance(infer,str),tag+" 缺观察或未知原因")
            if grade.endswith("I"):
                require(infer.strip(),tag+" 缺推断依据")
            row.append(None if grade=="U" else int(grade[0]))
        obs[k]=row
    require(set(obs)==set(itertools.product(ids,segments)), "每人每段都要有记录，无法确认时用 U 并说明原因")
    return ids, list(segments), obs

def evaluate(data):
    ids, keys, obs = check(data)
    weights=data.get("weights",WEIGHTS)
    require(len(weights)==8 and all(number(x) and x>=0 for x in weights)
            and abs(sum(weights)-100)<1e-7, "权重为八个非负数，合计100")
    def summary(group, segments):
        usable=[[s for s in segments if all(obs[p,s][i] is not None for p in group)] for i in range(8)]
        active=sum(w for w,sub in zip(weights,usable) if sub)
        out={}
        for p in group:
            av=[statistics.mean(obs[p,s][i] for s in sub) if sub else None for i,sub in enumerate(usable)]
            pct=20*sum(w*(v or 0) for w,v in zip(weights,av))/active if active else None
            # Biggest feasible change to one observed grade by a single step.
            steps=[(20*w/active/len(sub),obs[p,s][i]) for i,(w,sub) in enumerate(zip(weights,usable))
                   for s in sub] if active else []
            out[p]=dict(means=av,total=pct if active>=100-1e-7 else None,
                        partial=pct if active<100-1e-7 else None,
                        one_step_down=max((v for v,g in steps if g>1),default=0),
                        one_step_up=max((v for v,g in steps if g<5),default=0))
        return dict(valid_segments=usable,weight_covered=active,results=out)
    report=dict(dimensions=DIMS,weights=weights,individual={p:summary([p],keys) for p in ids})
    if len(ids)>1:
        base=summary(ids,keys)
        report["matched"]=base
        report["leave_one_out"]={}
        if len(keys)>1:
            for s in keys:
                sub=summary(ids,[k for k in keys if k!=s])
                report["leave_one_out"][s]={p:r["total"] for p,r in sub["results"].items()}
        pairs=[]
        for a,b in itertools.combinations(ids,2):
            x,y=base["results"][a],base["results"][b]
            if x["total"] is None:
                continue
            if x["total"]<y["total"]:
                a,b,x,y=b,a,y,x
            margin=x["total"]-y["total"]
            terms=[None if u is None else (u-v)*w/5 for u,v,w in zip(x["means"],y["means"],weights)]
            flips=[k for k,t in report["leave_one_out"].items()
                   if t[a] is not None and t[a]<=t[b]+1e-8]
            pairs.append(dict(order=[a,b],gap=margin,contributions=terms,
                              sensitive=margin<=x["one_step_down"]+y["one_step_up"]+1e-8 or bool(flips),
                              leave_out_tie_or_flip=flips))
        report["pairs"]=pairs
    return report

if __name__=="__main__":
    with open(sys.argv[1],encoding="utf-8") as f:
        print(json.dumps(evaluate(json.load(f)), ensure_ascii=False,indent=2,allow_nan=False))

"""Compare alternative assumptions on a shared evidence base. Scores remain immutable."""
import sys,json,collections,itertools
from score import evaluate,check

def cases(data):
    ids,keys,obs=check(data)
    base=evaluate(data)
    w=base['weights']
    groups=data.get('families',{})
    family={k:groups.get(k,data['segments'][k][3]) for k in keys}
    counts=collections.Counter(family.values())
    weights=[('基准',w,[1]*len(keys)),
             ('按片长',w,[data['segments'][k][2]-data['segments'][k][1] for k in keys]),
             ('同类合并',w,[1/counts[family[k]] for k in keys])]
    for title,i,j in [('去节奏',3,None),('动力链增5',3,1),('节奏增5',1,3)]:
        v=w.copy()
        if j is None:
            v[i]=0
        elif v[i]>=5:
            v[i]-=5
            v[j]+=5
        else:
            continue
        if sum(v):
            weights.append((title,v,[1]*len(keys)))
    if len(keys)>1:
        for k in keys:
            weights.append(('去片段 '+k,w,[int(t!=k) for t in keys]))
        if len(counts)>1:
            for f,n in counts.items():
                if n>1:
                    weights.append(('去类别 '+f,w,[int(family[t]!=f) for t in keys]))
    shared=base.get("matched",base['individual'][ids[0]])['valid_segments']
    report=[]
    for name,v,sw in weights:
        factors=[[wi if k in valid else 0 for wi,k in zip(sw,keys)] for valid in shared]
        if name=='同类合并':
            for i,valid in enumerate(shared):
                freq=collections.Counter(family[t] for t in valid)
                factors[i]=[1/freq[family[k]] if k in valid else 0 for k in keys]
        scores={}
        for p in ids:
            means=[]
            for i,f in enumerate(factors):
                means.append(sum(a*(obs[p,k][i] or 0) for a,k in zip(f,keys))/sum(f) if sum(f) else None)
            scores[p]=None if any(m is None and a for m,a in zip(means,v)) else sum((m or 0)*a for m,a in zip(means,v))*20/sum(v)
        report.append(dict(name=name,weights=v,factors=factors,scores=scores))
    for item in report:
        item['changes']=[]
        for a,b in itertools.combinations(ids,2):
            def order(t):
                x,y=t['scores'][a],t['scores'][b]
                return None if x is None or y is None else 0 if abs(x-y)<1e-8 else 1 if x>y else -1
            u,z=order(report[0]),order(item)
            if u is not None and z is not None and u!=z:
                item['changes'].append([a,b])
    return report

if __name__=='__main__':
    with open(sys.argv[1],encoding='utf8') as f:
        print(json.dumps(cases(json.load(f)),ensure_ascii=False,indent=1))

"""Generate audit workbook, evaluation and contact sheets from reviewed evidence."""
import io,sys,collections,html
from pathlib import Path
from score import evaluate,check,DIMS
from prepare import read,save,frame,boxok
from scenarios import cases
from locate import near

def workbook(dest,d,report,tests,idx,candidates,audit):
    import xlsxwriter
    from xlsxwriter.utility import xl_col_to_name as col
    book=xlsxwriter.Workbook(str(dest),{'strings_to_formulas':False,'strings_to_urls':False})
    ids,segs,obs=check(d)
    rev=d['review']
    def fmt(bg,fg='#123949',**kw):
        return book.add_format(dict(font_name='Microsoft YaHei',font_size=10,bg_color=bg,
            font_color=fg,valign='vcenter',text_wrap=True,**kw))
    head=fmt('#086A65','#FFFFFF',bold=True)
    body=fmt('#F2F7F6')
    num=fmt('#E2F1EE',num_format='0.00')
    edit=fmt('#FFF0D8',align='center')
    def tab(name,names,widths):
        ws=book.add_worksheet(name)
        ws.freeze_panes(1,2)
        ws.hide_gridlines(2)
        ws.set_default_row(32)
        ws.write_row(0,0,names,head)
        for j,v in enumerate(widths):
            ws.set_column(j,j,v)
        return ws
    overview=tab('总览',['人物','个人总分','共同样本' if len(ids)>1 else '基准','有效权重%']+DIMS,[14]*12)
    grades=tab('逐段评分',['人物','片段']+DIMS+['证据码','动作'],[14,12]+[12]*8+[54,27])
    sensitivity=tab('敏感性',['算法','样本']+ids,[24,20]+[14]*len(ids))
    detail=tab('证据',['人物','片段','键','起秒','止秒','直接观察或未知原因','推断与依据','反例或替代解释'],[11,12,12,13,13,57,52,45])
    manual=tab('人工选帧',['人物','片段','原片秒','复核记录'],[12,12,16,85])
    auto=tab('候选',['人物','片段','原片秒','相似度','模板秒','定位区域','用途'],[12,12,16,13,14,33,26])
    calc=tab('情景计算',['算法','人物']+DIMS+['总分','维度权重'],[21,13]+[13]*9+[38])
    method=tab('口径',['项目','说明'],[27,105])
    method.set_default_row(50)
    raw={(p,k):(scores,notes) for p,k,scores,notes in d['rows']}
    for n,(p,k) in enumerate((p,k) for p in ids for k in segs):
        row=n+1
        cells,notes=raw[p,k]
        grades.write_row(row,0,[p,k],body)
        grades.write_row(row,10,['  '.join(cells),d['segments'][k][3]],body)
        for j,x in enumerate(obs[p,k]):
            if x is not None:
                grades.write(row,j+2,x,edit)
                grades.data_validation(row,j+2,row,j+2,{'validate':'integer','criteria':'between','minimum':1,'maximum':5,'ignore_blank':False})
            else:
                grades.write(row,j+2,'U',body)
        for key,(a,b,z,v) in notes.items():
            pos=detail.dim_rowmax+1
            detail.write_row(pos,0,[p,k,key,a,b,z,v,rev.get("checks",{}).get(p,{}).get(k,'未记录')],body)
            detail.set_row(pos,min(400,32+16*max(len(z)//21,len(v)//20,len(str(rev.get('checks',{}).get(p,{}).get(k,'')))//18)))
    grades.autofilter(0,0,len(raw),11)
    detail.autofilter(0,0,detail.dim_rowmax,7)
    for j,e in enumerate(rev.get("selected",[]),1):
        manual.write_row(j,0,e,body)
        manual.set_row(j,60)
    for job in candidates:
        for event in job["candidates"]:
            auto.write_row(auto.dim_rowmax+1,0,[job["person"],job["segment"],event["time"],event["similarity"],job['template'],str(job['box']),'仅用于定位'],body)
    def formula(ws,y,x,expr,val):
        if val is None:
            ws.write(y,x,'—',body)
        else:
            ws.write_formula(y,x,'='+expr,num,val)
    def mean_expr(person,i,f):
        # Fixed set of admissible cells. Only numerical grades are editable.
        start=2+ids.index(person)*len(segs)
        c=col(2+i)
        area=f"'逐段评分'!{c}{start}:{c}{start+len(segs)-1}"
        values='{'+ ';'.join(format(v,'.12g') for v in f)+'}'
        return f'SUMPRODUCT({area},{values})/{sum(f):.14g}'
    for n,p in enumerate(ids,1):
        r=report['individual'][p]
        v=r['results'][p]
        overview.write(n,0,p,body)
        overview.write(n,3,r['weight_covered'],body)
        for i,valid in enumerate(r['valid_segments']):
            if valid:
                formula(overview,n,i+4,mean_expr(p,i,[int(s in valid) for s in segs]),v['means'][i])
            else:
                overview.write(n,i+4,'—',body)
        formula(overview,n,1,'+'.join(f'{col(4+i)}{n+1}*{w}/5' for i,w in enumerate(report['weights']) if w),v['total'])
        formula(overview,n,2,f"'敏感性'!{col(n+1)}2",tests[0]['scores'][p])
    for a,t in enumerate(tests,1):
        sensitivity.write_row(a,0,[t['name'],'共同有效' if len(ids)>1 else '个人有效'],body)
        for pi,p in enumerate(ids):
            y=(a-1)*len(ids)+pi+1
            calc.write_row(y,0,[t['name'],p],body)
            for i,f in enumerate(t['factors']):
                x=sum(v*(obs[p,k][i] or 0) for v,k in zip(f,segs))/sum(f) if sum(f) else None
                formula(calc,y,i+2,mean_expr(p,i,f),x)
            w=t['weights']
            e='+'.join(f'{col(2+i)}{y+1}*{v}' for i,v in enumerate(w) if v)
            formula(calc,y,10,f'({e})*20/{sum(w)}',t['scores'][p])
            calc.write(y,11,str(w),body)
            formula(sensitivity,a,pi+2,f"'情景计算'!K{y+1}",t['scores'][p])
    lines=[['评分版本',rev['status']],['复核方法','只改逐段评分中浅黄的 1–5 分，Excel 将重算总览和敏感性。U 不计入均值。修改证据、权重或有效范围需重建底表。PDF 和观察记录为生成时快照。'],
           ['规则','逐维度先求有效片段均分，再加权。D 直接观察、I 推断等权。正权重项目缺整列时无总分。共同样本按维度取交集。'],
           ['敏感性','同类合并时每类等权、类内有效段等权。去节奏后重新归一。加 5 个百分点时在节奏与动力链间调配。'],
           ['权重',str(report['weights'])],['执行情况',audit]]
    for k in segs:
        m=idx.get(k)
        lines.append([k,str(d['segments'][k])+' / '+d.get('families',{}).get(k,d['segments'][k][3])+' / '+rev.get('music',{}).get(k,'未记录')])
        if m:
            lines.append([k+' 解码',f"{len(m['pts'])} 帧，近重复 {len(m['near'])} 帧，最大有效帧间隔 {m['max_gap']} 秒。音频 {m['audio']['status']}"])
    for i,r in enumerate(lines,1):
        method.write_row(i,0,r,body)
        method.set_row(i,min(400,36+16*(len(r[1])//45)))
    book.close()

def label(v):
    return '—' if v is None else f'{v:.2f}'

def line(text):
    return '<p>'+html.escape(str(text)).replace('\n','<br>')+'</p>'

def table(rows):
    return '<table>'+''.join('<tr>'+''.join(f'<{tag}>'+html.escape(str(v))+f'</{tag}>' for v in r)+'</tr>' for i,r in enumerate(rows) for tag in ['th' if i==0 else 'td'])+'</table>'

class Paper:
    def __init__(self):
        import fitz
        self.doc=fitz.open()
    def page(self,title,html_text,bottom=778):
        p=self.doc.new_page(width=600,height=840)
        p.draw_line((38,30),(562,30),color=(.03,.42,.39),width=3)
        p.insert_text((38,51),'BODYCOMBAT     /     VIDEO REVIEW',fontsize=10,color=(0,.4,.4))
        p.insert_text((525,809),f'{len(self.doc):02}',fontsize=10,color=(0,.4,.4))
        css='body{font-family:sans-serif;line-height:1.55;color:#18353d;font-size:11.4pt}h1{font-size:20pt;color:#0a4b50;margin:0 0 12pt}p{margin:5pt 0 9pt}table{border-collapse:collapse;width:100%;font-size:10pt}td,th{padding:5pt;border-bottom:1px solid #abcccc;text-align:center}th{background:#d8eeeb;color:#145954}'
        left,scale=p.insert_htmlbox((38,70,562,bottom),'<h1>'+html.escape(title)+'</h1>'+html_text,css=css,scale_low=.78)
        if left<0:
            raise ValueError('本页过长，请拆分文字或图组 '+title)
        return p
    def save(self,path):
        self.doc.subset_fonts(fallback=True)
        self.doc.save(str(path),garbage=4,deflate=True)

def render(dest,d,root,index,candidates):
    dest=Path(dest)
    dest.mkdir(parents=True,exist_ok=False)
    ids,segs,obs=check(d)
    report=evaluate(d)
    tests=cases(d)
    rev=d['review']
    for k,m in index.items():
        if m['segment']!=d['segments'][k]:
            raise ValueError('视频与评分窗口不一致 '+k)
    for job in candidates:
        if job['person'] not in ids or job['segment'] not in segs:
            raise ValueError('候选超出人物或片段范围')
    for person,seg,t,note in rev.get('selected',[]):
        if person not in ids or not d['segments'][seg][1]<=t<d['segments'][seg][2]:
            raise ValueError('人工选帧超界')
    if set(index)-set(segs):
        raise ValueError("解码清单含额外片段")
    missing=[]
    if set(segs)-set(index):
        missing.append('缺少部分或全部解码记录')
    if any(not rev.get('inspected',{}).get(k) for k in segs):
        missing.append('实看时间未完整登记')
    if any(not rev.get('music',{}).get(k) for k in segs):
        missing.append('音轨结论未完整登记')
    if any(not rev.get('checks',{}).get(p,{}).get(k) for p in ids for k in segs):
        missing.append('替代解释或反例搜索未完整登记')
    if not rev.get('selected'):
        missing.append('无人工选帧记录')
    if set(ids)-{x['person'] for x in rev.get('plates',[])}:
        missing.append('图册未覆盖全部指定人物')
    if missing:
        rev['pending']=list(dict.fromkeys(rev['pending']+missing))
        if '精细' in rev['status'] and '部分完成' not in rev['status']:
            rev['status']='精细版部分完成 / '+rev['status']
    counts=collections.Counter(v.split('@')[0][-1] for _,_,cells,_ in d['rows'] for v in cells)
    audit=f"指定 {len(ids)} 人、{len(segs)} 段。已解码 {len(index)} 段、{sum(len(m['pts']) for m in index.values())} 帧，近重复 {sum(len(m['near']) for m in index.values())} 帧。"
    for k,times in rev.get('inspected',{}).items():
        if not all(d['segments'][k][1]<=a<d['segments'][k][2] for a in times):
            raise ValueError('实看时间超界')
    audit+=f"登记实看 {sum(len(set(t)) for t in rev.get('inspected',{}).values())} 个时间点，自动候选 {sum(len(c['candidates']) for c in candidates)} 个。解码和候选均不等于人工复核。"
    audit+=f"评分 {len(d['rows'])} 行，直接观察 D {counts['D']} 格、合理推断 I {counts['I']} 格、未知 U {counts['U']} 格。"
    if not rev.get('inspected'):
        audit=audit.replace('登记实看 0 个时间点','实看时间点未统计')
    audit+='人工选帧 '+str(len(rev.get('selected',[])))+' 条。'
    audit+='已执行／'+'、'.join(rev['done'])+'。未执行或限制／'+('、'.join(rev['pending']) or '无已知缺项')+'。'
    save(dest/'audit.json',dict(audit=audit,scores=report,scenarios=tests))
    workbook(dest/'评分底表.xlsx',d,report,tests,index,candidates,audit)
    pdf=Paper()
    for j in range(0,len(ids),10):
        rows=[['编号','个人总分','共同样本' if len(ids)>1 else '有效权重','个人有效段数范围']]
        for p in ids[j:j+10]:
            r=report['individual'][p]
            n=list(map(len,r['valid_segments']))
            rows.append([p,label(r['results'][p]['total']),label(tests[0]['scores'][p]) if len(ids)>1 else str(r['weight_covered'])+'%',f'{min(n)}–{max(n)}'])
        pdf.page('个人技术分析' if len(ids)==1 else '指定人物综合评价',line(rev['status'])+line(rev['summary'])+table(rows)+line('自定义观察量表。D 与 I 同权，U 不计分。正权重项目整列缺失时总分留空。仅评价给定片段。')+line(audit))
    for p in ids:
        v=report['individual'][p]['results'][p]
        extra='' if v['partial'] is None else line(f"仅覆盖 {report['individual'][p]['weight_covered']}% 权重。已评项目折算 {label(v['partial'])} 分，不作八项总分。")
        pdf.page(p+'  /  技术特点与建议',extra+table([['项目','权重','均分 / 5']]+[[name,str(w)+'%',label(m)] for name,w,m in zip(DIMS,report['weights'],v['means'])])+line(rev['profiles'][p]))
        step=1 if max(len(str(n)) for pp,_,_,n in d['rows'] if pp==p)>230 else 2
        for j in range(0,len(segs),step):
            txt=''
            for k in segs[j:j+step]:
                _,_,cells,notes=next(r for r in d['rows'] if r[0]==p and r[1]==k)
                txt+=line(k+'  '+d['segments'][k][3]+'  /  '+'  '.join(n+c.split('@')[0] for n,c in zip(DIMS,cells)))
                for key,(a,b,z,v) in notes.items():
                    txt+=line(f'{a:.3f}–{b:.3f} 秒  '+z+('  推断／'+v if v else ''))
                txt+=line('复核／'+rev.get('checks',{}).get(p,{}).get(k,'未登记其他解释'))
            pdf.page(p+'  /  分动作依据',txt)
    for j in range(0,len(segs),7):
        txt=''
        for k in segs[j:j+7]:
            src,a,b,m=d['segments'][k]
            txt+=line(f'{k}   {src}   {a}–{b} 秒   {m}')+line(rev.get('music',{}).get(k,'没有登记音轨判断。'))
        pdf.page('范围与音乐落点',txt)
    for i in range(0,len(ids),6):
        group=ids[i:i+6]
        for j in range(0,len(tests),12):
            rows=[['计算方式']+group]+[[t['name']]+[label(t['scores'][p]) for p in group] for t in tests[j:j+12]]
            pdf.page('复算与敏感性',table(rows)+line(rev.get('sensitivity','情景只改变算法或片段组合。见评分底表。')))
    pdf.save(dest/'技术评估.pdf')
    if rev.get('plates'):
        gallery=Paper()
        for plate in rev['plates']:
            k=plate['segment']
            person=plate['person']
            if sorted(set(plate['times']))!=plate['times'] or len(set(near(index[k],t) for t in plate['times']))!=len(plate['times']):
                raise ValueError('图组时间需按升序且不重复映射到同一帧')
            if person not in ids or k not in index or not 1<=len(plate['times'])<=12:
                raise ValueError('请核对图组人物、窗口或画面数量')
            meta=index[k]
            page=gallery.page(person+'  /  '+plate['title'],line(k+'  '+plate['note'])+line('按原片秒数定位，逐行从左向右。'),196)
            n=len(plate['times'])
            cols=min(3,n)
            w,h=524/cols,572/((n+cols-1)//cols)
            from PIL import Image
            for i,t in enumerate(plate['times']):
                f=near(meta,t)
                box=plate['boxes'][i] if 'boxes' in plate else plate['box']
                x,y=38+i%cols*w,202+i//cols*h
                with Image.open(frame(root,meta,f)) as im:
                    buf=io.BytesIO()
                    im.crop(boxok(box,im.size)).save(buf,'PNG')
                page.insert_image((x+2,y,x+w-2,y+h-20),stream=buf.getvalue())
                page.insert_text((x+w/2-21,y+h-7),f"{meta['pts'][f]:.3f} s",fontsize=9)
                if 'markers' in plate:
                    u=plate['markers'][i]
                    if not 0<=u<=1:
                        raise ValueError('图标位置不合法')
                    width=min(w-4,(h-20)*(box[2]-box[0])/(box[3]-box[1]))
                    px=x+w/2+(u-.5)*width
                    page.draw_polyline([(px-4,y),(px+4,y),(px,y+7),(px-4,y)],color=None,fill=(.85,.32,.12))
        gallery.save(dest/'关键画面.pdf')

if __name__=="__main__":
    data,folder,jobs,out=sys.argv[1:]
    render(out,read(data),folder,{} if folder=='-' else read(Path(folder)/'index.json'),[] if jobs=='-' else read(jobs))

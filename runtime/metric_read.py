"""Read named counters or state labels locally, without guessing missing columns."""
import json
from pathlib import Path
import re
import tempfile
import unicodedata
import live_media as lm
import evidence_check as check


def compact(v):
    return ''.join(unicodedata.normalize('NFKC',v).casefold().split())


def parse(items,columns):
    # A missing column must never shift its neighbour into the requested slot.
    fields=[]
    for item in sorted(items,key=lambda x:x['x']):
        s=compact(item['text'])
        if s=='/':continue
        if not re.fullmatch(r'[0-9]{1,9}(?:/[0-9]{1,9})*',s):return None
        fields.extend(map(int,s.split('/')))
    return fields if len(fields)==columns else None


def read_samples(path,lo,hi,box,mode):
    x,y,w,h=box
    # Same letterboxing as the evidence grid; preserve small UI digits.
    with tempfile.TemporaryDirectory() as temp:
        td=Path(temp)
        vf=(f'fps={5/(hi-lo):.10f},scale=iw*sar:ih,setsar=1,'
            f'pad=ceil(max(iw\\,ih*{mode})/2)*2:ceil(max(ih\\,iw/({mode}))/2)*2:(ow-iw)/2:(oh-ih)/2,'
            f'crop=iw*{w}/100:ih*{h}/100:iw*{x}/100:ih*{y}/100,'
            'scale=960:540:force_original_aspect_ratio=decrease:force_divisible_by=2')
        lm.ff('-threads',2,'-ss',lo,*lm.RESTRICT,'-i',path,'-an','-vf',vf,'-frames:v',5,'-q:v',1,td/'%04d.jpg')
        if len(list(td.glob('*.jpg')))!=5:raise ValueError('复核帧数不足')
        # Second pass enhances red/orange text on dark dashboards.
        for i in range(1,6):
            lm.ff('-i',td/f'{i:04d}.jpg','-vf','format=rgb24,colorchannelmixer=rr=1:gr=1:gg=0:br=1:bb=0',
                  '-frames:v',1,'-q:v',1,td/f'{i+5:04d}.jpg')
        lines=lm.cmd([lm.ROOT/'runtime/screen_ocr.exe'],cwd=td,timeout=35)
        groups=[[] for _ in range(10)]
        for line in lines.decode('utf-8-sig').splitlines():
            if line.strip():
                item=json.loads(line)
                groups[item['i']-1].append(item)
        proof=lm.ff('-i',td/'%04d.jpg','-vf','scale=360:180:force_original_aspect_ratio=decrease,pad=360:180:(ow-iw)/2:(oh-ih)/2,tile=5x1',
                    '-frames:v',1,'-q:v',2,'-f','image2pipe','-c:v','mjpeg','pipe:1')
        return groups,proof


def evaluate(groups,spec):
    name=spec['name'].strip()
    kind=spec['expect']
    if not 1<=len(name)<=48:raise ValueError('指标名称无效')
    result=dict(name=name,expect=kind,verified=False)
    if kind=='text':
        a,b=[compact(spec.get(k,'')) for k in ('from_text','to_text')]
        if not a or not b or a in b or b in a:raise ValueError('请给出两个可区分的状态文字')
        labels=[]
        for left,right in zip(groups[:5],groups[5:]):
            content='|'.join(compact(x['text']) for x in left+right)
            labels.append(a if a in content and b not in content else b if b in content and a not in content else None)
        seen=[x for x in labels if x]
        result.update(samples=labels,verified=seen.count(a)>=2 and seen.count(b)>=2 and seen==[a]*seen.count(a)+[b]*seen.count(b))
        return result
    col=spec.get('column',1)
    total=spec.get('columns',1)
    if not 1<=col<=total<=5:raise ValueError('指标列编号需在 1 至总列数之间，最多五列')
    values=[]
    for a,b in zip(groups[:5],groups[5:]):
        options={v[col-1] for g in (a,b) if (v:=parse(g,total)) is not None}
        values.append(next(iter(options)) if len(options)==1 else None)
    valid=[v for v in values if v is not None]
    result.update(samples=values,column=col,columns=total)
    if len(valid)<4 or values[0] is None or values[-1] is None:return result
    delta=valid[-1]-valid[0]
    trend=('up' if delta>0 and valid==sorted(valid) else 'down' if delta<0 and valid==sorted(valid,reverse=True)
           else 'flat' if len(set(valid))==1 else 'mixed')
    result.update(delta=delta,trend=trend,verified=trend==kind)
    return result


def verify(p,plan,nodes,rows,reasons):
    facts={row['id']:row for row in rows}
    cache=plan.setdefault('readings',{})
    checks={}
    if sum('metric' in row for row in rows)>8:raise ValueError('一次最多核对 8 个重点区域')
    for x in nodes[:]:
        if x['view'] not in ('operation','change'):continue
        k=x['id']
        row=facts[k]
        spec=row.get('metric')
        if not spec:
            if re.search('计数|数量增长|数值|数字增加|数字减少|counter|count increases',x['seen']+x['after'],re.I):
                reasons[k]='涉及数字变化，请提供 metric 与 box'
                nodes.remove(x)
            continue
        if 'box' not in row:
            nodes.remove(x)
            reasons[k]='缺少指标区域 box'
            continue
        box=check.region(row)
        key=(k,tuple(box))
        path=lm.verified(p.pool[x['source']])
        if key not in cache:
            w,h,_=plan['visual'][k]
            try:cache[key]=read_samples(path,x['lo']/30,x['hi']/30,box,f'{w}/{h}')
            except (ValueError,OSError,RuntimeError,KeyError,IndexError) as exc:
                nodes.remove(x)
                reasons[k]='本地 OCR 失败，需复核 '+str(exc)[:90]
                continue
        groups,proof=cache[key]
        test=evaluate(groups,spec)
        test['source_times_s']=[round((x['lo']+(x['hi']-x['lo'])*(i+.5)/5)/30,3) for i in range(5)]
        sheet=p.folder/('metric-'+lm.digest([plan['plan'],k,box])[:16]+'.jpg')
        if not sheet.exists():sheet.write_bytes(proof)
        test['evidence']=str(sheet)
        test['box']=box
        checks[k]=test
        if not test['verified']:
            nodes.remove(x)
            reasons[k]='读数不足、冲突或与声明不符'
        else:
            x['measurement']=test
    return checks

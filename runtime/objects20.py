"""Source-grounded visual relations. Imported in the image worker, never in the MCP host."""
from pathlib import Path
from itertools import combinations
import hashlib, math
import cv2 as cv
import numpy as np

FULL=[0,0,1,1]

def rect(box):
    if not isinstance(box,list) or len(box)!=4 or not all(type(v) in (float,int) and math.isfinite(v) for v in box):
        raise ValueError('对象范围需要四个有限数值')
    x,y,w,h=box
    if not (0<=x<x+w<=1 and 0<=y<y+h<=1 and min(w,h)>=.01):
        raise ValueError('对象取景越界')
    return box

def catalog(cfg):
    items=cfg.get('objects20',[])
    if not isinstance(items,list) or len(items)>96:raise ValueError('对象登记表格式错误')
    found={}
    hashes={}
    for row in items:
        required=('id','source','subject','aspect','role','seen','digest','privacy')
        if not isinstance(row,dict) or not all(isinstance(row.get(k),str) and row[k].strip() for k in required):
            raise ValueError('对象需登记身份、来源、关系、可见事实和隐私状态')
        if set(row)-set(required)-{'rect','label','context','quote','outcome','origin','source_ms','visible','occluded','chain20'}:
            raise ValueError('未知对象属性')
        key=row['source']
        if key not in cfg['files'] or not key.startswith('P') or row['id'] in found:
            raise ValueError('图片来源缺失或对象编号冲突')
        if key not in hashes:hashes[key]=hashlib.sha256(Path(cfg['files'][key]).read_bytes()).hexdigest()
        if row['digest']!=hashes[key]:raise ValueError('源图已变，请重新核对对象')
        if row['role'] not in ('before','step','after','peer','member','detail','context'):
            raise ValueError('未知对象状态')
        if ('origin' in row or 'source_ms' in row) and not (isinstance(row.get('origin'),str) and row['origin'] and type(row.get('source_ms')) is int and row['source_ms']>=0):
            raise ValueError('来源和采集时间需要成对填写')
        if 'chain20' in row and (row['role'] not in ('before','step','after') or not isinstance(row['chain20'],str) or not row['chain20'].strip()):
            raise ValueError('跨镜过程需要有效编号及原始、步骤或结果状态')
        for field in ('context','label','quote'):
            if row.get(field) is not None and (not isinstance(row[field],str) or not row[field].strip()):
                raise ValueError('对象的上下文、标签或原话无效')
        if 'outcome' in row and (row['role']!='after' or row['outcome'] not in ('success','failure','unknown')):
            raise ValueError('结果状态只能登记在可见终态上')
        found[row['id']]={**row,'rect':rect(row.get('rect',FULL))}
    identities={}
    for row in found.values():
        if row['role'] not in ('before','step','after'):continue
        scope=(row['digest'],tuple(row['rect']),row['aspect'])
        desc=(row['role'],row['subject'],row.get('outcome','unknown'))
        if identities.setdefault(scope,desc)!=desc:raise ValueError('同一画面重复登记为冲突状态')
    return found

def related(cfg,e,refs):
    table=catalog(cfg)
    items=[]
    for ref in refs:
        item=table.get(ref.get('object_id'))
        if item is None:
            raise ValueError('缺少独立对象记录，不能推断来源和先后')
        if item['role']=='context' and e.get('intent')=='return' and len(refs)!=1:
            raise ValueError('返回应使用一个真实来源')
        if item['privacy']!='clear' or item.get('visible') is not True or item.get('occluded',False) is not False:
            raise ValueError('对象不可见、被遮挡或隐私未核准')
        if (ref['source'],ref.get('rect',FULL))!=(item['source'],item['rect']):
            raise ValueError('对象与原图或授权取景不符')
        items.append(item)
    roles=[r['role'] for r in items]
    import narrative20
    claim=narrative20.outcome(''.join(s[2] for s in e.get('lines',[])))
    if claim and (
         roles[-1]!='after' or items[-1].get('outcome')!=claim or claim=='ambiguous'):
        raise ValueError('口播与可见终态冲突或缺失，禁止用未核实画面说明成败')
    for row in items:
        if row['role']=='after':
            report=narrative20.outcome(row['seen'])
            if report in ('success','failure') and row.get('outcome','unknown') not in ('unknown',report):
                raise ValueError('终态登记与可见事实自相矛盾')
    if len(items)==1:
        if e.get('intent')=='contrast' or (e.get('intent')=='result' and roles[0]!='after'):
            raise ValueError('单个状态不足以证明所述差异或结果')
        return 'single',items
    if len({r['id'] for r in items})!=len(items):raise ValueError('不能重复使用同一个对象凑数')
    if len({r['aspect'] for r in items})!=1:raise ValueError('缺少共同维度')
    if roles in (['before','after'],['before','step','after']):
        if len({r['subject'] for r in items})!=1:raise ValueError('过程与结果不是同一对象')
        if len({r['digest'] for r in items})!=len(items):
            raise ValueError('同一张图片的局部不能证明时间变化，请改用并列区域对照')
        if len({''.join(row['seen'].lower().split()) for row in items})!=len(items):
            raise ValueError('无法分辨各状态的可见依据')
        stamps=[(r.get('origin'),r.get('source_ms')) for r in items]
        for (origin,a),(other,b) in combinations(stamps,2):
            if origin and origin==other and a>=b:raise ValueError('时间证据冲突')
        relation='sequence' if len(items)==3 else 'change'
    elif roles==['peer','peer']:
        if e.get('intent')=='result':raise ValueError('并列对象不能证明变化结果')
        relation='peers'
    elif set(roles)=={'member'} and len(items)>=3:
        if len({r.get('context') for r in items})!=1 or not items[0].get('context'):
            raise ValueError('多对象缺少共同上下文')
        if e.get('intent') not in ('overview','detail','return','introduce','explain','demonstrate'):
            raise ValueError('对象集合不可充当前后或结果')
        relation='set'
    else:raise ValueError('缺少过程状态或先后顺序错误')
    if e.get('heading19'):
        labels=[items[0].get('label'),items[-1].get('label')]
        if relation=='set' or labels!=e['heading19']:
            raise ValueError('标题与已核对的来源标签不符')
    return relation,items

def distinct(images,refs,files):
    signatures=set()
    for src in refs:
        signature=(str(Path(files[src['source']]).resolve()),tuple(src.get('rect',FULL)))
        if signature in signatures:raise ValueError('同源同区域重复')
        signatures.add(signature)
    samples=[cv.resize(im,(96,96),interpolation=cv.INTER_AREA) for im in images]
    for a,b in combinations(samples,2):
        diff=cv.absdiff(a,b)
        if diff.mean()<2.5 and np.percentile(diff,99)<11:
            raise ValueError('内容相同或变化不足以核对，请提供可辨认的证据')

def entry(cfg,e,refs,images,verified):
    distinct(images,refs,cfg['files'])
    relation,items=verified
    if relation in ('change','sequence'):
        import correspond20
        e['_geometry20']=correspond20.compare(items,images)
    e['objects20']=[dict(r,crop_hash=hashlib.sha256(np.ascontiguousarray(im)).hexdigest()) for r,im in zip(items,images)]
    if any(r['role'] in ('before','step','after') for r in items):
        e['_states20']={r['id']:im for r,im in zip(items,images)}
    e['relation20']=relation
    return relation

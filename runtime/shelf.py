"""Offline contact cards. No automatic upload, no raw path in the exported page."""
import json,base64,tempfile,os,uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
import catalog as c

def posters(items,folder):
    folder=Path(folder)/'posters';folder.mkdir(exist_ok=True)
    groups=defaultdict(list)
    for x in items:
        if x.get('protection')=='original':continue
        if not (folder/(x['id']+'.jpg')).exists():groups[x['path']].append(x)
    def job(path):
        seq=sorted(groups[path],key=lambda x:x['start'])
        try:
            if c.hashfile(Path(path))!=seq[0]['sha']:return
            meta=c.probe(Path(path));meta['color']=c.media_color.determine(meta['stream'])
            chain=c.media_color.video_chain(meta)
            if meta['color']['route']=='tone_map' and max(meta['w'],meta['h'])>640:
                chain=('zscale=w=512:h=-2:f=bilinear,' if meta['w']>=meta['h'] else 'zscale=w=-2:h=512:f=bilinear,')+chain
            with tempfile.TemporaryDirectory(dir=folder) as td:
                pattern=Path(td)/'%06d.jpg'
                ticks=[round(x['times'][2]*5) for x in seq]
                expr='+'.join('eq(n,'+str(v)+')' for v in sorted(set(ticks)))
                c.ff(*c.RESTRICT,'-threads',2,'-i',path,'-an','-map','0:'+c.media_color.stream_id(meta),
                     '-filter_threads',1,'-vf',f"fps=5:round=up,select='{expr}',{chain},scale=256:200:force_original_aspect_ratio=decrease,pad=256:200:(ow-iw)/2:(oh-ih)/2:color=0x15191e,setsar=1",
                     '-fps_mode','passthrough','-threads',1,'-q:v',4,pattern)
                files=sorted(Path(td).glob('*.jpg'))
                if len(files)!=len(set(ticks)) or c.hashfile(Path(path))!=seq[0]['sha']:return
                by=dict(zip(sorted(set(ticks)),files))
                for x,t in zip(seq,ticks):
                    tmp=Path(td)/'card.tmp';tmp.write_bytes(by[t].read_bytes());os.replace(tmp,folder/(x['id']+'.jpg'))
        except (OSError,ValueError):return
    with ThreadPoolExecutor(max_workers=2) as ex:list(ex.map(job,groups))
    return folder

def export(name,items,folder):
    path=posters(items,folder)
    cards=[]
    for x in items:
        pic=path/(x['id']+'.jpg')
        tags=x['labels']
        item={k:x[k] for k in ('id','file','protection','category','aspect','quality','technical','memory','duration','start','end','flags','version')}
        item['tags']=[t for t in [tags.get('product'),tags.get('variant'),*tags.get('tags',[]),*tags.get('actions',[])] if t]
        item['verified']=bool(tags.get('verified'))
        item['near']=x.get('duplicate','')
        item['picture']=base64.b64encode(pic.read_bytes()).decode('ascii') if pic.is_file() and x.get('protection')!='original' else ''
        cards.append(item)
    payload=dict(name=name,sources=len({x['sha']for x in items}),cards=cards)
    html=(c.ROOT/'runtime/Shelf.html').read_text('utf8').replace('/*CARDS*/null',c.encode(payload).replace('<',r'\u003c'))
    file=folder/'library.html'
    tmp=folder/(uuid.uuid4().hex+'.tmp');tmp.write_text(html,'utf8');os.replace(tmp,file)
    return dict(snapshot=str(file),posters=sum(bool(x['picture'])for x in cards))

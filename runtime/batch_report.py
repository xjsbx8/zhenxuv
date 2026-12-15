"""Self-contained, local result index, no external scripts or remote dependencies."""
from html import escape as e

def page(report,source,out):
    s=report['summary']
    labels={'review':'需复核','error':'处理失败','corrected':'已纠错','duplicate':'重复','checked':'未触发规则'}
    body=[]
    for r in report['rows']:
        m=r.get('media',{});state=r['state'];flags=r.get('flags',[])
        media=source/r['name']
        href=e(media.as_uri())
        meta=' · '.join([m['aspect'],str(m['w'])+'×'+str(m['h']),str(round(m['fps'],2))+' fps',str(round(m['duration'],2))+' s']) if m else ''
        notes=[]
        if 'duplicate'in r:notes.append('与 '+e(r['duplicate'])+' 文件一致，仅处理一次')
        for flag in flags:
            links=' '.join('<a href="'+href+'#t='+str(a)+','+str(b)+'">'+f'{a:.2f}–{b:.2f}s</a>' for a,b in flag.get('ranges',[]))
            if flag['code']=='gain' and 'correction'in r:continue
            notes.append(e(flag['why'])+' '+links)
        for key in ('error','repair_error'):
            if key in r:notes.append(e(r[key]))
        info='' if m.get('lufs') is None else f"{m['lufs']:.1f} LUFS · {m['peak']:.2f} dBTP"
        link='<a href="'+href+'">原片 ↗</a>'
        if 'correction'in r:
            c=r['correction']
            info+=f"<br><b>→ {c['lufs']:.1f} LUFS · {c['peak']:.2f} dBTP</b>"
            link+=' <a class="fixed" href="'+e(c['file'])+'">修复版 ↗</a>'
            notes.append(f"已调整 {c['gain_db']:.2f} dB，视频包与时间戳一致")
        body.append(f"""<tr data-state="{state}" data-fixed="{int('correction' in r)}"><td><b>{r['id']}</b><br><span class="{state}">{labels[state]}</span></td><td>{e(r['name'])}<small>{meta}</small></td><td>{info}</td><td>{'<br>'.join(notes) or '—'}</td><td>{link}</td></tr>""")
    html="""<!doctype html><html lang="zh-CN"><meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1">
<title>zhenxuv · 批量质检</title><style>
body{max-width:1440px;margin:36px auto;padding:0 3%;font:14px/1.65 system-ui,sans-serif;color:#172a32;background:#f4f7f7}
header{color:#156457;letter-spacing:2px;font-weight:700}h1{font-size:30px;margin:10px 0}p,small{color:#557077}small,a.fixed{display:block}
table{background:white;border-collapse:collapse;width:100%;text-align:left}td,th{padding:14px 12px;border-bottom:1px solid #e1ebea;overflow-wrap:anywhere}
td:nth-child(2){max-width:320px;width:27%}td:first-child,td:last-child,td:nth-child(3){white-space:nowrap}th{background:#163d41;color:white;position:sticky;top:0}
input,select{font:inherit;padding:8px 12px;border:1px solid #b4c8c5;border-radius:6px;margin:0 6px 12px 0}
a,b,.corrected{color:#00725f}a{margin-right:5px;text-underline-offset:3px}.review{color:#a74b00}.error{color:#b12741}
@media(max-width:720px){thead{display:none}td{display:block;padding:5px 10px;border:none}td:nth-child(2){width:auto;max-width:none}tr{display:block;border-bottom:8px solid #f4f7f7}}
</style><header>zhenxuv　/　01　素材技术复核</header>"""
    html+=f"""<h1>{s['input']} 条素材 · {s['decoded']} 条完成解码 · {s['corrected']} 份修复副本</h1>
<p>重复 {s['states'].get('duplicate',0)} 条　需复核 {s['states'].get('review',0)} 条　处理失败 {s['states'].get('error',0)} 条　修复失败 {s['failed_repairs']} 条　参考值 {s['target_lufs']} LUFS</p>"""
    html+="""<p>时间链接可定位原片。未选文字专项的素材不检查重复标题。静帧和近黑片段保留原样。修复版保留视频流，音频为 ALAC，浏览器无法播放时请用本地播放器。结果不含内容、授权和隐私审核。</p>
<select id="filter"><option value="">全部状态</option><option value="review">需复核</option><option value="fixed">有修复副本</option><option value="duplicate">重复</option><option value="error">处理失败</option><option value="checked">未触发规则</option></select>
<input type="search" id="search" placeholder="查找编号、文件名或问题"><span id="count"></span>
<table><thead><tr><th>编号</th><th>素材</th><th>响度与真峰值</th><th>检查记录 / 时间区间</th><th>文件</th></tr></thead><tbody>"""+''.join(body)+"""</tbody></table>
<script>
const q=document.querySelector('#search'),f=document.querySelector('#filter');
function show(){let count=0;for(const row of document.querySelectorAll('tbody tr')){
let match=f.value==='fixed'?row.dataset.fixed==='1':(!f.value||f.value===row.dataset.state);
row.hidden=!(match&&row.textContent.toLowerCase().includes(q.value.toLowerCase()));if(!row.hidden)count++}
document.querySelector('#count').textContent=count+' 条'}
q.oninput=f.onchange=show;show()
</script></html>"""
    (out/'index.html').write_text(html,'utf8')

"""Bind a reviewed M18 preview to its actual inputs and visual decisions."""
from pathlib import Path
import media_color as mc
import render_book as book


def shots_key(shots):
    return book.key([{'focus': 'compose', **s} for s in shots])


def sources(files, reference):
    return {str(p):mc.sha256(Path(p)) for p in [*files.values(), *([reference] if reference is not None else [])]}


def inputs(cfg, folder):
    root = Path(__file__).parent
    deps = [folder/'index.json',folder/'scenes18.json',Path(cfg['font'])]
    deps.extend(sorted(root.glob('*.py')))
    deps.extend([root/'font-fingerprints.json',root.parent/'presets/design19.json',
                 root.parent/'fonts/NotoSerifSC-VF.ttf',root.parent/'fonts/OFL-Serif.txt',root.parent/'fonts/glyphs-serif.txt',root.parent/'fonts/OFL.txt',root.parent/'fonts/glyphs.txt'])
    deps.extend(sorted((root.parent/'models').glob('*.*')))
    return book.key(dict(objects20=cfg.get('objects20',[]),shots=shots_key(cfg['shots']), files=cfg['files'], chains=cfg.get('chains',{}),
                         deps=[(str(f),mc.sha256(f)) for f in deps if f.is_file()]))


def visual_key(events):
    return book.key([{k:({field:value for field,value in e[k].items() if field!='cache'} if k=='decision20' and e.get(k) else e.get(k)) for k in ('take','at','start','end','lines','layers','focus','picture_take',
                                         'decision20','stack212','space20','proof19','layout19','evidence19','picture_start','word','edge','actions','layers_json','intent','keyword','anchor')} for e in events])


def receipt(cfg, folder, events):
    stamp=dict(shots=shots_key(cfg['shots']),inputs=inputs(cfg,folder),visual=visual_key(events))
    actions=[[i,e['rhythm217']['repair218']] for i,e in enumerate(events)
             if (e.get('rhythm217') or {}).get('repair218')]
    if actions:stamp['repairs218']=actions
    return stamp


def verify(preview, shots):
    stamp = preview.get('approval') or {}
    if (preview.get('status') not in ('preview_ready','m18_preview_ready')
            or (preview.get('aesthetic_audit') or {}).get('passed') is not True
            or not stamp.get('inputs') or not stamp.get('visual') or stamp.get('shots')!=shots_key(shots)):
        raise ValueError('请先通过预审，再用原预览任务和相同分镜提交。')
    return stamp


def check_plan(cfg, folder, events, audit):
    if audit.get('passed') is not True:
        raise ValueError('正式复审未通过，已停止导出。请查看审片问题并重新预审。')
    current = receipt(cfg,folder,events)
    if not cfg.get('approval') or current != cfg['approval']:
        raise ValueError('素材分析、依赖或画面编排已变更，请重新预审。')

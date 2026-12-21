"""Stage a fresh Jianying copy. Never edit the client's index or existing projects."""
import argparse, os, tempfile
from pathlib import Path
import build_draft as jy
import editable_draft as ed
import jy_native
import live_media as lm


def detect():
    if os.name!='nt':
        raise ValueError('macOS 请通过 --root 明确指定本机剪映草稿根目录')
    base=Path.home()/'AppData/Local/JianyingPro/User Data/Projects/com.lveditor.draft'
    catalog=jy.read(base/'root_meta_info.json')
    records=sorted(catalog['all_draft_store'],key=lambda r:r.get('tm_draft_modified',0),reverse=True)
    for item in records:
        root=Path(item.get('draft_root_path',''))
        if root.is_absolute() and not str(root).startswith(('\\\\','//')) and root.is_dir() and Path(item.get('draft_fold_path','')).parent==root:
            return root
    raise ValueError('未识别本地草稿目录，请指定 --root')


def publish(source, root):
    source=Path(source).resolve(strict=True)
    root=Path(root).resolve(strict=True)
    job=jy.read(source/('zhenxuv-plan.json' if (source/'zhenxuv-plan.json').is_file() else 'FRAME-plan.json'))
    if job.get('mode')!='editable':raise ValueError('仅支持 zhenxuv 可编辑分轨草稿')
    types=jy.check(job,source/'media')
    name='zhenxuv-'+jy.uid()[:12]
    final=root/name
    with tempfile.TemporaryDirectory(dir=root,prefix='.frame-stage-') as tmp:
        # Regenerate from a checked zhenxuv plan. Do not copy arbitrary client metadata.
        stage=jy.compatibility(job,Path(tmp),name,types,source/'media',[])
        content=jy.read(stage/'draft_content.json')
        meta=jy.read(stage/'draft_meta_info.json')
        ed.verify_files(job,stage)
        ed.verify_tracks(job,content,stage)
        native=jy_native.verify(job,content)
        for kind in ['videos','audios']:
            for m in content['materials'][kind]:
                m['path']=(final/'media'/Path(m['path']).name).as_posix()
                if kind=='videos':m['has_audio']=False
        meta.update(draft_fold_path=final.as_posix(),draft_root_path=root.as_posix(),
                    draft_cover=(final/'draft_cover.jpg').as_posix(),
                    draft_json_file=(final/'draft_content.json').as_posix(),
                    draft_new_version=content['new_version'],tm_draft_removed=0,
                    draft_timeline_materials_size=sum(m['bytes'] for m in job['assets'].values()))
        # Only derive the cover from the already exported video, never from raw input.
        video=next(c for c in job['clips'] if c['kind']=='video')
        lm.ff('-i',jy.resolve_media(stage/'media',video['file']),'-frames:v',1,'-vf',
              'scale=360:360:force_original_aspect_ratio=decrease','-q:v',3,stage/'draft_cover.jpg')
        jy.write(stage/'draft_content.json',content)
        jy.write(stage/'draft_meta_info.json',meta)
        ed.verify_tracks(job,content,final)
        if final.exists():raise FileExistsError(name)
        os.rename(stage,final)
    return dict(installed=True,folder=str(final),native_points=native,client_verified=False)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path)
    parser.add_argument('--root',type=Path)
    args=parser.parse_args()
    print(publish(args.source,args.root or detect()))

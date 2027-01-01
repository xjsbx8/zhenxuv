"""Local smoke test, synthetic inputs only. No user media, screen access or uploads."""
import json,sys,os,subprocess as sp,hashlib,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'runtime'))
def check(ok,why):
    if not ok: raise RuntimeError(why)
def check_fonts(motion,np):
    fonts,fallback=motion.render_fonts()
    lib=motion.native()
    proof={}
    for name,flag in [('sans',1),('serif',3)]:
        if name in fallback:
            continue
        mask=np.zeros((160,960),np.uint8)
        check(lib.glyph(mask.ctypes.data,960,160,'帧序 106',72,600,flag)>0 and mask.any(),'glyph '+name)
        proof[name]=hashlib.sha256(mask.tobytes()).hexdigest()
    if sys.platform=='darwin':
        check('serif' in proof and proof['sans']!=proof['serif'],'Mac 衬线字形与黑体未区分')
    return dict(fonts=fonts,font_fallback=fallback,font_glyphs=proof)

def main():
    import host,live_media as lm,motion,voice,cv2 as cv,numpy as np,av
    result={'platform':sys.platform,'av':av.__version__}
    result.update(check_fonts(motion,np))
    if host.darwin():
        import media_color
        tools=media_color.binaries()
        filters,_=media_color.capabilities(tools)
        missing=sorted({'zscale','tonemap'}-filters)
        result.update(ffmpeg=tools[0][0],hdr_filters_ready=not missing)
        if missing:
            warning='FFmpeg 缺少 '+', '.join(missing)+'，HDR 流程不可用。可安装 brew install ffmpeg-full 后重新运行 zsh Run.sh verify。'
            result['hdr_warning']=warning
            print(warning,file=sys.stderr)
    for profile in ('core','flash','minimax-m4','kimi-flash','full'):
        requests=[dict(jsonrpc='2.0',id=1,method='initialize',params=dict(protocolVersion='2024-11-05',capabilities={},clientInfo=dict(name='verify',version='1'))),dict(jsonrpc='2.0',method='notifications/initialized'),dict(jsonrpc='2.0',id=2,method='tools/list',params={})]
        proc=sp.run([sys.executable,'-B','-u',ROOT/'agent.py'],cwd=ROOT,input=''.join(json.dumps(v)+'\n' for v in requests),capture_output=True,encoding='utf8',env=dict(os.environ,FRAME_TOOL_PROFILE=profile),check=True,timeout=45)
        init,tools=[json.loads(line)['result'] for line in proc.stdout.splitlines()]
        check(init['serverInfo']['version']=='1.3.11','MCP version')
        schema={k['name']:k['inputSchema'] for k in tools['tools']}
        check('frame_flash' in schema,'frame_flash')
        result[profile]=[len(schema),hashlib.sha256(json.dumps(schema,sort_keys=True).encode()).hexdigest()]
    with tempfile.TemporaryDirectory() as folder:
        td=Path(folder)
        t=np.arange(48000)/48000
        np.repeat((.1*np.sin(t*880*np.pi)).astype('<f4'),2).tofile(td/'in.f32')
        voice.process(td,voice.settings('natural'))
        pcm=np.fromfile(td/'out.f32','<f4')
        check(len(pcm)==96000 and np.isfinite(pcm).all() and abs(pcm).max()>.0001,'voice')
        result['samples']=len(pcm)//2
        img=np.zeros((220,960,3),np.uint8)
        cv.putText(img,'VIDEO 106',(60,145),cv.FONT_HERSHEY_SIMPLEX,3,(255,255,255),6)
        (td/'1.jpg').write_bytes(cv.imencode('.jpg',img)[1])
        words=[json.loads(l) for l in lm.cmd([host.ocr_helper()],cwd=td).decode('utf-8-sig').splitlines()]
        check(any('106' in x['text'].replace(' ','') and x['i']==1 and all(0<=x[k]<=1 for k in ('x','y','w','h')) for x in words),'OCR')
        result['ocr']=True
        target=td/'proof.mp4'
        lm.ff('-f','lavfi','-i','testsrc2=size=540x960:rate=30:duration=1','-f','f32le','-ar',48000,'-ac',2,'-i',td/'out.f32','-c:v','libx264','-pix_fmt','yuv420p','-color_trc','bt709','-color_primaries','bt709','-colorspace','bt709','-color_range','tv','-c:a','aac',target)
        lm.stamp_sdr(target)
        v,a=json.loads(lm.cmd(['ffprobe','-v','error','-show_streams','-of','json',target]))['streams']
        check((v['width'],v['height'],int(v['nb_frames']))==(540,960,30) and abs(float(v['duration'])-float(a['duration']))<.05,'A/V')
        check(all(v[k]=='bt709' for k in ('color_space','color_transfer','color_primaries')) and v['color_range']=='tv','SDR metadata')
        with av.open(str(target)) as stream:check(sum(1 for _ in stream.decode(video=0))==30,'PyAV')
        result['frames']=30
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()


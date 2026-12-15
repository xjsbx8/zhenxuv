<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>zhenxuv · 人声对比试听</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#eff4ef;background:#101312;font:15px/1.55 "Inter","Noto Sans SC","Source Han Sans SC","HarmonyOS Sans SC","MiSans","Liberation Sans","DejaVu Sans",sans-serif}main{margin:auto;width:min(880px,91vw);padding:7vh 0}header,.line,.controls{display:flex;align-items:center;justify-content:space-between;gap:14px}header{color:#93aa9e;font:12px "JetBrains Mono","Cascadia Mono","DejaVu Sans Mono","Liberation Mono",ui-monospace,monospace;letter-spacing:.12em}b{color:#b3f0cc}h1{font-size:clamp(29px,5vw,43px);font-weight:560;letter-spacing:-.03em;margin:34px 0 8px}p{margin:0 0 25px;color:#aab7b0}.line{margin:6px 0 16px;flex-wrap:wrap}article{border:1px solid #35413b;border-radius:20px;background:#191e1c;padding:clamp(14px,4vw,32px)}button{font:inherit;color:inherit;background:#272d2a;border:1px solid #404a44;border-radius:12px;padding:.68em 1.1em;cursor:pointer}button:disabled{opacity:.6;cursor:wait}button:hover{border-color:#90c8a7}button[aria-pressed=true],#play{background:#aff2cc;color:#122919;border-color:transparent}#a[aria-pressed=true]{background:#f0c794;color:#251505}canvas{display:block;width:100%;height:90px}section{border-radius:11px;background:#111513;position:relative;padding:10px 16px;cursor:crosshair;overflow:hidden}section span{font-size:12px;color:#b4beb8}#head{pointer-events:none;position:absolute;inset:0 auto 0 0;width:2px;background:#fff;box-shadow:0 0 8px #fff6}input{width:100%;accent-color:#a2dfbd;margin:18px 0}#time,#stats{font:14px monospace;font-variant-numeric:tabular-nums;color:#a7bcb0}aside{margin-top:25px;padding-left:16px;border-left:2px solid #7fa690;color:#b3c1b8}kbd{font:12px monospace;border:1px solid #4c5751;border-radius:4px;padding:2px 6px}footer{font-size:13px;color:#93a59a;margin-top:18px}.controls{flex-wrap:wrap}#stats{margin-left:auto}#play{font-weight:600;min-width:112px}@media(max-width:560px){kbd{display:none}main{padding-top:4vh}button{padding:10px}canvas{height:76px}#time{font-size:12px}}
</style>
<main>
<header><b>zhenxuv</b><span>VOICE &nbsp; / &nbsp; M01</span></header>
<h1>人声对比试听</h1><p id="note">加载本地音频…</p>
<article>
<div class="line"><button id="a" aria-pressed="true">A　原声</button><button id="b" aria-pressed="false">B　处理后</button><span id="stats"></span></div>
<section id="waves"><span>A　原声</span><canvas id="wa" width="1500" height="170"></canvas><span>B　处理后</span><canvas id="wb" width="1500" height="170"></canvas><div id="head"></div></section>
<input type="range" min="0" max="1000" value="0" aria-label="播放位置" id="seek">
<div class="controls"><button id="play" disabled>播放</button><span id="time"></span><button id="loop" aria-pressed="true">循环播放</button></div>
</article>
<aside id="hint">先听停顿里的底噪，再切换听人声的齿音、尾音和轻重变化。两条波形使用相同比例。</aside>
<footer><kbd>空格</kbd> 播放或暂停　 <kbd>A</kbd> <kbd>B</kbd> 原位切换　·　全部音频仅在本地播放</footer>
</main>
<script>
'use strict';
const get=id=>document.getElementById(id), cfg=__CONFIG__, data='__WAV__';
let raf=0,ctx,buf,tracks=[],gain=[],choice=0,offset=0,start=0,running=false,loop=true,d=cfg.seconds;
const position=()=>running?(loop?(ctx.currentTime-start)%d:Math.min(d,ctx.currentTime-start)):offset;
function paint(){
 let t=position();
 if(running&&!loop&&t>=d){stop();offset=0;t=0}
 get('time').textContent=t.toFixed(2)+' / '+d.toFixed(2)+' s';
 get('head').style.left=(100*t/d)+'%';get('seek').value=1000*t/d;
 if(running)raf=requestAnimationFrame(paint);
}
function select(i){
 choice=i;
 ['a','b'].forEach((k,j)=>{get(k).setAttribute('aria-pressed',j===i);get('w'+k).style.opacity=j===i?1:.5;
 if(gain[j]){let g=gain[j].gain;g.cancelScheduledValues(ctx.currentTime);g.setValueAtTime(g.value,ctx.currentTime);g.linearRampToValueAtTime(i===j?1:0,ctx.currentTime+.018)}})
}
function stop(){
 cancelAnimationFrame(raf);offset=position();running=false;tracks.forEach(s=>{s.stop();s.disconnect()});gain.forEach(g=>g.disconnect());tracks=[];gain=[];get('play').textContent='播放'
}
function play(){
 if(!buf||running)return;
 ctx.resume();if(offset>=d)offset=0;
 const now=ctx.currentTime;
 [0,cfg.after_at].forEach((from,i)=>{
 let s=ctx.createBufferSource(),g=ctx.createGain();s.buffer=buf;s.loop=loop;s.loopStart=from;s.loopEnd=from+d;g.gain.value=i===choice?1:0;
 s.connect(g).connect(ctx.destination);tracks.push(s);gain.push(g);
 if(loop)s.start(now,from+offset);else s.start(now,from+offset,d-offset);
 });
 start=now-offset;running=true;get('play').textContent='暂停';paint()
}
function move(t){let active=running;if(active)stop();offset=Math.max(0,Math.min(t,d));if(active)play();else paint()}
get('play').onclick=()=>running?stop():play();
get('a').onclick=()=>select(0);get('b').onclick=()=>select(1);
get('loop').onclick=()=>{let active=running;if(active)stop();loop=!loop;get('loop').setAttribute('aria-pressed',loop);if(active)play()};
get('seek').oninput=e=>move(d*e.target.value/1000);
get('waves').onclick=e=>{let r=get('waves').getBoundingClientRect();move(d*(e.clientX-r.left)/r.width)};
document.onkeydown=e=>{if(e.repeat)return;if(e.code==='Space'){e.preventDefault();get('play').click()}if(e.code==='KeyA')select(0);if(e.code==='KeyB')select(1)};
async function init(){
 ctx=new AudioContext({sampleRate:48000});buf=await ctx.decodeAudioData(Uint8Array.from(atob(data),c=>c.charCodeAt(0)).buffer);
 let pcm=buf.getChannelData(0),len=Math.round(d*buf.sampleRate),peak=.01;
 for(let x of pcm)peak=Math.max(peak,Math.abs(x));
 ['wa','wb'].forEach((k,i)=>{
  let c=get(k),p=c.getContext('2d'),from=Math.round((i?cfg.after_at:0)*buf.sampleRate);p.fillStyle=i?'#aff2cc':'#f0c794';
  for(let j=0;j<750;j++){let x=0;for(let z=Math.floor(j*len/750);z<(j+1)*len/750;z++)x=Math.max(x,Math.abs(pcm[from+z]||0));let h=Math.max(1,80*x/peak);p.fillRect(j*2,85-h,1.7,2*h)}
 });
 get('stats').textContent=cfg.matched_lufs==null?'短片段 / 原电平':cfg.matched_lufs.toFixed(2)+' LUFS';
 get('note').textContent=cfg.note||'在同一播放位置切换 A 和 B，比较处理前后的声音。';
 get('play').disabled=false;select(0);paint()
}
init().catch(()=>get('note').textContent='浏览器无法解码，请直接播放配套 WAV 文件。');
</script></html>

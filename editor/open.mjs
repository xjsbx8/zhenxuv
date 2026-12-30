import fs from 'node:fs'
import path from 'node:path'
import {fileURLToPath} from 'node:url'
import {spawn} from 'node:child_process'
import {createInterface} from 'node:readline/promises'
import {once} from 'node:events'
if (+process.versions.node.split('.')[0]<22) throw Error('请安装 Node.js 22 或更新版本')
const here=path.dirname(fileURLToPath(import.meta.url)),home=path.resolve(here,'../Projects/Visual')
fs.mkdirSync(home,{recursive:true})
const choices=fs.readdirSync(home,{withFileTypes:true}).filter(e=>e.isDirectory()&&fs.existsSync(path.join(home,e.name,'seed.json'))).map(e=>e.name)
const last=id=>fs.statSync(path.join(home,id)).mtimeMs
choices.sort((a,b)=>last(b)-last(a))
const rl=createInterface({input:process.stdin,output:process.stdout})
let child
try {
 console.log('帧序 1.9.10   ·   专业剪辑\n0  新建工程')
 choices.forEach((id,i)=>console.log(i+1,id))
 const idx=choices.length?Number((await rl.question('工程序号（回车打开最近工程） ')).trim()||1):0
 if(idx!==0&&!choices[idx-1])throw Error('工程序号无效')
 const id=idx?choices[idx-1]:'studio-'+Date.now(), dir=path.join(home,id)
 if(!idx){
  const sec=Number((await rl.question('时长（秒，默认 30） ')).trim()||30)
  if(!Number.isInteger(sec)||sec<1||sec>7200)throw Error('请输入 1 到 7200 之间的整数')
  const wide=(await rl.question('默认竖屏，横屏输入 H ')).trim().toUpperCase()==='H'
  const settings={width:wide?1920:1080,height:wide?1080:1920,fps:30}
  const artifact={schemaVersion:'1',artifactId:'zx-'+id,workflowId:'zhenxuv',mode:'footage',engine:'hyperframes',projectDir:'.',compositionId:'main',sourceRevision:0,editRevision:0,status:'preview-ready',capabilities:{preview:false,render:true,editableParameters:[]},canvas:{...settings,durationFrames:sec*30},editableLayers:[],outputs:[],updatedAt:new Date().toISOString()}
  fs.mkdirSync(dir)
  fs.writeFileSync(path.join(dir,'seed.json'),JSON.stringify({title:'帧序 · '+id,settings:{...settings,durationMs:sec*1000},assets:[],artifact}))
 }
 child=spawn(process.execPath,[path.join(here,'server.mjs'),dir],{stdio:['pipe','pipe','inherit']})
 const line=(await once(createInterface({input:child.stdout}),'line'))[0]
 const {url}=JSON.parse(line)
 if(!/^http:\/\/127\.0\.0\.1:\d+\/?$/.test(url))throw Error('地址异常')
 console.log(url,dir)
 if(!process.argv.includes('--no-browser'))spawn(process.platform==='win32'?'explorer.exe':'open',[url],{stdio:'ignore'}).on('error',()=>console.log('请手动打开上方地址'))
 await rl.question('编辑与导出期间请保持窗口开启，完成后回车退出。')
}finally{child?.stdin.end();rl.close()}

import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
function audited(file,sha) {
  const bytes=readFileSync(new URL('../fonts/'+file, import.meta.url))
  if(createHash('sha256').update(bytes).digest('hex')!==sha) throw Error('帧序字体文件校验失败 '+file)
  return bytes
}
export const type19=audited('NotoSansSC-VF.ttf','763146584cf0710223441356b4395e279021b0806c196614377a7a0174ae074a')
audited('OFL.txt','1c05c68c34f9708415aada51f17e1b0092d2cea709bf4a94cd38114f9e73d7d9')
const glyphs=new Set(audited('glyphs.txt','4d6eb1313de720a8f02d19159e63591b5386792152ad2e68fcf562d5f6654459').toString())
export function guard19(layers) {
  for(const layer of layers) {
    if(layer.deleted||!layer.visible||layer.kind!=='text')continue
    const family=layer.textStyle?.fontFamily
    if(family && family!=='Noto Sans SC')throw Error('请将此图层改用 Noto Sans SC 以确保授权可核验 '+layer.id)
    for(const ch of (layer.text??''))if(!glyphs.has(ch)&&!/[\r\n\t]/.test(ch))throw Error('请替换缺字 '+ch+' '+layer.id)
  }
}

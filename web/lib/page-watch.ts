// Small grayscale samples stay in the live preview. Compare relative brightness
// to ignore uniform changes in exposure.
export function difference(a:Uint8Array,b:Uint8Array){
 let delta=0
 for(let i=0;i<a.length;i++)delta+=a[i]-b[i]
 delta/=a.length
 let count=0,x=0,y=0,ink=0
 for(let i=0;i<a.length;i++){
  if(Math.abs(a[i]-b[i]-delta)<22)continue
  if(a[i]<b[i]&&a[i]<145&&b[i]>165)ink++
  count++;x+=i%96;y+=Math.floor(i/96)
 }
 return {ink,ratio:count/a.length,position:count?
  ['上','中','下'][Math.floor(y/count/24)]+['左','中','右'][Math.floor(x/count/32)]:''}
}
export class PageWatch{
 previous?:Uint8Array
 anchor?:Uint8Array
 revision=0
 quiet=0
 message=''
 push(frame:Uint8Array){
  const change=this.previous?difference(frame,this.previous).ratio:1
  this.previous=frame
  if(change>.014){
   this.revision++
   this.quiet=0
   return this.anchor?'画面移动中，请稍候':'正在检测画面'
  }
  if(++this.quiet<4)return '保持纸张静止…'
  if(!this.anchor){this.anchor=frame;this.message='画面稳定，可以拍摄'}
  const diff=difference(frame,this.anchor)
  if(diff.ink>=10 && diff.ratio<.045 && diff.ink>diff.ratio*frame.length*.65){
   this.revision++
   this.message="疑似新增笔迹 · "+diff.position+"区域，拍照后核对步骤"
   this.anchor=frame
  }else if(diff.ratio>.006){
   this.revision++
   this.message=diff.ratio>.11?'画面大幅变化，可能翻页或移位，请核对题号':
     '局部变化 · '+diff.position+'区域，请核对题目'
   this.anchor=frame
  }
  return this.message
 }
}

export type Cue={role:string;text:string;box?:number[]}
export function getCues(question:string,provided?:Cue[]){
 const valid=Array.isArray(provided)?provided.filter(c=>c&&['条件','已知量','求解目标'].includes(c.role)&&
  typeof c.text==='string'&&c.text.trim()&&question.includes(c.text)).slice(0,6):[]
 if(valid.length)return valid
 return question.replace(/^\s*\d+[.、．](?!\d)/,'').split(/[，。；;？！?!\n]|,(?!\d)/).map(s=>s.trim()).filter(Boolean)
  .filter(s=>!/^[(（]?[A-D][.、．)）]/.test(s)).slice(0,6).map(text=>({
   text,role:/多少|几[个次人本米千]|求出|求证|^求|为什么|如何|怎样|哪[种个项]|^(what|who|how|why)\b/i.test(text)?'求解目标':/\d/.test(text)?'已知量':'条件'
  } as Cue))
}
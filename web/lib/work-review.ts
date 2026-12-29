export type Work={steps:string[];suspect?:number;reason?:string}
export const prompts:Record<string,string[]>={
 "计算":["先遮住等号右边，自己重算一次。","核对运算符、小数点和运算顺序，再比较等号两边。"],
 "列式":["这一步使用了题目中的哪两个量？","给每个数写出含义，检查它们的关系是否符合题意。"],
 "单位":["圈出这一步各个量的单位。","需要先把它们换成同一种单位吗？"],
 "推理":["从上一步到这里，用了什么依据？","回到题干检查这个依据的适用条件。"],
 "抄写":["对照原题逐个检查符号和数字。","尤其留意正负号、指数和括号。"]
}
export function linesOf(text:string){
 return text.split(/[\n；;]/).map(s=>s.trim()).filter(Boolean)
}
// Only certify literal arithmetic equalities. Never evaluate untrusted expressions.
export function arithmetic(line:string){
 const terms=line.replace(/\s*([=+×÷*\/−-])\s*/g,'$1').replace(/−/g,'-').split('=')
 if(terms.length<2)return null
 const num='(-?\\d{1,5}(?:\\.\\d{1,3})?)'
 const pattern=new RegExp('^'+num+'(?:([+×÷*/-])'+num+')?$')
 let prev:bigint|undefined,den=BigInt(1)
 const scaled=(n:string)=>BigInt(Math.round(Number(n)*1000))
 for(const term of terms){
  const m=term.match(pattern)
  if(!m)return null
  const a=scaled(m[1]),b=scaled(m[3]||'0')
  let value=a,d=BigInt(1000)
  switch(m[2]){
   case '+':value=a+b;break
   case '-':value=a-b;break
   case '×':case '*':value=a*b;d*=d;break
   case '÷':case '/':if(!b)return null;d=b;break
  }
  if(prev!==undefined && prev*d!==value*den)return false
  prev=value;den=d
 }
 return true
}
export function inspect(lines:string[],model?:Work){
 const manual=lines.findIndex(l=>arithmetic(l)===false)
 const n=model?.suspect??-1
 if(model&&Number.isInteger(n)&&n>=0&&n<lines.length&&model.steps.join('\n')===lines.join('\n')&&
    (manual<0||n<manual)&&Object.prototype.hasOwnProperty.call(prompts,model.reason||'')){
  return {index:n,reason:model.reason!,source:'读题模型建议'}
 }
 return manual>=0?{index:manual,reason:'计算',source:'本地等式核对'}:null
}
export type Attempt={kp:string;at:number;mode:'独立尝试'|'提示后练习';count:number;flagged:boolean}
const key=(owner:string)=>'linkey.work.v1/'+encodeURIComponent(owner)
export function attempts(owner:string):Attempt[]{
 try{const rows=JSON.parse(localStorage.getItem(key(owner))||'[]')
 return Array.isArray(rows)?rows.filter(r=>r&&typeof r.kp==='string'&&['独立尝试','提示后练习'].includes(r.mode)&&Number.isInteger(r.count)):[]
 }catch{return []}
}
export function record(owner:string,row:Attempt){
 if(!owner||!row.kp)return false
 try{localStorage.setItem(key(owner),JSON.stringify([...attempts(owner).slice(-99),row]));return true}catch{return false}
}
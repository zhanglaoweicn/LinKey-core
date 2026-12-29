import React from "react"

export type Vertex = {id:string;x:number;y:number}
export type Motion = "translate" | "rotate" | "reflect" | "scale"
export type Options = {degrees?:number;factor?:number;vector?:number[];center?:number[]}

// Coordinates use the mathematical convention, with positive y pointing up.
export function transformPoint(p:Vertex,a:Vertex,b:Vertex,mode:Motion,t:number,options:Options={}) {
  if(options.center && (mode==="rotate"||mode==="scale")) a={...a,x:options.center[0],y:options.center[1]}
  const dx=options.vector?.[0] ?? b.x-a.x, dy=options.vector?.[1] ?? b.y-a.y, u=p.x-a.x, v=p.y-a.y
  if(mode==="translate") return {...p,x:p.x+t*dx,y:p.y+t*dy}
  if(mode==="scale") return {...p,x:p.x+t*((options.factor??2)-1)*u,y:p.y+t*((options.factor??2)-1)*v}
  if(mode==="rotate"){
    const angle=t*(options.degrees??90)*Math.PI/180, c=Math.cos(angle), s=Math.sin(angle)
    return {...p,x:a.x+u*c-v*s,y:a.y+u*s+v*c}
  }
  const dot=(dx*u+dy*v)/(dx*dx+dy*dy)
  // Orthographic view of folding through 180 degrees about AB.
  const k=1-Math.cos(Math.PI*t)
  return {...p,x:p.x+k*(dot*dx-u),y:p.y+k*(dot*dy-v)}
}

export function TriangleMotion({vertices,mode,progress,options={}}:{options?:Options;vertices:Vertex[];mode:Motion;progress:number}){
  const [a,b,c]=vertices
  if(!a || !b || !c || Math.hypot(b.x-a.x,b.y-a.y)<1e-9) return null
  const path=(t:number)=>vertices.map(p=>transformPoint(p,a,b,mode,t,options))
  const frames=Array.from({length:41},(_,i)=>path(i/40))
  const origin=options.center ? {id:"O",x:options.center[0],y:options.center[1]} : a
  const all=frames.flat().concat(origin)
  const xs=all.map(p=>p.x), ys=all.map(p=>p.y)
  const midX=(Math.min(...xs)+Math.max(...xs))/2, midY=(Math.min(...ys)+Math.max(...ys))/2
  const scale=Math.min(620/Math.max(1e-9,Math.max(...xs)-Math.min(...xs)),300/Math.max(1e-9,Math.max(...ys)-Math.min(...ys)))
  const x=(p:Vertex)=>380+(p.x-midX)*scale, y=(p:Vertex)=>232-(p.y-midY)*scale
  const coords=(list:Vertex[])=>list.map(p=>x(p)+","+y(p)).join(" ")
  const now=path(progress)
  const fmt=(v:number)=>Number(v.toFixed(3))
  const angle=(options.degrees??90)*progress
  const ratio=1+progress*((options.factor??2)-1)
  const title=mode==="scale" ? "相似变换 · 边长比 "+fmt(ratio)+" : 1   面积比 "+fmt(ratio*ratio)+" : 1"
    : mode==="translate" ? (options.vector ? "平移向量 ("+options.vector.join(", ")+")" : "沿 "+a.id+" → "+b.id+" 平移")
    : mode==="rotate" ? "绕 "+origin.id+(angle<0?" 顺时针":" 逆时针")+"旋转 "+fmt(Math.abs(angle))+"°"
    : "沿直线 "+a.id+b.id+" 翻折"
  const blue="#175d99", orange="#b45309"
  return <svg viewBox="0 0 760 440" width="100%" height="100%" role="img" aria-label={title}>
    <text x="24" y="34" fontSize="23" fontWeight="600" fill="#263849">{title}</text>
    <text x="732" y="34" textAnchor="end" fontSize="19" fill={blue}>原图</text>
    <text x="660" y="34" textAnchor="end" fontSize="19" fill={orange}>变换图</text>
    {options.center && <g><circle cx={x(origin)} cy={y(origin)} r={5} fill="#08796e"/><text x={x(origin)+7} y={y(origin)-8} fontSize="19" fill="#08796e">O</text></g>}
    <polygon points={coords(vertices)} fill={blue} fillOpacity=".07" stroke={blue} strokeWidth="3"/>
    {mode==="reflect" && <line x1={x(a)} y1={y(a)} x2={x(b)} y2={y(b)} stroke="#08796e" strokeWidth="6"/>}
    {vertices.map((p,i)=><g key={p.id}>
      <polyline points={coords(frames.slice(0,Math.floor(progress*40)+1).map(f=>f[i]).concat(now[i]))} fill="none" stroke="#64748b" strokeWidth="2" strokeDasharray="5 5"/>
      <circle cx={x(p)} cy={y(p)} r="5" fill={blue}/>
      <text x={x(p)-10} y={y(p)-10} textAnchor="end" fontSize="21" fill={blue}>{p.id}</text>
    </g>)}
    {progress>0 && <g>
      <polygon points={coords(now)} fill={orange} fillOpacity=".12" stroke={orange} strokeWidth="3" strokeDasharray="9 4"/>
      {now.map((p,i)=>Math.hypot(x(p)-x(vertices[i]),y(p)-y(vertices[i]))>1 &&
        <g key={p.id}><circle cx={x(p)} cy={y(p)} r="5" fill={orange}/>
        <text x={x(p)+9} y={y(p)+22} fontSize="21" fill={orange}>{p.id}′</text></g>)}
    </g>}
    <rect x="24" y="425" width="712" height="4" fill="#dce5eb"/>
    <rect x="24" y="425" width={712*progress} height="4" fill={orange}/>
  </svg>
}

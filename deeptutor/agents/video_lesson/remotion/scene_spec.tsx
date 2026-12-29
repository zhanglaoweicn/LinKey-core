/**
 * Scene-spec renderer (2026-12-05).
 *
 * The lesson model now emits a small JSON scene spec instead of a 15KB TSX file.
 * This fixed renderer turns that spec into the same Remotion kit components, so:
 *   - the model never needs the 96KB kit source in its prompt;
 *   - layout is deterministic (vertical stack), not model-authored;
 *   - repairs edit JSON fields instead of rewriting a whole component tree.
 *
 * The schema is intentionally small; unknown block types fall back to text.
 */
import React from "react";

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

import {interpolate, useCurrentFrame} from "remotion";
import {
  Body,
  Card,
  Chart,
  ChemEq,
  Circuit,
  Flow,
  Formula,
  Geometry,
  NumberLine,
  Optics,
  Particle,
  Pedigree,
  Reveal,
  Scenes,
  Solid,
  Stage,
  T,
  Table,
  Title,
  appearAt,
  drawTimes,
  type Scene,
} from "./kit";
import {
  ChinaMapFigure,
  ForceFigure,
  IllustrationFigure,
  LabeledFigure,
  PlotFigure,
  TimelineFigure,
  TreeFigure,
  VennFigure,
} from "./figures";

type Block = Record<string, any>;
// The diagram is a pure function of the scene frame, including after a seek.
function OrographicRain({times,east=false}: {times: number[];east?:boolean}) {
  const f = useCurrentFrame();
  const [wind, rise, cool, cloud, rain, cross, sink, compare] = times;
  const progress = (a:number,b:number) => Math.min(1,Math.max(0,(f-a)/Math.max(1,b-a)));
  const show = (a:number) => progress(a,a+10);
  const phase = f < rise ? 0 : f < cool ? 1 : f < cross ? 2 : 3;
  const blue = "#09678e", amber = "#ad481d";
  // A continuous streamline. Moving parcels follow the same piecewise path as its trace.
  const path = [[64,342],[252,342],[342,320],[464,247],[590,196],[740,150],
                [851,98],[940,74],[1020,87],[1110,140],[1220,237],[1350,304],[1510,330],[1610,330]];
  const head = 2*progress(wind,rise)+2*progress(rise,cool)+progress(cool,cloud)
             +3*progress(cross,sink)+5*progress(sink,compare);
  const point = (t:number) => {
    const i=Math.min(12,Math.floor(t)), k=t-i;
    return path[i].map((v,j)=>v+(path[i+1][j]-v)*k);
  };
  const labels = ["暖湿气流遇山","沿坡抬升冷却","凝结成云降雨","越岭下沉增温"];
  return <svg data-rain-stage={phase} viewBox="0 0 1680 568" width="1680" height="568"
    style={{position:"absolute",left:120,top:274,fontFamily:"Microsoft YaHei, sans-serif"}}>
    <defs>
      <linearGradient id="lk-sky"><stop stopColor="#d8eff7"/><stop offset=".54" stopColor="#eff6f6"/><stop offset="1" stopColor="#fff0d6"/></linearGradient>
      <linearGradient id="lk-land" x2="0" y2="1"><stop stopColor="#548985"/><stop offset="1" stopColor="#215958"/></linearGradient>
      <clipPath id="lk-terrain"><rect width="1680" height="478" rx="26"/></clipPath>
    </defs>
    <g clipPath="url(#lk-terrain)" transform={east?"translate(1680 0) scale(-1 1)":undefined}>
      <rect width="1680" height="478" fill="url(#lk-sky)"/>
      <g opacity={show(sink)}>
        <circle cx="1560" cy="104" r="77" fill="#ffdd99" opacity=".45"/>
        <circle cx="1560" cy="104" r="50" fill="#ffbd58"/>
      </g>
      <path d="M0 387L220 375 357 294 472 335 714 234 831 316 1150 236 1260 294 1460 213 1680 320V480H0Z" fill="#acc5bd" opacity=".48"/>
      <path d="M0 403H410V480H0Z" fill="#469eba"/>
      {Array.from({length:5},(_,i)=><path key={i} d={`M${18+i*54+9*Math.sin(f/20+i)} ${422+i%3*19}h42`} stroke="#bcecf7" strokeWidth="5" strokeLinecap="round"/>)}
      <path d="M174 481L332 401 474 362 628 302 732 281 874 193 954 144 1000 481Z" fill="url(#lk-land)"/>
      <path d="M954 144L1078 230 1140 281 1332 372 1497 406 1680 429V481H847L897 339 880 285Z" fill="#be8754"/>
      <path d="M954 144L892 254 853 247 802 277 823 226Z" fill="#b9d5c9"/>
      <path d="M954 144L1078 230 1140 281 1038 240 1002 250Z" fill="#e1b987"/>
      <path d="M333 401L628 302 732 281 603 351 492 358Z" fill="#78a894"/>
      <path d="M1078 230L1270 362 1497 406 1332 372 1140 281Z" fill="#dbab77"/>
      {[347,382,421,473,507,554,597,668,711,757].map((x,i)=>{
        const y=x<474?409-(x-332)*.275:x<628?370-(x-474)*.39:x<732?310-(x-628)*.20:289-(x-732)*.62, h=25+(i*17)%30;
        return <path key={i} d={`M${x} ${y-h}l-15 ${h}h30Z`} fill="#215956"/>})}
      <g opacity={show(cloud)} transform={`translate(0,${10*(1-show(cloud))})`}>
        <path d="M468 146a42 42 0 0 1 36-67 62 62 0 0 1 109-19 53 53 0 0 1 84 35 33 33 0 0 1 13 62H482Z" fill="#779db3"/>
        <path d="M446 127a38 38 0 0 1 40-47 57 57 0 0 1 100-23 44 44 0 0 1 68 35 28 28 0 0 1 14 46H460Z" fill="#faffff"/>
        <text transform={east?"translate(1108 0) scale(-1 1)":undefined} x="554" y="115" fontSize="29" fontWeight="bold" textAnchor="middle" fill={blue}>凝结成云</text>
      </g>
      <g data-rain-drops="" opacity={show(rain)}>
        {Array.from({length:54},(_,i)=>{
          const x=456+(i*67)%248, y=161+((i*37+f*5)%Math.floor(156-(x-456)*.27));
          return <path key={i} d={`M${x} ${y}l-5 13`} stroke="#2785bc" strokeWidth="4" strokeLinecap="round" opacity=".76"/>
        })}
      </g>
      {path.slice(0,13).map(([x,y],i)=>{
        if(head<=i)return null;
        const [u,v]=point(Math.min(i+1,head));
        return <line key={i} x1={x} y1={y} x2={u} y2={v} stroke={i<8?blue:amber} strokeWidth="10" strokeLinecap="round"/>;
      })}
      {Array.from({length:10},(_,i)=>{
        const t=(i*1.4+f/24)%14;
        if(t>head || t>=13)return null;
        const [x,y]=point(t),j=Math.floor(t);
        const angle=Math.atan2(path[j+1][1]-path[j][1],path[j+1][0]-path[j][0])*180/Math.PI;
        return <path key={i} transform={`translate(${x},${y}) rotate(${angle})`} d="M-14 -14L10 0 -14 14" stroke={t<8?blue:amber} fill="none" strokeWidth="8" strokeLinejoin="round"/>;
      })}
      <g fontSize="34" fontWeight="bold">
        <text transform={east?"translate(258 0) scale(-1 1)":undefined} x="61" y="295" fill={blue} opacity={show(wind)}>{east?"东风 · 暖湿":"暖湿气流"}</text>
        <text transform={east?"translate(622 0) scale(-1 1)":undefined} x="243" y="206" fill={blue} opacity={show(rise)}>抬升冷却</text>
        <text transform={east?"translate(2540 0) scale(-1 1)":undefined} x="1202" y="162" fill={amber} opacity={show(sink)}>下沉增温</text>
        <text transform={east?"translate(3042 0) scale(-1 1)":undefined} x="1470" y="287" fill={amber} opacity={show(sink+24)}>较干燥</text>
        <text transform={east?"translate(1264 0) scale(-1 1)":undefined} x="496" y="445" fill="white">迎风坡<tspan opacity={show(rain)}>　降水多</tspan></text>
        <text transform={east?"translate(2312 0) scale(-1 1)":undefined} x="1020" y="445" fill="white">背风坡<tspan opacity={show(sink+20)}>　降水少</tspan></text>
      </g>
      {[0,1].map(i=><rect key={i} x={i?991:468} y="397" width="322" height="65" rx="18" stroke="white" fill="none" strokeWidth="3" opacity={show(compare)}/>)}
    </g>
    {labels.map((label,i)=>{
      const active=phase===i && f<compare, color=i===3?amber:blue;
      return <g key={label} transform={`translate(${i*422},492)`}>
        <rect width="410" height="72" rx="15" fill={active?color:"#edf1ef"}/>
        <text x="205" y="47" textAnchor="middle" fontSize="30" fontWeight="bold" fill={active?"white":"#435969"}>{i+1}　{label}</text>
      </g>
    })}
  </svg>;
}



type SubjectAnimation = {
  continuity?: {start:{t:number};history:number[];shot?:string;write?:string;previous?:number|null};
  colorKey?:boolean; reference?:boolean; detail?:boolean; ring?:boolean; cueTimes?:number[];
  equalHeight?:boolean;
  traceHistory?:boolean;
  guided?:boolean;
  syncClock?:number[];
  forceKey?: boolean;
  holdMotion?: number[];
  holdBoard?: number[];
  scaleDistance?: number;
  reviewedTrials?: number[];
  reviewedSubstitution?: boolean;
  version: 1;
  links?: ("momentum"|"velocity"|"energy"|"forces"|"motion"|"board"|"latitude"|"bars"|"trend")[];
  component: "collision"|"projectile"|"incline"|"shadow"|"bars"|"trend"|"altitude"|"latitude"|"rain"|"process"|"sequence";
  params: Record<string,any>;
  director?:DirectedModel;
  expandSteps?:number[];
  guideSteps?:number[];
  comparePrior?:boolean; lineKey?:boolean;
  actions: LessonCue[];
};

// Linked panels are driven by a single beat cursor. Numeric projection uses
// the unrounded angle, with one constant pixels-per-metre scale per scene.
type PanelState = {plan:SubjectAnimation; target:number; prev:number; shown:number; q:number; beat:number};
const shadowMetres=(height:number,deg:number)=>height*Math.tan(deg*Math.PI/180);
const currentDegree=({plan,prev,target,q}:PanelState)=>{
  const ds=plan.params.degrees;
  return ds[prev]+(ds[target]-ds[prev])*q;
};
const angleText=(n:number)=>Number(n.toFixed(1))+"°";

function PoleProjection(state:PanelState) {
  const {height,degrees}=state.plan.params;
  const deg=currentDegree(state), angle=deg*Math.PI/180;
  const length=shadowMetres(height,deg);
  const heightPx=Math.min(246,639/Math.max(1,Math.tan(Math.max(...degrees)*Math.PI/180)));
  const x=374, ground=406, top=ground-heightPx, end=x+heightPx*length/height;
  const ray=Math.min(306/Math.max(.001,Math.sin(angle)),(top-57)/Math.max(.001,Math.cos(angle)));
  const sunX=x-ray*Math.sin(angle),sunY=top-ray*Math.cos(angle);
  const radius=Math.min(70,(end-x)*.8);
  return <g data-projection={deg} data-metres={length}>
    <defs>
      <linearGradient id="lk-proj-sky" x2="0" y2="1"><stop stopColor="#dcedf6"/><stop offset="1" stopColor="#fff8e4"/></linearGradient>
      <clipPath id="lk-sky-frame"><rect width="1096" height="560" rx="26"/></clipPath>
    </defs>
    <g clipPath="url(#lk-sky-frame)">
      <rect width="1096" height="560" fill="url(#lk-proj-sky)"/>
      <path d="M0 375Q135 302 304 369T657 367T1096 353V410H0Z" fill="#c6ddd1"/>
      <path d="M0 391Q240 366 452 392T823 385T1096 388V412H0Z" fill="#94b7a4"/>
      <rect y={ground} width="1096" height="154" fill="#eef2e5"/>
      <path d={`M${x} ${top}V${ground}H${end}Z`} fill="#eaa72e" opacity=".19"/>
      <line x1={sunX} y1={sunY} x2={end} y2={ground} stroke="#cf7015" strokeWidth="5"/>
      <circle cx={sunX} cy={sunY} r="49" fill="#ffdb83" opacity=".5"/>
      <circle cx={sunX} cy={sunY} r="32" fill="#ffb02e"/>
      <path d={`M${x} ${top+11}l-76 6 16 21 -16 22 76 -7Z`} fill="#bd5133"/>
      <line x1={x} y1={ground} x2={x} y2={top} stroke="#143d51" strokeWidth="9" strokeLinecap="round"/>
      <circle cx={x} cy={top} r="8" fill="#143d51"/>
      <line x1={x} y1={ground} x2={end} y2={ground} stroke="#153c54" strokeWidth="14" strokeLinecap="round"/>
      <circle cx={end} cy={ground} r="9" fill="#d45726"/>
      {radius>12&&<path d={`M${end-radius} ${ground} A${radius} ${radius} 0 0 1 ${end-radius*Math.sin(angle)} ${ground-radius*Math.cos(angle)}`} fill="none" stroke="#ad481d" strokeWidth="4"/>}
      <path d={`M${x} 434v20m0 -10H${end}m0 -10v20`} stroke="#45767b" strokeWidth="3" fill="none"/>
      <g fontSize="36" fontWeight="600" fill="#173f56">
        <text x="54" y="506">杆高 {height} 米</text>
        <text x="1045" y="506" textAnchor="end" fill="#ab451b">影长 {length.toFixed(1)} 米</text>
        <text x="1045" y="71" textAnchor="end">太阳高度 {angleText(90-deg)}</text>
        <text x="1045" y="123" textAnchor="end" fontSize="31" fill="#126888">纬度 {angleText(deg)}</text>
      </g>
    </g>
  </g>;
}

function LinkedPanel(state:PanelState){
  const {plan,target,prev,shown,q,beat}=state, p=plan.params;
  const link=plan.links?.[0], shadow=plan.component==="shadow";
  const degree=shadow?currentDegree(state):0;
  const blue="#116984", ink="#163b50", accent="#b04b20";
  const title=(t:string)=><text x="280" y="69" fill={ink} fontWeight="bold" fontSize="36" textAnchor="middle">{t}</text>;
  let view:React.ReactNode;
  if(link==="latitude"){
    const a=degree*Math.PI/180, x=311-153*Math.cos(a),y=282-153*Math.sin(a);
    view=<>{title("春秋分 · 正午")}
      <circle cx="311" cy="282" r="153" fill={blue}/>
      <path d="M158 282H464" stroke="white" strokeWidth="4"/>
      <text x="347" y="270" fontSize="26" fill="white">赤道</text>
      <line x1="311" y1="282" x2={x} y2={y} stroke="#ffe890" strokeWidth="5"/>
      <path d={`M35 ${y}H${x}m-22 -13l22 13 -22 13`} stroke="#d87e0a" fill="none" strokeWidth="6"/>
      <circle cx={x} cy={y} r="11" fill="#ffc34c"/>
      <text x="280" y="508" fontSize="34" fill={ink} textAnchor="middle">90° − {angleText(degree)} = {angleText(90-degree)}</text></>;
  } else if(!link) {
    view=<>{title("竖直杆 · 水平地面")}
      <text x="280" y="243" fontSize="36" textAnchor="middle" fill={ink}>影长 ÷ 杆高</text>
      <text x="280" y="350" fontSize="72" fontWeight="bold" textAnchor="middle" fill={accent}>{(shadowMetres(1,degree)).toFixed(2)}</text></>;
  } else {
    const altitude=plan.component==="altitude";
    const values:number[]=shadow?p.degrees.map((d:number)=>shadowMetres(p.height,d)):
      altitude?p.heights.map((h:number)=>p.baseTemp-p.rate*h/100):p.values;
    const labels:string[]=shadow?p.degrees.map(angleText):altitude?p.heights.map((h:number)=>h+"m"):p.labels;
    const peak=Math.max(0,...values),min=Math.min(0,...values);
    const y=(v:number)=>423-(v-min)*269/(peak-min||1);
    const x=(i:number)=>30+500*(i+.5)/values.length;
    const fresh=plan.actions.findIndex(a=>a.target===target)===beat;
    view=<>{title(shadow?"影长对比 · 米":altitude?"气温变化 · ℃":"同组数据 · "+p.unit)}
      <path d={`M25 ${y(0)}H535`} stroke="#92afad" strokeWidth="3"/>
      {values.map((v,i)=>{
        if(i>shown)return null;
        const active=target===i, color=active?accent:blue;
        const amount=active&&shadow?shadowMetres(p.height,degree):v;
        const reveal=active&&fresh?q:1;
        return <g key={i}>
          {link==="bars"?<rect x={x(i)-40} y={y(shadow?amount:v*reveal)} width="80" height={Math.max(1,y(0)-y(shadow?amount:v*reveal))} rx="7" fill={color}/>:
          <>{i>0&&<line x1={x(i-1)} y1={y(values[i-1])} x2={x(i-1+reveal)} y2={y(values[i-1]+(v-values[i-1])*reveal)} stroke={blue} strokeWidth="6"/>}
          <circle cx={x(i)} cy={y(v)} r={11*reveal} fill={color}/></>}
          <text x={x(i)} y={y(amount)-17} fontSize="30" textAnchor="middle" fill={color} fontWeight="bold" opacity={active?reveal:1}>{Number(amount.toFixed(1))}</text>
          <text x={x(i)} y="490" fontSize={Math.min(28,450/values.length/labels[i].length)} textAnchor="middle" fill={color}>{labels[i]}</text>
        </g>})}</>;
  }
  return <g transform="translate(1120 0)" data-linked={link||"ratio"} data-index={target}>
    <rect width="560" height="560" rx="26" fill="#f3efe6"/>{view}
  </g>;
}


// Screen coordinates: +x to the right, +y down. All panels use SI units.
// A ramp is rigidly rotated before each trial, then held fixed during release.
type PlaneInputs = {mass:number;g:number;seconds:number;degrees:number[]};
type XY = [number,number];
export function localPoint(origin:XY,theta:number,along:number,normal:number):XY {
  const c=Math.cos(theta),s=Math.sin(theta);
  return [origin[0]+along*c+normal*s,origin[1]+along*s-normal*c];
}

export function rampState(p:PlaneInputs,degrees:number,t:number) {
  const theta=degrees*Math.PI/180, weight=p.mass*p.g;
  const parallel=weight*Math.sin(theta), support=weight*Math.cos(theta);
  const a=parallel/p.mass;
  return {theta,weight,parallel,support,a,t,v:a*t,distance:a*t*t/2};
}

type RampState=ReturnType<typeof rampState>;
const physicsInk="#18384c", physicsBlue="#0a7091", physicsHot="#bd4820";
const fmtSI=(n:number)=>String(Number(n.toFixed(2)));
function VectorArrow({from,to,color,dashed=false}:{from:XY;to:XY;color:string;dashed?:boolean}) {
  const dx=to[0]-from[0],dy=to[1]-from[1],length=Math.hypot(dx,dy);
  if(length<2)return null;
  const size=Math.min(16,length*.48);
  return <g transform={`translate(${from.join(" ")}) rotate(${Math.atan2(dy,dx)*180/Math.PI})`}>
    <path d={`M0 0 H${length-size*.6}`} stroke={color} strokeWidth={dashed?5:6} strokeDasharray={dashed?"10 5":undefined}/>
    <path d={`M${length} 0 l${-size} ${-size*.57} v${size*1.14}Z`} fill={color}/>
  </g>;
}

// General classroom blackboard. Reveal each line, then underline its result.
function DerivationBoard({rows,beat,age}:{rows:string[][];beat:number;age:number}) {
  const active=Math.min(beat,rows.length-1);
  return <g data-panel="board" transform="translate(937 0)">
    <rect width="743" height="560" fill="#143f40" rx="26"/>
    <text x="40" y="61" fill="#b9e2d4" fontSize="30" fontWeight="bold">随堂板书</text>
    <path d="M37 86H706" stroke="#54817a" strokeWidth="2"/>
    {rows.map(([name,formula,result],i)=>{
      if(i>active)return null;
      const p=i===active?Math.min(1,Math.max(0,age/23)):1;
      const y=114+i*143;
      return <g key={i} opacity={i===active?1:.75} data-equation={i}>
        <text x="40" y={y+29} fill="#bce9d9" fontSize="29">{i+1}　{name}</text>
        <svg x="40" y={y+43} width={660*p} height="77" overflow="hidden">
          <text y="46" x="0" fill="#fcfff9" fontSize={formula.length>17?32:38} fontWeight="600">{formula}</text>
          <text y="46" x="655" textAnchor="end" fill="#ffe09a" fontSize="36" fontWeight="600">{result}</text>
        </svg>
        {i===active&&<path d="M490 0 Q588 -4 695 0" transform={`translate(0 ${y+105})`} stroke="#ffcd73" fill="none" strokeWidth="4"
           pathLength="1" strokeDasharray={`${Math.min(1,Math.max(0,(age-23)/13))} 1`}/>}
      </g>;
    })}
  </g>;
}

function ForceDiagram({center,s}:{center:XY;s:RampState}) {
  const scale=121/s.weight, along=localPoint(center,s.theta,s.parallel*scale,0);
  const normal=localPoint(center,s.theta,0,s.support*scale);
  const inward=localPoint(center,s.theta,0,-s.support*scale);
  const down:XY=[center[0],center[1]+121];
  return <g data-panel="forces">
    <polyline points={[inward,down,along].map(pt=>pt.join(",")).join(" ")} fill="none" stroke="#746f61" strokeDasharray="5 6" strokeWidth="2"/>
    <VectorArrow from={center} to={normal} color={physicsBlue}/>
    <VectorArrow from={center} to={down} color={physicsInk}/>
    {s.theta>.02&&<><VectorArrow from={center} to={inward} color="#7f648e" dashed/>
      <VectorArrow from={center} to={along} color={physicsHot} dashed/></>}
    <circle cx={center[0]} cy={center[1]} r="6" fill="white" stroke={physicsInk} strokeWidth="3"/>
  </g>;
}
function InclineLab({state,age,duration,question,acceleration}:{state:PanelState;age:number;duration:number;question:boolean;acceleration:boolean}){
  const {plan,beat,prev,target}=state, p=plan.params as PlaneInputs;
  const forces=!!plan.links?.includes("forces"),motion=!!plan.links?.includes("motion");
  const board=!!plan.links?.includes("board");
  const rotating=prev!==target;
  // Film review only adjusts the flagged answer beats. Keep prediction beats untouched.
  const reviewed=motion && !question && !!plan.reviewedTrials?.includes(beat);
  const setup=rotating?(reviewed?Math.min(15,duration*.12):Math.min(37,duration*.3)):0;
  const r=setup?Math.min(1,Math.max(0,age/setup)):1;
  const angle=p.degrees[prev]+(p.degrees[target]-p.degrees[prev])*r*r*(3-2*r);
  const hold=reviewed?2:6;
  const travel=reviewed?Math.min(60,duration*.44-setup-hold):Math.min(60,duration-setup-15);
  const held=!!plan.holdMotion?.includes(beat);
  const fraction=motion&&!question&&!held?Math.max(0,Math.min(1,(age-setup-hold)/Math.max(1,travel))):0;
  const s=rampState(p,angle,fraction*p.seconds);
  // Fixed distance scale across trials. The origin is a point on the ramp.
  const scale=158/Math.max(.01,plan.scaleDistance || .5*p.g*p.seconds**2*Math.sin(Math.max(...p.degrees)*Math.PI/180));
  const origin:XY=[442,265];
  const offset=motion?-80+s.distance*scale:0;
  const center=localPoint(origin,s.theta,offset,32);
  const start=localPoint(origin,s.theta,-217,0),end=localPoint(origin,s.theta,217,0);
  const base:XY=[start[0],end[1]];
  const arc=localPoint(end,s.theta,-77,0);
  const ink=physicsInk,hot=physicsHot,blue=physicsBlue,green="#087567";
  const approx=(v:number)=>Number(v.toFixed(1));
  const lab=(x:number,y:number,text:string,color=ink,size=32)=>
    <text x={x} y={y} fill={color} fontSize={size} fontWeight="600" textAnchor="middle">{text}</text>;
  const rows=[
    ["沿斜面分力","F∥ = mg sin θ",approx(s.parallel)+" N"],
    ["牛顿第二定律","a = F∥ / m",approx(s.a)+" m/s²"],
    ["从静止开始","v = at",approx(s.v)+" m/s"]
  ];
  if(!motion && !acceleration){
    rows[0]=["竖直向下","G = mg",approx(s.weight)+" N"];
    rows[1]=["沿斜面向下","F∥ = mg sin θ",approx(s.parallel)+" N"];
    rows[2]=["垂直斜面向外","N = mg cos θ",approx(s.support)+" N"];
  }else if(!motion){
    rows[2]=["代入倾角","a = "+p.g+" sin "+approx(angle)+"°",approx(s.a)+" m/s²"];
  }
  if(plan.reviewedSubstitution && acceleration && !motion && r===1){
    const exact=Math.abs(s.parallel-approx(s.parallel))<1e-8;
    if(exact && String(p.mass).length<=5 && String(approx(s.parallel)).length<=5){
      rows[1]=["牛顿第二定律　a = F∥ / m","a = "+approx(s.parallel)+" N ÷ "+p.mass+" kg "+(Math.abs(s.a-approx(s.a))<1e-8?"=":"≈"),approx(s.a)+" m/s²"];
    }
  }
  if(reviewed){
    const final=rampState(p,p.degrees[target],p.seconds);
    rows[2]=[p.degrees[target]+"° · "+p.seconds+" s 末速度","v = a × "+p.seconds+" s",final.v.toFixed(1)+" m/s"];
  }
  if(reviewed && plan.reviewedSubstitution){
    const final=rampState(p,p.degrees[target],p.seconds);
    if(Math.abs(final.a-approx(final.a))<1e-8){
      rows[2]=[p.seconds+" s 末速度　v = at","v = "+approx(final.a)+" × "+p.seconds+(Math.abs(final.v-approx(final.v))<1e-8?" =":" ≈"),final.v.toFixed(1)+" m/s"];
    }
  }
  const active=plan.holdBoard?.includes(beat)?0:held?1:reviewed || (motion&&beat>0)?2:beat;
  const previousTrial=motion&&beat>0&&prev!==target&&fraction===1;
  const lastVelocity=rampState(p,p.degrees[prev],p.seconds).v;
  return <svg data-subject-animation="incline" data-target={target} data-angle={angle}
      data-v={s.v} data-a={s.a} data-parallel={s.parallel} data-normal={s.support}
      data-distance={s.distance} data-t={s.t} viewBox="0 0 1680 560" width="1680" height="560"
      style={{position:"absolute",left:120,top:282,fontFamily:"Microsoft YaHei, sans-serif"}}>
    <rect width="914" height="560" fill="#eaf3f4" rx="26"/>
    <g data-panel="geometry">
      {lab(137,64,"θ = "+approx(angle)+"°",blue,44)}
      {lab(740,59,"m = "+p.mass+" kg",ink,33)}
      {(plan.holdMotion || plan.reviewedTrials) && lab(434,58,"g = "+p.g+" m/s²",green,32)}
      <path d={`M60 ${end[1]} H864`} stroke="#a8bdc6" strokeDasharray="9 7" strokeWidth="3"/>
      <path d={`M${start.join(" ")}L${end.join(" ")}L${base.join(" ")}Z`} fill="#bfdcd8" stroke="#88b8b2" strokeWidth="3"/>
      <g transform={`translate(442 265) rotate(${angle})`}>
        <rect x="-217" y="0" width="434" height="10" rx="4" fill="#24615f"/>
        {motion&&Array.from({length:6},(_,i)=>{
          const at=p.seconds*i/5;
          if(at>s.t||s.a===0)return null;
          return <circle key={i} cx={-80+.5*s.a*at*at*scale} cy="-32" r="5" fill="#177b80"/>;
        })}
        <g transform={`translate(${offset} -32)`}>
          <rect x="-44" y="-32" width="88" height="64" rx="9" stroke="#9e5524" strokeWidth="3" fill="#f3ae5e"/>
          <path d="M-32 -19H30" stroke="#ffe0a6" strokeWidth="6" strokeLinecap="round"/>
        </g>
      </g>
      {angle>1&&<path d={`M${end[0]-77} ${end[1]}A77 77 0 0 1 ${arc.join(" ")}`} fill="none" stroke={hot} strokeWidth="5"/>}
      {lab(end[0]+82,end[1]+3,approx(angle)+"°",hot,32)}
    </g>
    {forces&&<ForceDiagram center={center} s={s}/>}
    {forces?<g fontSize="27" fontWeight="600">
      {lab(133,503,"重力 G",ink,29)}{lab(327,503,"支持力 N",blue,29)}
      {plan.forceKey?<>{lab(530,503,"沿坡分量",hot,27)}{lab(752,503,"垂直分量","#7f648e",27)}</>:lab(600,503,"虚线为重力分量",hot,28)}
      {lab(457,542,"沿坡 "+approx(s.parallel)+" N    ·    支持力 "+approx(s.support)+" N",ink,26)}
    </g>:lab(457,530,"斜面与水平面的夹角 θ",blue,31)}
    {motion&&<g data-panel="motion">
      {plan.scaleDistance && lab(735,94,"位移 "+fmtSI(s.distance)+" m",green,26)}
      {previousTrial&&<g data-trial-compare="">
        <rect x="602" y="115" width="290" height="135" rx="18" fill="white"/>
        {lab(747,153,p.seconds+" s 末速度",ink,27)}
        {lab(747,193,p.degrees[prev]+"°    "+approx(lastVelocity)+" m/s",blue,29)}
        {lab(747,231,p.degrees[target]+"°    "+approx(s.v)+" m/s",hot,29)}
      </g>}
      {lab(144,144,"t = "+s.t.toFixed(2)+" s",green,32)}
      {lab(144,202,(reviewed?"瞬时 ":"v = ")+s.v.toFixed(1)+" m/s",hot,reviewed?28:32)}
      <rect x="36" y="225" width="216" height="9" rx="4" fill="#c2dbd8"/>
      <rect x="36" y="225" width={216*fraction} height="9" rx="4" fill={green}/>
    </g>}
    {board?<DerivationBoard rows={rows} beat={active} age={reviewed?Math.max(23,age):age}/>:
      <g transform="translate(937 0)" data-panel="angle-scale">
        <rect width="743" height="560" fill="#f5efe4" rx="26"/>
        {lab(371,75,"倾角对比",ink,41)}
        {p.degrees.map((d:number,i:number)=>{
          const y=117+i*104;
          return <g key={i} opacity={i<=state.shown?1:.18}>
            <rect x="35" y={y} width="673" height="88" rx="18" fill={i===target?"white":"#ece6da"}/>
            {lab(136,y+56,d===0?"水平":d+"°",i===target?hot:ink,36)}
            <rect x="242" y={y+34} width={Math.max(4,(i===target?angle:d)*6.5)} height="20" rx="9" fill={i===target?hot:green}/>
          </g>})}
      </g>}
  </svg>;
}

function FlightLab({state,age,duration,line}:{state:PanelState;age:number;duration:number;line:string}){
  const {plan,beat,target,prev}=state,p=plan.params;
  const start=plan.continuity?.start.t??0, goal=p.times[target];
  const from=beat?p.times[prev]:start;
  const t=from+(goal-from)*Math.min(1,age/Math.max(1,Math.min(70,duration*(plan.syncClock?.includes(beat) ? .42 : .64))));
  const {height:h,g,speed:v,mass:m}=p;
  const x=v*t,y=g*t*t/2,vy=g*t,pe=m*g*Math.max(0,h-y),ke=m*(v*v+vy*vy)/2;
  const scale=Math.min(344/h,470/(v*Math.sqrt(2*h/g)));
  const top=117,ground=top+h*scale, bx=200, ox=332, cy=top+y*scale,cx=ox+x*scale;
  const blue="#1869ac",orange="#bf4a1f",ink="#183849",green="#087561",white="#f9fcff",light="#bde3dc";
  const guide=!!plan.equalHeight, memory=!!plan.traceHistory, focus=!!plan.guided;
  const compare=guide && t>0, landed=Math.abs(y-h)<1e-5;
  const forceView=plan.forceKey && landed && /受重力|受力|重力作用/.test(line);
  const energy=plan.links?.includes("energy"), velocity=plan.links?.includes("velocity");
  const horizontal=/水平|平抛/.test(line) && !/谁/.test(line);
  const pts=Array.from({length:61},(_,i)=>{const a=t*i/60;return [ox+v*a*scale,top+g*a*a*scale/2].join(",")}).join(" ");
  const text=(x:number,y:number,msg:string,color=ink,size=30,anchor:"start"|"middle"|"end"="start")=>
    <text x={x} y={y} fontSize={size} fontWeight="600" fill={color} textAnchor={anchor}>{msg}</text>;
  const dot=(X:number,Y:number,color:string)=><g>
    <circle cx={X} cy={Y} r={18} fill={color} stroke="white" strokeWidth={4}/>
    <circle cx={X-5} cy={Y-6} r={5} fill="white" opacity={.55}/>
  </g>;
  const fmt=fmtSI;
  return <svg data-subject-animation="projectile" data-target={target} data-t={t} data-x={x} data-y={y}
      data-free-y={(cy-top)/scale} data-pe={pe} data-ke={ke} data-vy={vy} data-guide={String(guide)}
      data-focus={String(focus)} data-memory={String(memory)} data-experiment={p.experiment}
      viewBox="0 0 1680 560" width="1680" height="560"
      style={{position:"absolute",left:120,top:282,fontFamily:"Microsoft YaHei, sans-serif"}}>
    <rect width="944" height="560" fill="#eaf3f4" rx="26"/>
    {text(35,56,"● 自由落体",blue,30)}
    {text(268,56,"● 水平抛出",orange,30)}
    <rect x="672" y="16" width="247" height="57" rx="22" fill="#d1e9e4"/>
    {text(795,56,"t = "+t.toFixed(2)+" s",green,34,"middle")}
    {[0,.25,.5,.75,1].map(a=><g key={a}>
      <path d={"M114 "+(top+a*h*scale)+"H891"} stroke="#afc7cc" strokeDasharray="6 8" strokeWidth="2"/>
      {h*scale>=240||a===0||a===1?text(100,top+a*h*scale+9,fmt(h*(1-a))+" m","#49616d",25,"end"):null}
    </g>)}
    <rect x={115} y={ground+17} width="784" height="10" rx="5" fill="#70958d"/>
    <path d={"M"+bx+" "+top+"V"+cy} fill="none" stroke={blue} strokeWidth="5" strokeDasharray="7 7"/>
    <polyline points={pts} fill="none" stroke={orange} strokeWidth="5" strokeLinejoin="round"/>
    {memory&&plan.continuity?.history.filter(u=>u>0&&u<t-.06).map(u=>{
      const Y=top+g*u*u*scale/2,X=ox+v*u*scale;
      return <g key={u}><path d={"M"+bx+" "+Y+"H"+X} stroke="#66858c" strokeDasharray="4 7" strokeWidth="3"/>
        {[bx,X].map(z=><circle key={z} cx={z} cy={Y} r={12} fill="white" stroke="#688993" strokeWidth={4}/>)}
        {text(X+24,Y-10,fmt(u)+" s 时","#49616d",25)}</g>
    })}
    {forceView&&<g data-panel="gravity">
      {(()=>{const u=Math.sqrt(h/g), Y=top+scale*h/2;
        return [bx,ox+scale*v*u].map(X=><g key={X}>
          <VectorArrow from={[X,Y]} to={[X,Y+84]} color={ink}/>
          <circle cx={X} cy={Y} r={10} stroke={ink} strokeWidth={3} fill="white"/>
          {text(X===bx?X+18:X-18,Y+48,"重力 mg",ink,24,X===bx?"start":"end")}
        </g>);
      })()}
      {text(885,144,"黑色箭头 · 空中受力",ink,26,"end")}
    </g>}
    {compare&&<path d={"M117 "+cy+" H889"} stroke={green} strokeWidth={5} strokeDasharray="12 7"/>}
    {velocity&&!landed&&<g>
      <VectorArrow from={[cx,cy]} to={[cx+Math.min(82,7*v),cy]} color={orange}/>
      {[bx,cx].map(z=><VectorArrow key={z} from={[z,cy]} to={[z,cy+Math.min(80,vy*5,ground+12-cy)]} color={blue}/>)}
    </g>}
    {dot(bx,cy,blue)}{dot(cx,cy,orange)}
    {text(38,536,compare?"同一时刻 · 下落 "+fmt(y)+" m":"起始高度 "+fmt(h)+" m",compare?green:ink,28)}
    {text(900,536,"g = "+fmt(g)+" m/s²   ·   每球 "+fmt(m)+" kg",ink,28,"end")}
    <g transform="translate(966 0)" data-panel="board">
      <rect width={714} height={560} rx={26} fill="#143f40"/>
      {text(36,59,focus?(landed?"触地前一刻":t===0?"观察起点":horizontal?"观察水平方向":"对照竖直方向"):"运动记录",white,36)}
      {text(672,58,"实验 "+p.experiment,light,26,"end")}
      <path d="M36 83H677" stroke="#52847c" strokeWidth="2"/>
      {plan.links?.includes("board")&&[["橙球水平位移","x = v₀ t",x],["两球下落距离","y = ½ g t²",y]].map(([label,eq,val],i)=>{
        const Y=101+i*105,lit=focus&&t>0&&i===(horizontal?0:1);
        return <g key={i}>
          {lit&&<rect x={22} y={Y-6} width={670} height={99} rx={14} fill="#235c56"/>}
          {text(38,Y+28,String(label),light,26)}
          {text(38,Y+76,String(eq),white,35)}
          {text(670,Y+73,fmt(Number(val))+" m","#ffdf89",40,"end")}</g>
      })}
      {velocity&&text(38,353,"橙球水平速度 "+fmt(v)+" m/s   ·   竖直向下 "+fmt(vy)+" m/s",white,26)}
      {energy&&(!focus||/能量|动能|势能|机械能/.test(line))?<g>
        {text(37,420,"橙球机械能   "+fmt(pe+ke)+" J",light,29)}
        <rect x={38} y={446} width={628} height={16} fill="#6acabb" rx={6}/>
        <rect x={38} y={446} width={628*ke/(pe+ke)} height={16} fill="#ffd18c" rx={6}/>
        {text(38,511,"动能 "+fmt(ke)+" J","#ffd18c",29)}
        {text(667,511,"势能 "+fmt(pe)+" J","#8ddcce",29,"end")}
      </g>:focus&&<g>
        <rect x={32} y={393} width={649} height={125} fill="#e2f4e9" rx={17}/>
        {text(58,437,landed?(forceView?"空中均只受重力 · 加速度相同":"结论"):t===0?"先预测":"观察提示",green,28)}
        {text(58,488,landed?"同高、竖直初速相同，同时落地":t===0?"水平初速会影响落地时间吗？":horizontal?"看橙球在水平方向前进了多远":"沿虚线比较两球的高度",ink,32)}
      </g>}
    </g>
  </svg>;
}

type Cue = {beat:number;target:number;shot?:string;write?:string};
const eased=(n:number)=>{const a=Math.min(1,Math.max(0,n));return a*a*(3-2*a)};
const mix=(a:number,b:number,q:number)=>a+(b-a)*q;

// Camera transforms only the experiment. Text, clock and teacher stay in screen space.
function railCamera(shot:string,a:number,b:number){
  const gap=b-a;
  const zoom=Math.min(880/(gap+152),shot==="impact"?1.83:shot==="pair"?1.44:shot==="follow"?1.24:1);
  const mid=(a+b)/2;
  const aim=shot==="wide"?490:shot==="follow"?mix(a,mid,.76):mid;
  const room=455/zoom-gap/2-76;
  return {zoom,aim:Math.max(mid-room,Math.min(mid+room,aim))};
}

type ChalkRow={key:string;label:string;value:string;accent?:boolean};
// Deterministic masked strokes, so a seek or a re-render produces the same writing.
function ChalkBoard({rows,prior,age,mark,topic}:{topic?:string;rows:ChalkRow[];prior:string[];age:number;mark:boolean}){
  const newRows=rows.filter(r=>!prior.includes(r.key));
  return <g transform="translate(1004 0)" data-panel="board">
    <rect width="676" height="560" fill="#123d3c" rx="25"/>
    <text x="38" y="58" fill="#cef0df" fontSize="32" fontWeight="bold">随堂推导</text>
    <text x="637" y="56" fill="#b9dacd" textAnchor="end" fontSize="26">{topic??"向右为正 →"}</text>
    <path d="M37 82H638" stroke="#59847c" strokeWidth="2"/>
    {rows.map((row,i)=>{
      const index=newRows.indexOf(row),Y=105+139*i;
      const frame=index<0?100:age-index*19;
      const q=eased(frame/32),w=Math.min(594,Math.max(240,row.value.length*26));
      const highlight=eased((frame-32)/16);
      return <g key={row.key} transform={"translate(40 "+Y+")"} data-step={row.key} data-written={q}>
        <text y="25" fill="#a8d7c7" fontSize="27" opacity={eased(frame/8)}>{row.label}</text>
        <svg y="30" width={(w+8)*q} height="76" overflow="hidden">
          <text y="55" fontFamily="KaiTi, Microsoft YaHei, sans-serif" fontWeight="bold" fontSize={row.value.length>23?32:39}
             textLength={w} lengthAdjust="spacingAndGlyphs" fill={row.accent?"#ffe09a":"#f5fff9"}>{row.value}</text>
        </svg>
        {q>0&&q<1&&<path d={"M"+w*q+" 80l19 -26"} stroke="#fff1bc" strokeWidth="9" strokeLinecap="round"/>}
        {row.accent&&!(mark&&row.key.startsWith("solve"))&&<path d={"M0 104 Q"+(w/2)+" 95 "+w+" 103"} stroke="#ffce71" fill="none" strokeWidth="4"
             pathLength="1" strokeDasharray="1" strokeDashoffset={1-highlight}/>}
        {mark&&row.key.startsWith("solve")&&<ellipse cx={w/2} cy={70} rx={w/2+17} ry={33} pathLength="1" strokeDasharray="1"
             strokeDashoffset={1-highlight} fill="none" strokeWidth="4" stroke="#ffcf86"/>}
      </g>
    })}
  </g>
}

function cartRows(p:Record<string,any>,mode:string,detail:boolean):ChalkRow[]{
  const {m1:a,m2:b,speed:u}=p, mom=a*u, m=a+b,F=fmtSI;
  const init={key:"init",label:"甲车 · 向右",value:"m₁ = "+F(a)+" kg   u₁ = "+F(u)+" m/s"};
  const rest={key:"rest",label:"乙车 · 静止",value:"m₂ = "+F(b)+" kg   u₂ = 0"};
  const law={key:"law",label:"系统动量守恒",value:"m₁u₁ + m₂u₂ = (m₁+m₂)v"};
  const sub={key:"sub",label:"代入质量与初速度",value:F(a)+"×"+F(u)+" + "+F(b)+"×0 = "+F(m)+"v"};
  const solve={key:"solve",label:"共同速度 · 向右",value:"v = "+F(mom)+" ÷ "+F(m)+(Math.abs(mom/m-Number(F(mom/m)))<1e-8?" = ":" ≈ ")+F(mom/m)+" m/s",accent:true};
  const check={key:"verify",label:"碰后动量 · 与碰前相同",value:"p = "+F(m)+" × "+F(mom/m)+(Math.abs(mom-m*Number(F(mom/m)))<1e-8?" = ":" ≈ ")+F(mom)+" kg·m/s",accent:true};
  if(mode==="verify")return [sub,solve,check];
  if(mode==="solve")return [law,sub,solve];
  if(mode==="substitute")return [law,sub];
  if(mode==="law")return [{key:"impulse",label:"研究对象 · 两车整体",value:"外力冲量  Iₓ = 0"},law,
    ...(detail?[{key:"zero",label:"乙车初动量为零",value:"m₂u₂ = "+F(b)+" × 0 = 0",accent:true}]:[])];
  return [init,rest,...(mode==="ask"?[{key:"ask",label:"先预测",value:"粘合后，v = ？",accent:true}]:[])];
}

function CartLab({state,age,duration}:{state:PanelState;age:number;duration:number}){
  const {plan,beat,target}=state,p=plan.params,action=plan.actions[beat],last=plan.actions[beat-1]??plan.continuity;
  const shot=action.shot||"wide",mode=action.write||"setup",prev=last?.shot||"wide";
  const times=plan.cueTimes??p.times;
  const start=beat?times[beat-1]:plan.continuity?.start.t??0,goal=times[target];
  const finish=plan.syncClock?.includes(beat) ? .41 : .68;
  const t=mix(start,goal,Math.min(1,age/Math.max(1,duration*finish)));
  const u=p.speed,v=p.m1*u/(p.m1+p.m2),joined=t>=1,shift=v*Math.max(0,t-1);
  const x1=u*Math.min(1,t)+shift,x2=u+shift,v1=joined?v:u,v2=joined?v:0;
  const unit=480/(u+v),a=172+x1*unit,b=324+x2*unit;
  const before=railCamera(prev,a,b),after=railCamera(shot,a,b);
  const k=eased(age/Math.min(42,duration*.38)),z=mix(before.zoom,after.zoom,k),aim=mix(before.aim,after.aim,k)-
    (plan.reference&&shot==="pair"?Math.min(170,shift*unit*.65):0);
  const margin=490-Math.max(aim-a+76,b+76-aim)*z;
  // Reserve headroom for the label inside the moving camera viewport.
  const close=eased((z-1.42)/.38), arrowY=mix(-71,-62,close);
  const speedY=mix(-86,-74,close), speedFont=mix(23,17,close);
  const solved=mode==="solve"||mode==="verify",F=fmtSI;
  const ink="#18384c",red="#b94922",blue="#175997",green="#0a7364";
  const label=(x:number,y:number,msg:string,size=28,c=ink)=><text x={x} y={y} fontSize={size} fontWeight="600" fill={c} textAnchor="middle">{msg}</text>;
  const cart=(X:number,d:number,second:boolean)=><g transform={"translate("+X+" 0)"}>
    <rect x="-76" y="10" width="152" height="15" rx="4" fill="#394957"/>
    <rect x="-70" y="-49" width="140" height="65" rx="12" fill={second?"#347bb9":"#dd642b"}/>
    <path d="M-59 -43H58" stroke="white" opacity=".38" strokeWidth="4"/>
    {label(0,-6,(second?"乙  ":"甲  ")+F(second?p.m2:p.m1)+" kg",23,"white")}
    {[-43,43].map(offset=><g key={offset} transform={"translate("+offset+" 33) rotate("+(d*unit/17*180/Math.PI)+")"}>
      <circle r="17" fill="#293d4b"/><circle r="10" fill="#afbec3"/><path d="M-9 0H9M0 -9V9" stroke="#475c66" strokeWidth="4"/>
    </g>)}
  </g>;
  const detailed=!!plan.detail&&mode==="law"&&last?.write==="law";
  const rows=cartRows(p,mode,detailed),prior=(beat>0||plan.continuity?.previous!=null)&&last?cartRows(p,last.write||"setup",false).map(r=>r.key):[];
  const names:Record<string,string>={wide:"全景",follow:"跟随甲车",impact:"碰撞特写",pair:"双车跟拍"};
  return <svg data-subject-animation="collision" data-t={t} data-target={target} data-x1={x1} data-x2={x2}
    data-v1={v1} data-v2={v2} data-shot={shot} data-zoom={z} data-aim={aim} data-margin={margin} data-write={mode}
    data-reference={String(!!plan.reference)} data-ring={String(!!plan.ring)} data-detail={String(!!plan.detail)}
    viewBox="0 0 1680 560" width="1680" height="560" style={{position:"absolute",left:120,top:282,fontFamily:"Microsoft YaHei, sans-serif"}}>
    <rect width="980" height="560" rx="25" fill="#eaf3f4"/>
    {label(143,56,names[shot]+"  ×"+z.toFixed(2),27,green)}
    {label(484,56,joined?"碰后 · 粘合运动":"碰前 · 光滑水平轨道",31)}
    <rect x="736" y="17" width="215" height="55" rx="25" fill="#cfeae5"/>
    {label(843,55,"t = "+t.toFixed(2)+" s",30,green)}
    <svg x="0" y="83" width="980" height="336" overflow="hidden">
      <g transform={"translate(490 178) scale("+z+") translate("+(-aim)+" 0)"}>
        {Array.from({length:34},(_,i)=><g key={i} transform={"translate("+((i-6)*48)+" 0)"}>
          <path d="M0 -138V51" stroke="#dae7e8" strokeWidth="2"/>
          <path d="M0 58V70" stroke="#72959d" strokeWidth="3"/>
        </g>)}
        <path d="M-300 53 H1450" stroke="#4b6a75" strokeWidth="6"/>
        {plan.reference&&joined&&<path d={"M"+(248+u*unit)+" -48V82"} stroke="#177563" strokeWidth="3" strokeDasharray="5 5"/>}
        {cart(a,x1,false)}{cart(b,x2-u,true)}
        {!joined&&<><VectorArrow from={[a-53,arrowY]} to={[a+55,arrowY]} color={red}/>
          {label(a,speedY,F(u)+" m/s",speedFont,red)}{label(b,-69,"静止",22,blue)}</>}
        {joined&&<><rect x={a+68} y="2" width="16" height="24" rx="4" fill="#ffda64"/>
          <VectorArrow from={[a-22,-66]} to={[b+22,-66]} color={green}/>
          {label(a+76,-76,solved?"v = "+F(v)+" m/s":"共同速度 v",mix(20,17,close),green)}</>}
        {!joined&&b-a>249&&<g><path d={"M"+(a+76)+" -20H"+(b-76)} stroke="#7f9b9e" strokeDasharray="5 5" strokeWidth="3"/>
          {label((a+b)/2,-32,F(x2-x1)+" m",23)}</g>}
      </g>
    </svg>
    {plan.reference&&joined&&shot==="pair"&&<g>
      <rect x="202" y="376" width="576" height="41" rx="14" fill="#d6eae3"/>
      {label(490,406,"碰撞点起算   ·   向右移动 "+F(shift)+" m",27,green)}
    </g>}
    <path d="M32 418H948" stroke="#bed4d6" strokeWidth="2"/>
    {label(149,476,"系统动量",30,ink)}
    <rect x="270" y="450" width="436" height="23" rx="7" fill="#347bb9"/>
    <rect x="270" y="450" width={436*v1/u} height="23" rx="7" fill="#dd642b"/>
    {label(830,475,mode==="verify"?F(p.m1*u)+" kg·m/s":"甲 + 乙",28,ink)}
    {!joined&&plan.colorKey?<g data-panel="legend">
      {label(341,528,"● 甲车动量",27,red)}
      {label(638,528,"● 乙车动量",27,blue)}
    </g>:label(486,528,joined?"甲、乙速度相同  ·  总动量不变":"橙色代表甲车动量  ·  蓝色代表乙车动量",26,green)}
    <ChalkBoard rows={rows} prior={prior} age={age} mark={!!plan.ring}/>
  </svg>;
}

type LessonCue = Cue & {mark?:string};
type DirectedModel = "lapse"|"linear"|"spring";
type Point = {x:number;y:number};
const clamp01=(n:number)=>Math.max(0,Math.min(1,n));
function axisData(plan:SubjectAnimation){
  const p=plan.params,geo=plan.director==="lapse";
  const xs:number[]=geo?p.heights:p.labels.map(Number);
  const a=geo?-p.rate/100:(p.values[1]-p.values[0])/xs[1],b=geo?p.baseTemp:p.values[0];
  return {xs,a,b,at:(x:number)=>a*x+b};
}

// Frame the active anchor without moving the board, legend or captions.
function teachingCamera(shot:string,point:Point){
  const z=shot==="focus"?1.13:shot==="track"?1.065:1;
  return {z,dx:(1-z)*Math.min(530,Math.max(305,point.x)),dy:(1-z)*Math.min(230,Math.max(218,point.y))};
}

function teachingRows(model:DirectedModel,x:number,y:number,a:number,b:number,step:string,expanded:boolean):ChalkRow[]{
  const f=fmtSI,geo=model==="lapse",math=model==="linear";
  const rate=f(-100*a),val=f(x),out=f(y),base=f(b),factor=f(a);
  const plus=b<0?" − "+f(-b):" + "+base;
  const formula=geo?"T = "+base+" − h ÷ 100 × "+rate:math?"y = "+factor+"x"+plus:"F = k × Δx";
  const known=geo?"每升高 100 m 降 "+rate+" ℃":math?"斜率 k = "+factor:"劲度系数 k = "+factor+" N/cm";
  const sub=geo?val+" ÷ 100 × "+rate+" = "+f(-a*x):math?"y = "+factor+" × "+val+plus:"Δx = "+val+" cm";
  const answer=geo?"T = "+base+" − "+f(-a*x)+" = "+out+" ℃":math?"y = "+f(a*x)+plus+" = "+out:"F = "+factor+" × "+val+" = "+out+" N";
  const label=geo?"计算降温量 · ℃":math?"代入 x = "+val:"代入伸长量";
  const rows:ChalkRow[]=[{key:"rule",label:known,value:formula}];
  if(step!=="rule"||x===0)rows.push({key:"input-"+val,label,value:sub});
  if(step==="solve"||expanded||x===0)rows.push({key:"solve-"+val,label:geo?"估算气温":math?"计算函数值":"弹力大小",value:answer,accent:true});
  return rows;
}

function DirectedLab({state,age,duration,previous,range}:{state:PanelState;age:number;duration:number;previous?:SubjectAnimation;range?:number[]}){
  const {plan,beat,target,prev}=state,model=plan.director!,geo=model==="lapse",math=model==="linear";
  const {xs,a,b,at}=axisData(plan),last=xs[xs.length-1],cue=plan.actions[beat],prior=plan.actions[Math.max(0,beat-1)];
  const old=previous?.director===model?axisData(previous):null;
  const compare=!!(plan.comparePrior&&old&&old.xs.includes(xs[target])&&target>0);
  const span=Math.max(1,Math.min(76,duration*(plan.syncClock?.includes(beat) ? .36 : .62)));
  const u=eased(age/span),x=mix(xs[prev],xs[target],u),y=at(x),f=fmtSI;
  const hi=Math.max(1,at(last),b,...(range||[])),lo=Math.min(0,b,at(last),...(range||[]));
  const pos=(h:number,v:number):Point=>geo?{x:155+594*h/last,y:323-238*h/last}:
    math?{x:141+h/last*630,y:339-260*(v-lo)/(hi-lo)}:{x:322,y:169+148*h/last};
  const point=pos(x,y),cam=teachingCamera(cue.shot||"wide",point),priorCam=teachingCamera(prior.shot||"wide",pos(xs[prev],at(xs[prev])));
  const pan=eased(age/Math.max(1,Math.min(38,duration*.34))),z=mix(priorCam.z,cam.z,pan);
  const dx=mix(priorCam.dx,cam.dx,pan),dy=mix(priorCam.dy,cam.dy,pan);
  const current=xs[target],result=at(current),step=cue.write||"rule",mark=cue.mark||"none";
  const rows=teachingRows(model,current,result,a,b,step,!!plan.expandSteps?.includes(beat));
  const recent=beat?["rule"]:[];
  const ink="#173950",green="#087866",hot="#bb491f",blue="#23629a";
  const label=(X:number,Y:number,msg:string,size=26,c=ink,anchor:"start"|"middle"|"end"="middle")=>
    <text x={X} y={Y} fontSize={size} fontWeight="600" fill={c} textAnchor={anchor}>{msg}</text>;
  const seg=(X:number,Y:number,A:number,B:number,c:string,w=3,d?:string)=>
    <line x1={X} y1={Y} x2={A} y2={B} stroke={c} strokeWidth={w} strokeLinecap="round" strokeDasharray={d}/>;
  const guide=mark==="guide"||plan.guideSteps?.includes(beat);
  const diff=compare&&old?f(old.at(current)):"";
  const tag=geo?"相对高度 h":math?"自变量 x":"伸长量 Δx";
  const unit=geo?" m":math?"":" cm",outUnit=geo?" ℃":math?"":" N";
  const same=geo?"同高度":math?"x = "+f(current):"伸长 "+f(current)+" cm";
  const readout=geo?"气温 T":math?"函数值 y":"弹力 F";
  const highlight=eased((age-10)/26);
  const graph=(v:number)=>pos(v,at(v));
  const Y0=pos(0,0).y;
  const h=point.y-63;
  return <svg data-subject-animation={plan.component} data-director={model} data-target={target}
      data-x={x} data-y={y} data-zoom={z} data-mark={mark} data-write={step} data-shot={cue.shot}
      data-guide={String(!!guide)} data-comparison={String(compare)} data-result={result}
      data-solved={String(rows.some(r=>r.key.startsWith("solve-")))}
      viewBox="0 0 1680 560" width="1680" height="560" style={{position:"absolute",left:120,top:282,fontFamily:"Microsoft YaHei, sans-serif"}}>
    <rect width="980" height="560" rx="26" fill={geo?"#e6f2f0":math?"#ebf2fa":"#edf3f3"}/>
    <svg x="0" y="0" width="980" height="406" overflow="hidden">
      <g transform={"translate("+dx+" "+dy+") scale("+z+")"}>
      {geo?<g data-panel="mountain">
        <path d="M-100 374 L84 261 172 293 363 145 492 230 654 104 818 260 1070 160 V470 H-100Z" fill="#c6dfd8"/>
        <path d="M-40 402 L155 323 749 85 1050 354 V440 H-40Z" fill="#488679"/>
        <path d="M749 85L1050 354V440H627L683 272Z" fill="#27625d"/>
        <path d="M615 139L749 85 846 172 759 146 721 174 695 137Z" fill="#d2e7df"/>
        {xs.map(v=><g key={v}>{label(graph(v).x,graph(v).y-35,f(v)+" m",25,ink)}</g>)}
        {seg(155,323,749,85,"#e3f2d5",5,"9 12")}{seg(155,323,point.x,point.y,"#ffbe56",9)}
        {guide&&seg(83,point.y,point.x,point.y,green,4,"9 6")}
        {label(434,357,"山脚  "+f(b)+" ℃",30,"white")}
      </g>:math?<g data-panel="axes">
        {Array.from({length:9},(_,i)=>seg(133,79+i*32.5,855,79+i*32.5,"#d1dfe9",2)).map((el,i)=><g key={i}>{el}</g>)}
        {seg(100,Y0,858,Y0,ink,4)}{seg(141,350,141,54,ink,4)}
        {label(879,Y0+8,"x",30)}{label(174,65,"y",28)}
        {xs.map((v,i)=><g key={v}>
          {seg(graph(v).x,79,graph(v).x,339,"#c0d3de",2,"4 7")}
          {label(graph(v).x,373,f(v),26)}
          {i<target&&<>{seg(graph(v).x,graph(v).y,graph(v).x,Y0,green,2,"6 7")}
            <circle cx={graph(v).x} cy={graph(v).y} r={8} fill={green}/></>}
        </g>)}
        {compare&&old&&<g>
          {seg(141,pos(0,old.b).y,point.x,pos(x,old.at(x)).y,"#738694",4,"10 8")}
          <circle cx={point.x} cy={pos(x,old.at(x)).y} r={8} fill="#738694"/>
        </g>}
        {seg(141,graph(0).y,point.x,point.y,blue,7)}
        {guide&&<>{seg(141,point.y,point.x,point.y,hot,3,"7 7")}{seg(point.x,point.y,point.x,Y0,hot,3,"7 7")}</>}
        {label(115,point.y+8,f(y),26,hot,"end")}
      </g>:<g data-panel="spring">
        <rect x="177" y="40" width="290" height="19" rx="5" fill="#3c5965"/>
        <path d={"M322 59 L322 68 "+Array.from({length:21},(_,i)=>"L"+(i===20?322:i%2?354:290)+" "+(68+(i+1)*(h-15)/21)).join(" ")+" L322 "+point.y}
          stroke="#24667f" strokeWidth="7" strokeLinejoin="round" fill="none"/>
        {seg(185,169,465,169,"#778c94",3,"6 7")}
        {label(165,177,"原长",24,ink,"end")}
        {xs.map(v=><g key={v}>{seg(466,pos(v,0).y,488,pos(v,0).y,ink,3)}
          {label(506,pos(v,0).y+7,f(v)+" cm",23,ink,"start")}</g>)}
        {seg(480,169,480,317,ink,3)}
        {guide&&<>{seg(point.x,point.y,480,point.y,hot,4,"8 6")}{seg(440,169,440,point.y,hot,6)}</>}
        <rect x="277" y={point.y+8} width="90" height="23" rx="8" fill="#36536a"/>
        {y>0&&<VectorArrow from={[237,point.y]} to={[237,point.y-120*y/hi]} color={hot}/>}
        {label(738,83,"弹力大小",28)}
        <rect x="686" y="110" width="104" height="208" rx="12" fill="#d1e4e6"/>
        <rect x="686" y={318-208*y/hi} width="104" height={208*y/hi} rx="10" fill={green}/>
        {compare&&old&&<g>
          {seg(659,318-208*old.at(x)/hi,812,318-208*old.at(x)/hi,"#ba5718",4,"7 5")}
          {label(824,326-208*old.at(x)/hi,"前 "+f(old.at(x))+" N",22,hot,"start")}
        </g>}
        {label(738,358,f(y)+" N",30,green)}
        {label(138,89,"弹性限度内",23,ink)}
      </g>}
      <circle cx={point.x} cy={point.y} r="14" fill="#ef722f" stroke="white" strokeWidth="5"/>
      {mark==="circle"&&<circle cx={point.x} cy={point.y} r={25} fill="none" stroke={hot} strokeWidth="4"
       pathLength="1" strokeDasharray="1" strokeDashoffset={1-highlight}/>}
      </g>
    </svg>
    <rect y="406" width="980" height="154" rx="22" fill="#d9eae8"/>
    {label(247,461,tag+" = "+f(x)+unit,32,ink)}
    {label(723,461,readout+" = "+f(y)+outUnit,33,hot)}
    {mark==="underline"&&seg(592,475,592+262*highlight,475,hot,4)}
    {math&&compare&&plan.lineKey&&old&&u>=.999?<g data-panel="legend">
      {seg(35,519,92,519,"#667987",5,"9 7")}
      {label(107,529,"y = "+f(old.a)+"x "+(old.b<0?"− ":"+ ")+f(Math.abs(old.b))+"   →   "+diff,28,ink,"start")}
      {seg(500,519,557,519,blue,5)}
      {label(572,529,"y = "+f(a)+"x "+(b<0?"− ":"+ ")+f(Math.abs(b))+"   →   "+f(result),28,blue,"start")}
    </g>:label(490,526,compare&&u>=.999?same+(math?"  ·  虚线 ":"  ·  上一幕 ")+diff+outUnit+(math?"    实线 ":"    本幕 ")+f(result)+outUnit:
      geo?"本例假设  ·  每上升 100 m 降温 "+f(-a*100)+" ℃":math?"横坐标每增加 1，函数值变化 "+f(a):"伸长量以厘米计   ·   劲度系数 "+f(a)+" N/cm",27,green)}
    <ChalkBoard rows={rows} prior={recent} age={age} mark={mark==="circle"||!!plan.ring}
      topic={geo?"气温估算":math?"一次函数":"胡克定律"} />
  </svg>;
}

function SubjectMovie({scene,plan,previous,range}:{scene:SpecScene;plan:SubjectAnimation;previous?:SubjectAnimation;range?:number[]}) {
  const f=useCurrentFrame(), p=plan.params, kind=plan.component;
  const cues=plan.actions.map(a=>scene.beats?.[a.beat]?.atFrames);
  if(!cues.every(Number.isFinite)) return null;
  const starts=cues as number[];
  const k=Math.max(0,starts.filter(t=>f>=t).length-1);
  const target=plan.actions[k].target, prev=plan.actions[Math.max(0,k-1)].target;
  const t0=starts[k],t1=starts[k+1]??(scene.frames||t0+90);
  const u=Math.min(1,Math.max(0,(f-t0)/Math.max(1,Math.min(75,(t1-t0)*.62))));
  const q=u*u*(3-2*u);
  const shown=Math.max(...plan.actions.slice(0,k+1).map(a=>a.target));
  const state={plan,target,prev,shown,q,beat:k};
  if(plan.director)return <DirectedLab state={state} age={Math.max(0,f-t0)} duration={t1-t0} previous={previous} range={range}/>;
  if(kind==="collision")return <CartLab state={state} age={Math.max(0,f-t0)} duration={t1-t0}/>;
  if(kind==="projectile")return <FlightLab state={state} age={Math.max(0,f-t0)} duration={t1-t0} line={scene.beats?.[k]?.say||""}/>;
  if(kind==="incline")return <InclineLab state={state} age={Math.max(0,f-t0)} duration={t1-t0}
      question={/[?？]|先猜|先想/.test(scene.beats?.[k]?.say||"")}
      acceleration={/加速度|牛顿第二/.test((scene.heading||"")+scene.beats?.map(b=>b.say).join(""))}/>;
  if(kind==="shadow")return <svg data-subject-animation={kind} data-target={target}
      viewBox="0 0 1680 560" width="1680" height="560"
      style={{position:"absolute",left:120,top:282,fontFamily:"Microsoft YaHei, sans-serif"}}>
    <PoleProjection {...state}/><LinkedPanel {...state}/>
  </svg>;
  if(kind==="rain"){
    const [a,b,c,d]=starts,end=scene.frames||d+90;
    return <OrographicRain east={p.windFrom==="east"} times={[a,b,c,c+Math.round((d-c)*.16),c+Math.round((d-c)*.43),d,d+Math.round((end-d)*.27),d+Math.round((end-d)*.81)]}/>;
  }
  const sea="#13688c",green="#107967",ink="#19394c",accent="#b24a1d",soft="#e6f2f2";
  const label=(x:number,y:number,text:string,color=ink,size=38)=>
    <text x={x} y={y} textAnchor="middle" fill={color} fontSize={size} fontWeight="600">{text}</text>;
  const box=(x:number,y:number,w:number,h:number,fill:string,r=20)=>
    <rect x={x} y={y} width={w} height={h} fill={fill} rx={r}/>;
  const line=(x:number,y:number,x2:number,y2:number,color:string,w=5)=>
    <line x1={x} x2={x2} y1={y} y2={y2} stroke={color} strokeWidth={w} strokeLinecap="round"/>;
  let art:React.ReactNode=null;
  if(kind==="altitude"){
    const hs:number[]=p.heights,last=hs[hs.length-1],h=hs[prev]+(hs[target]-hs[prev])*q;
    const px=92+810*h/last,py=469-370*h/last;
    const temp=(m:number)=>Number((p.baseTemp-p.rate*m/100).toFixed(1))+" ℃";
    art=<><path d="M0 508L902 99 1180 406 1180 560H0Z" fill="#44867e"/>
      <path d="M902 99L1180 406V560H829L873 307Z" fill="#295b5b"/>
      <path d="M902 99L1010 218 910 172 878 207 807 174 761 165Z" fill="#8fb9aa"/>
      {line(92,469,px,py,"#ffb950",10)}
      {hs.map((v,i)=><g key={i}>{label(92+810*v/last,427-370*v/last,v+" m",ink,28)}</g>)}
      <circle cx={px} cy={py} r="18" stroke="white" strokeWidth="7" fill={accent}/>
      {label(310,98,"相对高度  "+Math.round(h)+" 米",sea,43)}
      {label(310,192,temp(h),accent,76)}
      {box(1180,0,500,560,"#f4efe5")}
      {label(1430,71,"每上升 100 米",ink,38)}
      {label(1430,139,"约降 "+p.rate+" ℃",green,43)}
      {hs.map((v,i)=>i<=shown&&<g key={i} opacity={i===target&&i!==prev?q:1}>
        {box(1206,174+91*i,448,78,i===target?"white":"#ece8df")}
        {label(1430,226+91*i,v+" m   ·   "+temp(v),i===target?accent:ink,35)}</g>)}</>;
  } else if(kind==="latitude"){
    const deg=p.degrees[prev]+(p.degrees[target]-p.degrees[prev])*q;
    const angle=deg*Math.PI/180,x=1040-246*Math.cos(angle),y=280-246*Math.sin(angle);
    art=<><circle cx="1040" cy="280" r="246" fill={sea}/>
      {line(794,280,1286,280,"white")}{label(1120,268,"赤道","white",28)}
      {line(1040,280,x,y,"#ffe3a0",6)}
      {line(80,y,x,y,"#db8613",9)}<circle cx={x} cy={y} r="17" fill="#ffbe42"/>
      {label(384,382,"纬度 "+Math.round(deg)+"°",sea,52)}
      {label(384,467,"春秋分正午太阳高度 "+Math.round(90-deg)+"°",ink,35)}</>;
  } else if(kind==="bars"||kind==="trend"){
    const values:number[]=p.values,low=Math.min(0,...values),high=Math.max(0,...values);
    const x=(i:number)=>160+((i+.5)*1410/values.length),y=(v:number)=>430-318*(v-low)/(high-low||1);
    art=<>{label(158,55,"单位 · "+p.unit,sea,30)}
      {line(87,y(0),1590,y(0),ink,3)}
      {values.map((v,i)=>{
        const reveal=i===target&&plan.actions.findIndex(a=>a.target===i)===k?q:1;
        return <g key={i}>{label(x(i),514,p.labels[i],i===target?accent:ink,36)}
          {i<=shown&&<g>
          {kind==="bars"?box(x(i)-104,y(v*reveal),208,Math.max(1,y(0)-y(v*reveal)),i===target?accent:sea,12):
            <>{i>0&&line(x(i-1),y(values[i-1]),x(i-1)+(x(i)-x(i-1))*reveal,y(values[i-1]+(v-values[i-1])*reveal),sea,8)}
            <circle cx={x(i)} cy={y(v)} r={16*reveal} fill={i===target?accent:green}/></>}
          <g opacity={reveal}>{label(x(i),y(v)-25,String(v),i===target?accent:ink,46)}</g>
          </g>}</g>})}</>;
  } else {
    const labels:string[]=p.labels,step=520/labels.length;
    art=<>{labels.map((s,i)=>{
      const active=i===target,cy=20+(i+.5)*step;
      return i<=shown&&<g key={i} opacity={active&&i>0&&i!==prev ? .3+.7*q:1}>
        {i>0&&line(168,cy-step+35,168,cy-35,green,5)}
        <circle cx="168" cy={cy} r="36" fill={active?accent:green}/>
        {label(168,cy+13,String(i+1),"white",35)}
        {box(255,cy-54,1320,108,active?"white":"#d4e6e5")}
        {label(494,cy+15,s,active?accent:ink,40)}
        {label(804,cy+14,kind==="process"?"→":"│",green,43)}
        {label(1186,cy+16,p.details[i],ink,44)}
      </g>})}</>;
  }
  return <svg data-subject-animation={kind} data-target={target} viewBox="0 0 1680 560" width="1680" height="560"
    style={{position:"absolute",left:120,top:282,fontFamily:"Microsoft YaHei, sans-serif"}}>
    {plan.links?.length?<><rect width="1096" height="560" fill={soft} rx="26"/>
      <svg width="1096" height="560" viewBox="0 0 1680 560">{art}</svg>
      <LinkedPanel {...state}/></>:<>{box(0,0,1680,560,soft)}{art}</>}
  </svg>;
}


type SpecScene = {
  fitCaption?:boolean;
  animation?: SubjectAnimation;
  prediction?: {at: number; text: string};
  process?: {topic: "pore" | "salt" | "river" | "cycle" | "alveoli" | "diffusion" | "legs" | "team" | "meeting" | "chasing" | "working" | "dilution" | "area" | "meet" | "work" | "dilute"; index: number; states: string[]; question: string; numbers?: number[]; labels?: string[]};
  physicsDemo?: "lever" | "pulley" | "circuit";
  variant?: number;
  beats?: {say?: string; atFrames?: number; think?: number}[];
  voice: string;
  frames?: number;
  heading?: string;
  kicker?: string;
  blocks?: Block[];
};
export type LessonSpec = {
  title?: string;
  summary?: string;
  scenes?: SpecScene[];
  narration?: { id: string; text: string }[];
};

const X = 120;
const W = 1680;

// 学科图元的设计空间是 760 × VH（geometry/optics 也是），内容区有 1680。
// 图块宽必须等于 viewBox 宽再居中：给 900 宽的盒子配 760 宽的 viewBox 时，
// svg 会按高度等比缩放（`meet`），实际只画出 665–700px 宽、左右各留一条空白
// ——七个图元因此各自缩到不同大小。760 是设计空间的真实宽度，也是这一刻
// 能拿到的最大宽度（高度预算 480 刚好塞进 y=280→860）。
// 插图例外，它是要"看"的东西，直接铺满 W。
const FIG_W = 760;
const FIG_X = X + (W - FIG_W) / 2;
// 曲线按数据坐标绘制，可以比 760 宽的学科图元画得更开，避免图形缩在中间一条。
const WIDE_W = 1040;
const WIDE_X = X + (W - WIDE_W) / 2;

function textOf(block: Block): string {
  return String(block.text ?? block.value ?? "").trim();
}

function blockHeight(block: Block): number {
  switch (block.type) {
    case "text":
      return Math.min(260, 80 + Math.ceil(textOf(block).length / 38) * 44);
    case "formula":
      return 130;
    case "bullets":
      return 50 + (Array.isArray(block.items) ? block.items.length : 0) * 54;
    case "card":
      return 190;
    case "flow":
      return 80 + (Array.isArray(block.steps) ? block.steps.length : 0) * 96;
    case "table":
      return 90 + (Array.isArray(block.rows) ? block.rows.length : 0) * 56;
    case "chart":
      return 380;
    case "numberline":
      return 190;
    case "chemEq":
      return 150;
    case "geometry":
    case "solid":
    case "plot":
    case "force":
      return 480;
    case "circuit":
      // 电路缩放进固定 360px 区域：scene 1 的“文字+电路+卡片”才能装进 1080。
      return 360;
    case "optics":
      return 500;
    // 学科图元（2026-12-11）：高度就是它们在版面上占的纵向预算，和上面几种
    // 图元一样是"看起来合适"而不是"算出来"——改之前先出一帧看看再动。
    case "pedigree":
      return 440;
    case "particle":
      return 380;
    case "timeline":
      return 400;
    case "chinaMap":
      return 480;
    case "labeled":
      return 480;
    case "tree":
      return 400;
    case "venn":
      // 360 而不是 320：VennFigure 的 viewBox 高就是 360，预算比它小会让下一块
      // 从图里穿过去（svg 不会缩，它会越界压字）。
      return 360;
    case "illustration":
      // 500 = 独占一幕时能用的全部高度（从 y=280 到字幕带 860，留 80 余量），
      // 与 geometry/optics 同口径。宽图在这个盒子里才撑得开。
      return 500;
    case "column-arithmetic":
      return 380;
    default:
      return 120;
  }
}

/** 讲到别处时，非焦点块压到这个不透明度——还能读，但明显退到背景。 */
const DIM_TO = 0.52;
/** 渐变帧数：硬切观感像故障，8 帧（0.27s）刚好看不出来。 */
const DIM_RAMP = 8;

/**
 * 压暗：`dimSpans` 是 Python 按节拍算好的帧区间（`[[from, to], ...]`），
 * 这里只做渐变，不做"现在讲到哪一块"的判断——判断留在上游，渲染器继续当笨蛋消费者。
 */
function dimLevel(spans: unknown, frame: number): number {
  if (!Array.isArray(spans)) return 0;
  let level = 0;
  for (const span of spans) {
    if (!Array.isArray(span) || span.length < 2) continue;
    const from = Number(span[0]);
    const to = Number(span[1]);
    if (!Number.isFinite(from) || !Number.isFinite(to) || to <= from) continue;
    if (frame < from - DIM_RAMP || frame > to + DIM_RAMP) continue;
    const inn = interpolate(frame, [from, from + DIM_RAMP], [0, 1],
      {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
    const out = interpolate(frame, [to, to + DIM_RAMP], [1, 0],
      {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
    level = Math.max(level, Math.min(inn, out));
  }
  return level;
}

const Dimmed: React.FC<{spans: unknown; children: React.ReactNode}> = ({spans, children}) => {
  const frame = useCurrentFrame();
  const level = dimLevel(spans, frame);
  // 始终渲染这层 div：有/没有两套结构会让子节点重挂载，动画会闪一下。
  return <div style={{opacity: 1 - (1 - DIM_TO) * level}}>{children}</div>;
};

const BulletsAnimated: React.FC<{
  x: number; y: number; w: number; items: string[]; drawWindow?: unknown; delay?: number;
}> = ({x, y, w, items, drawWindow, delay = 0}) => {
  const frame = useCurrentFrame();
  const times = drawTimes(drawWindow, Math.max(items.length, 1));
  let active = -1;
  if (times && times.length) {
    for (let i = 0; i < times.length; i++) if (frame >= times[i]) active = i;
  }
  const ramp = interpolate(frame, [delay, delay + 14], [0, 1],
    {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
  return (
    <div style={{position: "absolute", left: x, top: y, width: w, opacity: ramp}}>
      {items.map((item, i) => {
        const k = times ? appearAt(frame, times[i]) : 1;
        if (k <= 0) return null;
        const hot = times !== null && active === i;
        return (
          <div key={i} style={{display: "flex", gap: 16, alignItems: "flex-start", marginBottom: 16,
            opacity: k, transform: `translateY(${(1 - k) * 8}px)`}}>
            <div style={{marginTop: 11, width: 12, height: 12, borderRadius: 6, flex: "0 0 auto",
              background: hot ? T.accent : "rgba(176,80,30,0.35)"}} />
            <div style={{font: `${hot ? 600 : 400} 31px/1.55 ${T.sans}`, color: hot ? T.ink : T.soft}}>
              {item}
            </div>
          </div>
        );
      })}
    </div>
  );
};

const ColumnArithmeticBlock: React.FC<{
  x: number; y: number; w: number; block: Block; delay: number;
}> = ({x, y, w, block, delay}) => {
  const frame = useCurrentFrame();
  const ramp = interpolate(frame, [delay, delay + 14], [0, 1],
    {extrapolateLeft: "clamp", extrapolateRight: "clamp"});
  const a = Array.from(String(block.a ?? "0"));
  const b = Array.from(String(block.b ?? "0"));
  const result = Array.from(String(block.result ?? "0"));
  const partials: Array<{value: string}> = Array.isArray(block.partials) ? block.partials : [];
  const columns = Math.max(a.length, b.length, result.length, 1);
  const cell = 70;
  const totalColumns = columns + 1;
  const grid = {display: "grid", gridTemplateColumns: `repeat(${totalColumns}, ${cell}px)`, justifyContent: "end"} as const;
  const digit = (value: string, hot = false): React.ReactNode => (
    <div key={value} style={{width: cell, height: 52, display: "flex", alignItems: "center", justifyContent: "center",
      font: `600 ${hot ? 36 : 34}px/1 ui-monospace, SFMono-Regular, Menlo, monospace`, color: hot ? T.accent : T.ink}}>
      {value}
    </div>
  );
  const rowCells = (digits: string[], hotIndex = -1): React.ReactNode[] => [
    ...Array.from({length: Math.max(totalColumns - digits.length, 0)}).map((_, i) => (
      <div key={`pad-${i}`} style={{width: cell, height: 52}} />
    )),
    ...digits.map((d, i) => digit(d, hotIndex === i)),
  ];
  const row = (digits: string[], hotIndex = -1): React.ReactNode => (
    <div style={grid}>{rowCells(digits, hotIndex)}</div>
  );
  const marks: Array<{column: number; text: string}> = [];
  const carries = Array.isArray(block.carries) ? block.carries : [];
  const borrows = Array.isArray(block.borrows) ? block.borrows : [];
  if (block.operator === "+") {
    carries.forEach((carry: unknown, pos: number) => {
      if (!carry) return;
      const col = columns - 1 - (pos + 1);
      if (col >= 0) marks.push({column: col, text: String(carry)});
    });
  } else if (block.operator === "-") {
    borrows.forEach((borrow: unknown, pos: number) => {
      if (!borrow) return;
      const col = columns - 1 - (pos + 1);
      if (col >= 0) marks.push({column: col, text: "·"});
    });
  }
  return (
    <Reveal x={x} y={y} w={w} delay={delay}>
      <div style={{display: "flex", justifyContent: "center", opacity: ramp}}>
        <div style={{position: "relative", background: "#fff", border: `1.5px solid ${T.rule}`,
          borderLeft: `6px solid ${T.accent}`, borderRadius: 12, padding: "16px 34px 20px",
          boxShadow: "0 8px 22px rgba(28,24,22,0.05)"}}>
          <div style={{...grid, position: "relative"}}>
            {Array.from({length: totalColumns}).map((_, i) => (
              <div key={`mark-cell-${i}`} style={{width: cell, height: 28, textAlign: "center",
                font: `700 18px/28px ui-monospace, monospace`, color: T.accent}}>
                {marks.find((m) => m.column === i - 1)?.text ?? ""}
              </div>
            ))}
          </div>
          <div style={{display: "grid", gridTemplateColumns: `repeat(${totalColumns}, ${cell}px)`, justifyContent: "end"}}>
            <div />
            {rowCells(a)}
          </div>
          <div style={{display: "grid", gridTemplateColumns: `repeat(${totalColumns}, ${cell}px)`, justifyContent: "end", alignItems: "center"}}>
            <div style={{width: cell, height: 52, display: "flex", alignItems: "center", justifyContent: "center",
              font: `600 30px/1 ${T.sans}`, color: T.ink}}>
              {block.operator === "×" ? "×" : String(block.operator ?? "+")}
            </div>
            {Array.from(b).map((d, i) => digit(d))}
          </div>
          {partials.map((partial, index) => (
            <div key={`partial-${index}`} style={{display: "flex", justifyContent: "flex-end"}}>
              <div style={{opacity: 0.72}}>{row(Array.from(String(partial.value ?? "")))}</div>
            </div>
          ))}
          <div style={{borderTop: `2.5px solid ${T.ink}`, margin: "6px 0 4px"}} />
          <div style={{display: "flex", justifyContent: "flex-end"}}>{row(result)}</div>
        </div>
      </div>
    </Reveal>
  );
};

function MovingTriangle({block,y,delay,duration}:{block:Block;y:number;delay:number;duration:number}){
  const frame=useCurrentFrame()
  const t=Math.max(0,Math.min(1,(frame-delay)/Math.max(1,duration-delay-30)))
  const vertices=block.motion.vertices.map((id:string)=>block.points.find((p:any)=>p.id===id))
  if(frame<delay) return null
  return <div style={{position:"absolute",left:WIDE_X,top:y,width:WIDE_W,height:480}}>
    <TriangleMotion vertices={vertices} mode={block.motion.kind} options={block.motion} progress={t*t*(3-2*t)}/>
  </div>
}

function WrittenLine({text,start,until,step}: {text:string;start:number;until:number;step?:number}){
  const frame=useCurrentFrame();
  const n=Math.max(1,Array.from(text).length);
  const duration=Math.min(Math.max(8,Math.ceil(n*1.65)),32,Math.max(1,until-start-1));
  const p=Math.max(0,Math.min(1,(frame-start)/duration));
  const active=frame>=start&&frame<until;
  const size=Math.min(62,Math.max(30,Math.floor(1450/n)));
  return <div data-written-line={step} style={{background:active?"#e8f5f0":"white",border:"1.5px solid "+T.rule,
    borderLeft:"7px solid "+(active?"#00796b":T.rule),borderRadius:16,padding:"18px 34px",height:118,
    display:"flex",alignItems:"center",justifyContent:"center",position:"relative"}}>
    {step&&<span style={{position:"absolute",left:26,color:active?"#00675c":T.muted,fontSize:33,fontWeight:600}}>{step}</span>}
    <span style={{position:"relative",display:"inline-block",color:active?"#07594e":T.ink}}>
      <span style={{display:"block",clipPath:"inset(-15% "+(100-100*p)+"% -15% -2%)"}}>
        <Formula size={size}>{text}</Formula>
      </span>
      {p>0&&p<1&&<span style={{position:"absolute",left:100*p+"%",bottom:0,width:7,height:7,borderRadius:6,background:T.accent}}/>}
    </span>
  </div>;
}

function renderBlock(block: Block, y: number, delay: number, key: number, side = false, solo = false): React.ReactNode {
  const textX = side ? 930 : X;
  const textWidth = side ? 870 : W;
  const type = String(block.type || "text");
  const itemWindow = block.spokenFrames ? {starts: block.spokenFrames} : block.itemWindow ?? block.drawWindow;
  if (type === "column-arithmetic") {
    return <ColumnArithmeticBlock key={key} x={X} y={y} w={W} block={block} delay={delay} />;
  }
  if (type === "formula") {
    return (
      <Reveal key={key} x={X} y={y} w={W} delay={delay}>
        <WrittenLine text={String(block.latex ?? block.text ?? "")} start={delay}
          until={Number(block.writeUntil)||delay+85} step={block.writeStep as number|undefined}/>
      </Reveal>
    );
  }
  if (type === "bullets") {
    const items = (Array.isArray(block.items) ? block.items : []).slice(0, 6).map(String);
    return <BulletsAnimated key={key} x={X} y={y} w={W} items={items}
      drawWindow={itemWindow} delay={delay} />;
  }
  if (type === "card") {
    return (
      <Card key={key} x={textX} y={y} w={textWidth} title={String(block.title || "")} tone={block.tone || "accent"} delay={delay}>
        {textOf(block)}
      </Card>
    );
  }
  if (type === "text") {
    const text = textOf(block);
    return (
      <Reveal key={key} x={X} y={y} w={W} delay={delay}>
        <div style={{background: "rgba(255,255,255,0.82)", border: `1.5px solid ${T.rule}`, borderRadius: 12,
          padding: "26px 34px", boxShadow: "0 8px 22px rgba(28,24,22,0.05)"}}>
          <div style={{font: `400 ${text.length > 90 ? 33 : 36}px/1.65 ${T.sans}`, color: T.soft}}>{text}</div>
        </div>
      </Reveal>
    );
  }
  if (type === "flow") {
    const cues = block.rainTimeline;
    if (solo && Array.isArray(cues) && cues.length === 8 &&
        cues.every((v:number,i:number)=>Number.isFinite(v) && v >= 0 && (!i || v >= cues[i-1]))) {
      return <OrographicRain key={key} times={cues}/>;
    }
    const steps = (Array.isArray(block.steps) ? block.steps : []).slice(0, 5).map((s: unknown) => (
      typeof s === "string" ? {title: s} : (s as {title: string; detail?: string})
    ));
    return <Flow key={key} x={textX} y={y} w={side ? textWidth : W - 80} steps={steps} drawWindow={block.stepFrames ? {starts:block.stepFrames} : itemWindow}
      spotSpans={block.spotSpans} delay={delay} />;
  }
  if (type === "table") {
    return (
      <Table key={key} x={X} y={y} w={W}
        headers={(Array.isArray(block.headers) ? block.headers : []).map(String)}
        rows={(Array.isArray(block.rows) ? block.rows : []).map((r: unknown[]) => r.map(String))}
        highlightCol={Number.isFinite(block.highlightCol) ? block.highlightCol : undefined}
        drawWindow={itemWindow}
        delay={delay} />
    );
  }
  if (type === "chart") {
    const series = Array.isArray(block.series) && block.series.length
      ? block.series
      : [{label: String(block.label || ""), values: Array.isArray(block.values) ? block.values : []}];
    return (
      <Chart key={key} x={X} y={solo ? 266 : y} w={W} h={solo ? 540 : 340} type={block.chartType || "bar"}
        labels={(Array.isArray(block.labels) ? block.labels : []).map(String)}
        series={series} drawWindow={block.spokenFrames ? itemWindow : undefined} yLabel={block.yLabel ? String(block.yLabel) : undefined} delay={delay} />
    );
  }
  if (type === "numberline") {
    return (
      <NumberLine key={key} x={X} y={y} w={W}
        min={Number(block.min ?? 0)} max={Number(block.max ?? 10)} step={Number(block.step ?? 1)}
        points={Array.isArray(block.points) ? block.points : []}
        highlight={Array.isArray(block.highlight) ? block.highlight : undefined}
        drawWindow={itemWindow}
        delay={delay} />
    );
  }
  if (type === "chemEq") {
    return (
      <ChemEq key={key} x={X} y={y} solo={solo && !side} size={solo && !side ? 78 : 54} spotSpans={block.spotSpans}
        left={(Array.isArray(block.left) ? block.left : []).map(String)}
        right={(Array.isArray(block.right) ? block.right : []).map(String)}
        above={block.above ? String(block.above) : undefined}
        below={block.below ? String(block.below) : undefined}
        delay={delay} />
    );
  }
  if (type === "geometry") {
    return (
      <Geometry key={key} spokenStarts={block.spokenStarts} x={FIG_X} y={y} w={760} h={480}
        points={Array.isArray(block.points) ? block.points : []}
        segments={Array.isArray(block.segments) ? block.segments : []}
        circles={Array.isArray(block.circles) ? block.circles : []}
        angles={Array.isArray(block.angles) ? block.angles : []}
        drawWindow={block.drawWindow}
        spotSpans={block.spotSpans}
        delay={delay} />
    );
  }
  if (type === "solid") {
    return (
      <Solid key={key} x={side ? X : FIG_X} y={y} w={FIG_W} h={480}
        points={Array.isArray(block.points) ? block.points : []}
        edges={Array.isArray(block.edges) ? block.edges : []}
        faces={Array.isArray(block.faces) ? block.faces : []}
        view={block.view && typeof block.view === "object" ? block.view : undefined}
        targets={Array.isArray(block.targets) ? block.targets : []}
        crossSection={block.crossSection && typeof block.crossSection === "object" ? block.crossSection : undefined}
        axes={block.axes && typeof block.axes === "object" ? block.axes : undefined}
        autoHidden={block.autoHidden === true}
        drawWindow={block.drawWindow}
        spotSpans={block.spotSpans}
        delay={delay} />
    );
  }
  if (type === "plot") {
    const xr = Array.isArray(block.xRange) ? block.xRange : [-5, 5];
    const yr = Array.isArray(block.yRange) ? block.yRange : [-5, 5];
    return (
      <PlotFigure key={key} x={WIDE_X} y={y} w={WIDE_W} h={480}
        xRange={[Number(xr[0]), Number(xr[1])]}
        yRange={[Number(yr[0]), Number(yr[1])]}
        series={Array.isArray(block.series) ? block.series : []}
        equalScale={block.equalScale === true}
        crossings={block.crossings}
        xLabel={typeof block.xLabel === "string" ? block.xLabel : undefined}
        yLabel={typeof block.yLabel === "string" ? block.yLabel : undefined}
        title={typeof block.title === "string" ? block.title : undefined}
        caption={typeof block.caption === "string" ? block.caption : undefined}
        drawWindow={itemWindow}
        spotSpans={block.spotSpans}
        delay={delay} />
    );
  }
  if (type === "force") {
    return (
      <ForceFigure key={key} spokenStarts={block.spokenStarts} x={FIG_X} y={y} w={FIG_W} h={480}
        surface={block.surface && typeof block.surface === "object" ? block.surface : undefined}
        body={block.body && typeof block.body === "object" ? block.body : undefined}
        forces={Array.isArray(block.forces) ? block.forces : []}
        title={typeof block.title === "string" ? block.title : undefined}
        caption={typeof block.caption === "string" ? block.caption : undefined}
        spotSpans={block.spotSpans}
        drawWindow={block.drawWindow}
        delay={delay} />
    );
  }
  if (type === "circuit") {
    return (
      <Circuit key={key} x={X} y={y} w={W} h={360}
        parts={Array.isArray(block.parts) ? block.parts : []}
        spotSpans={block.spotSpans}
        drawWindow={block.drawWindow}
        delay={delay} />
    );
  }
  if (type === "optics") {
    return (
      <Optics key={key} x={X} y={y} w={760} h={480} scene={block.scene || "lens"}
        lens={block.lens} focal={block.focal} objectDistance={block.objectDistance}
        objectHeight={block.objectHeight} n1={block.n1} n2={block.n2} incidence={block.incidence}
        showAnswer={block.showAnswer === undefined ? true : Boolean(block.showAnswer)}
        drawWindow={block.drawWindow}
        spotSpans={block.spotSpans}
        delay={delay} />
    );
  }
  // 学科图元。校验层已经把这些字段洗过一遍（见 lesson_spec._normalize_subject_block），
  // 这里只做"缺字段不给 NaN"的兜底，不再重复校验。
  if (type === "pedigree") {
    return (
      <Pedigree key={key} x={FIG_X} y={y} w={FIG_W} h={440}
        individuals={Array.isArray(block.individuals) ? block.individuals : []}
        unions={Array.isArray(block.unions) ? block.unions : []}
        delay={delay} />
    );
  }
  if (type === "particle") {
    return (
      <Particle key={key} x={FIG_X} y={y} w={FIG_W} h={380}
        atoms={Array.isArray(block.atoms) ? block.atoms : []}
        bonds={Array.isArray(block.bonds) ? block.bonds : []}
        spotSpans={block.spotSpans}
        delay={delay} />
    );
  }
  if (type === "timeline") {
    return (
      <TimelineFigure key={key} x={solo ? X : FIG_X} y={solo ? 260 : y} w={solo ? W : FIG_W} h={solo ? 544 : 400}
        start={Number(block.start ?? 0)} end={Number(block.end ?? 1)}
        events={Array.isArray(block.events) ? block.events : []}
        eras={Array.isArray(block.eras) ? block.eras : []}
        focus={Number.isFinite(block.focus) ? Number(block.focus) : undefined}
        drawWindow={block.spokenFrames ? itemWindow : block.drawWindow}
        spotSpans={block.spotSpans}
        delay={delay} />
    );
  }
  if (type === "chinaMap") {
    return (
      <ChinaMapFigure key={key} x={FIG_X} y={y} w={FIG_W} h={480}
        places={Array.isArray(block.places) ? block.places : []}
        routes={Array.isArray(block.routes) ? block.routes : []}
        drawWindow={block.drawWindow}
        spotSpans={block.spotSpans}
        delay={delay} />
    );
  }
  if (type === "labeled") {
    const base = block.base && typeof block.base === "object" ? (block.base as Record<string, unknown>) : {};
    return (
      <LabeledFigure key={key} x={X} y={y} w={W} h={480}
        body={block.body ?? {x: 70, y: 60, w: 620, h: 360}}
        parts={Array.isArray(block.parts) ? block.parts : []}
        // 底图是运行时填的（illustrate.fill_illustrations）；生成失败时这里为空，
        // 图退回纯矢量轮廓——标注和引线都还在，只是没有实物细节。
        src={typeof base.src === "string" ? base.src : undefined}
        iw={Number.isFinite(Number(base.w)) ? Number(base.w) : undefined}
        ih={Number.isFinite(Number(base.h)) ? Number(base.h) : undefined}
        // 原题配图的裁剪框（question_figure 填的归一化 0–1 矩形）。
        crop={
          base.crop && typeof base.crop === "object" && Number.isFinite(Number(base.crop.x))
            ? (base.crop as {x: number; y: number; w: number; h: number})
            : undefined
        }
        drawWindow={block.partFrames ? {starts: block.partFrames} : block.drawWindow}
        spotSpans={block.spotSpans}
        delay={delay} />
    );
  }
  if (type === "illustration") {
    return (
      <IllustrationFigure key={key} x={X} y={y} w={W} h={500}
        src={typeof block.src === "string" ? block.src : ""}
        alt={typeof block.alt === "string" ? block.alt : ""}
        delay={delay} />
    );
  }
  if (type === "tree") {
    return (
      <TreeFigure key={key} x={X} y={y} w={W} h={400}
        levels={Array.isArray(block.levels) ? block.levels : []}
        branches={Array.isArray(block.branches) ? block.branches : []}
        drawWindow={itemWindow}
        spotSpans={block.spotSpans}
        delay={delay} />
    );
  }
  if (type === "venn") {
    return (
      <VennFigure key={key} x={FIG_X} y={y} w={FIG_W} h={360}
        circles={Array.isArray(block.circles) ? block.circles : []}
        regions={block.regions ?? {}}
        delay={delay} />
    );
  }
  return (
    <Body key={key} x={X} y={y} w={W} delay={delay} size={34}>
      {textOf(block)}
    </Body>
  );
}

function ConstructionReference({figure, flow}: {figure: Block; flow: Block}) {
  const frame = useCurrentFrame();
  const steps = flow.steps as (string | {title?: string})[];
  const times = drawTimes(flow.stepFrames ? {starts:flow.stepFrames} : flow.itemWindow ?? flow.drawWindow, steps.length);
  const ids = new Set((figure.points || []).map((p: Block) => p.id));
  const targets = steps.flatMap((step, i) => {
    const title = typeof step === "string" ? step : String(step.title || "");
    const pair = title.match(/^\s*(?:向量\s*)?([A-Z])([A-Z])\s*[=＝:：]/);
    if (!pair || !ids.has(pair[1]) || !ids.has(pair[2]) || pair[1] === pair[2]) return [];
    if (times && frame < times[i]) return [];
    return [{from: pair[1], to: pair[2], label: pair[1] + pair[2]}];
  });
  return renderBlock({...figure, targets}, 306, 0, -1, true);
}

function ProcessMovie({scene}: {scene: SpecScene}) {
  const frame = useCurrentFrame();
  const {topic, index, states, question} = scene.process!;
  const cue = scene.beats?.[1]?.atFrames ?? 90;
  const hold = scene.beats?.[1]?.think || 0;
  const remaining = (scene.frames || 0) - frame;
  const wait = !!question && remaining <= hold;
  const a = Math.max(0, Math.min(1, (frame-cue)/54));
  const p = a*a*(3-2*a);
  const ink="#1f4054", teal="#00786c", clay="#b6512c", blue="#2466a1";
  const label=(x:number,y:number,s:string,c=ink,size=34)=>
    <text x={x} y={y} fill={c} fontSize={size} fontWeight="600" textAnchor="middle">{s}</text>;
  let art, notes: string[], foot;
  if (topic === "pore") {
    const open=index ? 1-p : p, gap=5+56*open;
    notes=index ? ["失水 → 膨压减小","开口变窄，水分散失减少"] : ["吸水 → 膨压增大","保卫细胞向两侧弯曲"];
    foot="叶片表皮俯视 · 肾形保卫细胞";
    art=<>
      <rect x="95" y="35" width="810" height="435" rx="64" fill="#eef4df"/>
      <ellipse cx="500" cy="248" rx={gap+5} ry="148" fill="#335954"/>
      {[-1,1].map(sign=><g key={sign} transform={`translate(500 248) scale(${sign} 1)`}>
        <path d={`M0 -130 C0 -250 285 -190 285 0 C285 190 0 250 0 130 Q${2*gap} 0 0 -130Z`}
          stroke="#277552" strokeWidth="6" fill="#9ed499"/>
        <ellipse cx="177" cy="0" rx="36" ry="30" fill="#9574ac"/>
        {[-2,-1,0,1,2].map(j=><ellipse key={j} cx={230-j*j*25} cy={j*63} rx="19" ry="11" fill="#298451"/>)}
      </g>)}
      {index === 1 && Array.from({length:9},(_,i)=>{
        const d=(frame*0.006+i/9)%1;
        return <circle key={i} cx={500+Math.sin(i*2)*open*23} cy={242-d*200} r="7" fill="#599ad1" opacity={(1-d)*open}/>;
      })}
      {label(500,44,"气孔",ink,29)}
      <path d="M500 52 V169" stroke={ink} strokeWidth="3"/>
    </>;
  } else if (topic === "salt") {
    const level=index ? 202+103*p : 99+103*p;
    notes=index ? ["水分继续减少","溶解的盐 → 固体晶体"] : ["水分减少，盐量不变","浓度逐渐升高"];
    foot="离子数量与水位为示意，非定量比例";
    art=<>
      <circle cx="115" cy="181" r="13" fill={clay}/><circle cx="115" cy="252" r="13" fill={teal}/>
      <rect x="216" y={level} width="568" height={443-level} fill="#c4e6ef"/>
      <path d="M185 58 H215 V445 H785 V58 H815" stroke={ink} strokeWidth="6" fill="none" strokeLinejoin="round"/>
      <path d={`M218 ${level} H782`} stroke={blue} strokeWidth="4"/>
      {Array.from({length:8},(_,i)=>{
        const d=(i/8+frame*.009)%1;
        return <path key={i} d={`M${270+65*i} ${level-12-70*d} q-9 -10 0 -20 t0 -20`} fill="none" stroke={blue} strokeWidth="4" opacity={(index || frame>=cue)?1-d:0}/>;
      })}
      {Array.from({length:24},(_,i)=>{
        const t=index && i>=12?p:0;
        const x=260+i%6*94+13*Math.sin(i+frame*.045),y=level+(Math.floor(i/6)+.5)*(428-level-35*(index?p:0))/4+4*Math.cos(i+frame*.05);
        const salt=(i+Math.floor(i/6))%2;
        return <circle key={i} cx={x*(1-t)+(430+i%6*28)*t} cy={y*(1-t)+(400+(Math.floor(i/6)-2)*28)*t}
          fill={salt?teal:clay} r={13+t}/>;
      })}
      {label(115,230,"Na⁺",clay)}{label(115,300,"Cl⁻",teal)}
    </>;
  } else if (scene.process?.numbers && scene.process.labels) {
    const [a,b,c] = scene.process.numbers;
    const [first,second,result] = scene.process.labels;
    notes=states;
    const t=index ? 0.4+0.6*p : 0.4*p;
    if (topic==="legs" || topic==="team") {
      const team=topic==="team";
      const values=team ? [1/a,1/b,1/c] : [a*b,c*scene.process.numbers[3]];
      const total=values.reduce((x,y)=>x+y,0);
      const colors=[blue,clay,teal];
      foot=team?"色块长度表示每人贡献的比例":"两段长度按实际路程比例绘制";
      art=<>
        {label(500,85,team?"三人的贡献":"两段路程")}
        <rect x="90" y="168" width="820" height="85" fill="#dfe9ec"/>
        {values.map((v,j)=>{
          const offset=values.slice(0,j).reduce((x,y)=>x+y,0);
          const progress=index?1:Math.min(1,Math.max(0,p*values.length-j));
          return <g key={j}>
            <rect x={90+820*offset/total} y="168" width={820*v/total*progress} height="85" fill={colors[j]}/>
            {index===1 && label(500,325+65*j,[first,second,result][j],colors[j])}
          </g>;
        })}
        {!team && index===1 && <g opacity={p}>{label(500,465,result,teal)}</g>}
      </>;
    } else if (topic==="meeting" || topic==="chasing") {
      const chase=topic==="chasing";
      const start=chase ? (b-c)/b : 1;
      const one=chase ? t : t*b/(b+c);
      const two=chase ? start+t*c/b : 1-t*c/(b+c);
      foot=chase?"两车同向 · 追及用速率差":"两车相向 · 相遇用速率和";
      art=<>
        <path d="M90 238H910 M90 346H910" stroke="#ccdbdf" strokeWidth="9"/>
        {[[one,0],[two,start]].map(([v,x],j)=><g key={j} transform={`translate(90 ${238+j*108})`}>
          <path d={`M${820*x} 0H${820*v}`} stroke={j?clay:blue} strokeWidth="12"/>
          <circle cx={820*v} cy={0} r={18} fill={j?clay:blue}/>
          {label(405,-37,j?second+(chase?" →":" ←"):first+" →",j?clay:blue)}
        </g>)}
        <path d={`M${90+820*one} 255V415H${90+820*two}V364`} stroke={teal} strokeDasharray="8 5" fill="none" strokeWidth="4"/>
        {label(500,96,`初始距离 ${a} 千米`)}
        {label(500,482,index && p===1?result+" · 两车同位置":"观察两车之间的距离",teal)}
      </>;
    } else if (topic==="working") {
      foot="蓝色表示甲 · 橙色表示乙 · 全条为总工作量";
      const split=b/(a+b);
      art=<>
        {label(500,85,"合作完成同一项工程")}
        {(index?[0]:[0,1]).map(j=><g key={j} transform={`translate(90 ${175+j*155})`}>
          <rect width="820" height="76" rx="8" fill="#dde7eb"/>
          {index ? <>
            <rect width={820*split*p} height="76" fill={blue}/>
            <rect x={820*split*p} width={820*(1-split)*p} height="76" fill={clay}/>
            <g opacity={p}>{label(210,155,first,blue)}{label(610,155,second,clay)}{label(410,264,result,teal)}</g>
          </> : <>
            <rect width={820*Math.min(1,1/(j?b:a))*(j?p:1)} height="76" fill={j?clay:blue}/>
            {label(410,-18,states[j],j?clay:blue)}
          </>}
        </g>)}
      </>;
    } else {
      foot="橙色表示盐 · 蓝色表示水 · 条长表示质量";
      const salt=a*b/100;
      art=<>
        {label(500,94,`原有 ${a} 克 · 加水 ${c} 克`)}
        <rect x="90" y="180" width={820*(a+c*(index?1:p))/(a+c)} height="110" fill={blue}/>
        <rect x="90" y="180" width={820*salt/(a+c)} height="110" fill={clay}/>
        {label(290,362,first,clay)}
        {index===1 && <>{label(695,362,second,blue)}<g opacity={p}>{label(500,458,result,teal,40)}</g></>}
      </>;
    }
  } else if (topic === "meet") {
    notes=index ? ["速率 × 时间 = 路程","120 + 60 = 180 千米"] : ["两车相向行驶","每小时靠近 90 千米"];
    foot=index ? "速率表示快慢 · 横轴表示经过的时间" : "蓝车向右 · 橙车向左 · 速率单位为千米每小时";
    const left=100+800*p/3, right=900-400*p/3;
    art=index ? <>
      <path d="M150 86V406H900" fill="none" stroke={ink} strokeWidth="4"/>
      {label(180,55,"速率（千米/时）",ink,29)}
      {[60,30].map((speed,j)=><g key={speed}>
        {label(100,178+120*j,String(speed))}
        <path d={`M150 ${166+120*j}H810`} stroke={j?clay:blue} strokeWidth="7"/>
        <circle cx={150+660*p} cy={166+120*j} r="13" fill={j?clay:blue}/>
      </g>)}
      {[0,1,2].map(t=><g key={t}>{label(150+330*t,452,String(t))}</g>)}
      {label(840,498,"时间（小时）",ink,28)}
      <g opacity={p}>{label(482,122,"60 × 2 = 120 km",blue)}{label(490,258,"30 × 2 = 60 km",clay)}</g>
    </> : <>
      {label(500,80,"起点相距 180 千米")}
      <path d="M100 260H900" stroke="#c0ced2" strokeWidth="12"/>
      <path d={`M100 260H${left}`} stroke={blue} strokeWidth="12"/>
      <path d={`M900 260H${right}`} stroke={clay} strokeWidth="12"/>
      {label(left,210,"60 →",blue)}{label(right,210,"← 30",clay)}
      <circle cx={left} cy="260" r="20" fill={blue}/><circle cx={right} cy="260" r="20" fill={clay}/>
      {label((left+right)/2,340,`还剩 ${Math.round(180-90*p)} 千米`,teal)}
      {label(500,452,p===1?"1 小时后":p?"行驶中":"出发时")}
    </>;
  } else if (topic === "work") {
    notes=index ? ["第一天做 3 份","两天共做 6 份"] : ["甲 6 天 · 乙 3 天","1/6 + 2/6 = 1/2"];
    foot="蓝色代表甲的工作量 · 橙色代表乙的工作量";
    art=<>
      {label(500,94,"一项工程 = 6 等份")}
      {Array.from({length:6},(_,i)=><g key={i} transform={`translate(${86+140*i} 175)`}>
        <rect width="128" height="152" rx="9" fill="#e6edf0"/>
        <g opacity={i<index*3?1:i>=index*3+3?0:p}>
          <rect width="128" height="152" rx="9" fill={i%3?clay:blue}/>
          {label(64,88,i%3?"乙":"甲","white",40)}
        </g>
      </g>)}
      {label(290,398,"第一天")}{index===1 && label(710,398,"第二天")}
    </>;
  } else if (topic === "dilute") {
    notes=index ? ["盐仍有 20 克","20 ÷ 200 = 10%"] : ["100 克盐水","100 × 20% = 20 克"];
    foot="条长表示质量 · 橙色为盐，蓝色为水";
    art=<>
      {label(500,90,`溶液总质量 ${100+Math.round(index*p*100)} 克`)}
      <rect x="100" y="200" width={400+400*index*p} height="110" fill={blue}/>
      <g opacity={index?1:p}>
        <rect x="100" y="200" width="80" height="110" fill={clay}/>
        {label(140,268,"盐","white")}{label(140,370,"20 克",clay)}
        {label(340+200*index*p,268,`水 ${80+Math.round(index*p*100)} 克`,"white")}
      </g>
      {index===1 && <g opacity={p}>{label(500,466,"20 ÷ 200 = 10%",teal,42)}</g>}
    </>;
  } else if (topic === "area") {
    notes=index ? ["每块 10000 平方厘米","两块共 20000 平方厘米"] : ["每行 100 格","100 行 × 100 格"];
    foot="每个小格代表 1 平方厘米 · 深色线每隔 10 格";
    const grid=(x:number,rows:number)=><g transform={`translate(${x} 64)`}>
      <rect width="340" height="340" fill="#eff6fa" stroke={ink} strokeWidth="3"/>
      <rect width="340" height={rows*3.4} fill="#75dac8"/>
      {[1,10].map(step=><path key={step} stroke={step===1?"#50909a":ink} strokeWidth={step===1?.45:1.35}
        d={Array.from({length:100/step-1},(_,i)=>{const d=(i+1)*step*3.4;return `M0 ${d}h340 M${d} 0v340`;}).join(" ")}/>)}
      {label(170,-16,"100 cm",blue)}
      {label(170,386,index?"10000 cm²":`${rows} 行 × 100 格`,teal)}
    </g>;
    art=index ? <>{grid(110,100)}{grid(550,100)}{label(500,246,"+",clay,56)}
      <g opacity={p}>{label(500,503,"2 × 10000 = 20000 cm²",teal)}</g></> :
      <>{grid(330,1+Math.floor(99*p))}{label(246,240,"100 cm",blue)}
        <g opacity={p===1?1:0}>{label(500,503,"1 m² = 10000 cm²",teal)}</g></>;
  } else if (topic === "alveoli") {
    notes=index ? ["血液中二氧化碳分压较高","二氧化碳净扩散到肺泡"] : ["肺泡内氧分压较高","氧气净扩散到血液"];
    foot="交换界面局部放大 · 箭头表示净扩散方向";
    art=<>
      <path d="M395 12 V60 C40 62 55 224 200 238 H800 C945 224 960 62 605 60 V12" fill="#e0f3fa" stroke="#5198b3" strokeWidth="8"/>
      <rect x="96" y="253" width="808" height="185" rx="78" fill="#fce5df" stroke="#bd735e" strokeWidth="8"/>
      {Array.from({length:7},(_,j)=><g key={j} transform={`translate(${186+(j*99+frame*.68)%650} ${379+16*Math.sin(j*3+frame*.02)})`}>
        <ellipse rx="37" ry="21" fill="#c75d50"/><ellipse rx="21" ry="10" fill="#eb9384"/>
      </g>)}
      {label(500,103,"肺泡内空气",blue,32)}
      {label(500,486,"毛细血管内的血液",clay,32)}
      {label(169,304,"血流 →",ink,26)}
      {[0,1].map(j=>{
        if(j && (!index || frame<cue))return null;
        const xx=j?640:360, color=j?clay:teal, dir=j?-1:1;
        const move=index && !j?1:p;
        return <g key={j}>
          {label(xx,157,j?"CO₂":"O₂",color,35)}
          <path d={j?"M640 325 V184 m-16 20 l16 -20 16 20":"M360 183 V324 m-16 -20 l16 20 16 -20"} fill="none" stroke={color} strokeWidth="6" opacity={move}/>
          {Array.from({length:5},(_,k)=>{
            const t=(k/5+frame*.008)%1;
            return <circle key={k} cx={xx+(k%2?44:-44)} cy={254+dir*(t-.5)*152*move-dir*72*(1-move)} r="9" fill={color} stroke="white" strokeWidth="2"/>;
          })}
        </g>;
      })}
    </>;
  } else if(topic==="cycle"){
    notes=index?["雨水汇入河流","下渗补给地下水"]:["风输送水汽","湿空气上升冷却凝结"];
    foot="海陆间循环局部剖面 · 水汽用虚线示意";
    const wind=index?1:p;
    art=<>
      <rect x="40" y="18" width="902" height="465" rx="26" fill="#e7f5fa"/>
      <circle cx="138" cy="93" r="51" fill="#f8bd4d"/>
      <path d="M40 342 H470 V483 H40Z" fill="#7fc6e0"/>
      <path d="M347 483 L429 342 L578 302 L776 188 L942 305 V483Z" fill="#e5cba5"/>
      <path d="M429 342 L578 302 L776 188 L942 305" fill="none" stroke="#659568" strokeWidth="15"/>
      {label(180,423,"海洋",ink,34)}
      {[0,1,2].map(i=><g key={i} transform={`translate(${150+i*58},0)`}>
        <path d="M0 330 V192" stroke={blue} strokeWidth="5" strokeDasharray="10 12" strokeDashoffset={frame%22}/>
        <path d="M-10 205 L0 188 10 205" fill="none" stroke={blue} strokeWidth="5"/>
      </g>)}
      {label(298,264,"蒸发",blue,28)}
      <path d="M241 151 Q437 68 650 103" stroke={blue} strokeWidth="5" strokeDasharray="14 9" strokeDashoffset={-frame%23} opacity={wind} fill="none"/>
      {wind>.35 && label(434,73,"水汽输送 →",blue,27)}
      <g opacity={wind} transform={`translate(${520+220*wind},104)`}>
        {[-76,-25,35,84].map((x,i)=><circle key={i} cx={x} cy={i===1?-17:0} r={i===1?54:40} fill="#aacddd"/>)}
        {label(0,8,"凝结",ink,26)}
      </g>
      {index===1 && <>
        {Array.from({length:14},(_,i)=><path key={i} d={`M${626+i*13} ${146+((frame*1.6+i*19)%36)} l-4 13`} stroke={blue} strokeWidth="4"/>)}
        {label(875,183,"降水",blue,27)}
        <path d="M771 188 L578 302 L408 347" stroke={blue} strokeWidth="8" strokeDasharray="20 7" strokeDashoffset={-frame%27} fill="none"/>
        <path d="M428 327 L403 348 L436 356" fill="none" stroke={blue} strokeWidth="6"/>
        {label(516,266,"地表径流",blue,27)}
        <g opacity={p}>
          <path d="M753 244 V396 Q633 447 370 446" stroke={teal} strokeWidth="7" strokeDasharray="16 9" strokeDashoffset={-frame%25} fill="none"/>
          <path d="M391 431 L367 446 L391 461 M737 367 L753 389 L769 367" fill="none" stroke={teal} strokeWidth="6"/>
          {label(827,352,"下渗",teal,28)}{label(571,400,"地下径流",teal,27)}
        </g>
      </>}
    </>;
  } else if(topic==="diffusion"){
    notes=index?["分界线两侧都有微粒通过","整体均匀，微粒仍在运动"]:["微粒做无规则运动","由浓处向稀处净扩散"];
    foot="染料微粒示意 · 省略水分子与容器内对流";
    const spread=index?1:p;
    art=<>
      <rect x="109" y="91" width="782" height="354" fill="#e0f4f7"/>
      <path d="M98 43 H109 V445 H891 V43 H902" stroke={ink} strokeWidth="7" fill="none"/>
      <path d="M110 91 H890" stroke={blue} strokeWidth="4"/>
      {index===1 && <><path d="M500 92 V445" stroke={ink} strokeWidth="3" strokeDasharray="9 8"/>
        {label(500,60,"假想分界线",ink,28)}</>}
      {Array.from({length:72},(_,i)=>{
        const jitter=(k:number)=>Math.sin(i*31+k+frame*.074)+.51*Math.sin(i*37+frame*.143+k*4);
        const xx=155+(i%12)*62+18*Math.sin(i*5.1),yy=130+Math.floor(i/12)*55+13*Math.sin(i*7.3);
        const x=(1-spread)*(232+(i%12)*11)+spread*xx+(6+15*spread)*jitter(1);
        const y=(1-spread)*(180+Math.floor(i/12)*13)+spread*yy+(4+10*spread)*jitter(3);
        return <circle key={i} cx={x} cy={y} r={index && Math.abs(x-500)<52?9:6} fill={index && Math.abs(x-500)<52?clay:"#5b52a5"}/>;
      })}
    </>;
  } else {
    const shift=index ? 60*p : 0;
    const arc=(r:number)=>`M${500-r} 455 A${r} ${r} 0 0 1 ${500+r} 455`;
    notes=index ? ["外岸后退，内岸淤长","虚线表示原岸线"] : ["外侧凹岸 · 流速较快","内侧凸岸 · 流速较慢"];
    foot="典型曲流俯视 · 水流由左向右";
    art=<>
      <path d={arc(255+shift)} fill="none" stroke="#83c4d9" strokeWidth="174"/>
      <path d={arc(342+shift)} fill="none" stroke={clay} strokeWidth="8"/>
      <path d={arc(168+shift)} fill="none" stroke="#bf9139" strokeWidth="8"/>
      {index === 1 && <path d={arc(168+shift/2)} fill="none" stroke="#e6c987" strokeWidth={shift}/>}
      {index === 1 && [342,168].map(r=><path key={r} d={arc(r)} stroke={ink} strokeWidth="3" strokeDasharray="10 8" fill="none"/>)}
      {[208,302].map((r,j)=>Array.from({length:6},(_,i)=>{
        const angle=180*((frame*(j ? .0036 : .0015)+i/6)%1);
        return <path key={i} d="M-17 -10 L7 0 L-17 10" fill="none" stroke={blue} strokeWidth="6"
          transform={`translate(500 455) rotate(${angle}) translate(${-r-shift} 0) rotate(-90)`}/>;
      }))}
      {label(500,80-shift*.82,"凹岸",clay)}{label(500,355,"凸岸","#976514")}
    </>;
  }
  const done = frame>=cue+54;
  return <svg data-process={topic} style={{position:"absolute",left:X,top:285,fontFamily:T.sans}} width={W} height={560} viewBox="0 0 1680 560">
    {art}{label(500,534,foot,ink,28)}
    <rect x="984" y="62" width="686" height="405" rx="28" fill="#e6f2ef"/>
    {label(1327,166,wait?"先预测 · "+Math.ceil(remaining/30)+" 秒":states[done?1:0],teal,48)}
    {wait ? label(1327,310,question,clay,32) : <>
      <path d="M1045 219 H1609" stroke="#b0d6ce" strokeWidth="2"/>
      {frame>=cue && label(1327,302,notes[0],ink,38)}
      {done && label(1327,391,notes[1],clay,38)}
    </>}
  </svg>;
}

function PhysicsMovie({scene}: {scene: SpecScene}) {
  const frame = useCurrentFrame();
  const cue = scene.beats?.[1]?.atFrames ?? 105;
  const second = frame >= cue;
  const alt = Boolean(scene.variant);
  const phase = (start: number, length: number) => Math.min(1, Math.max(0, (frame-start)/length));
  const p = phase(cue, 48);
  const ink = "#213d52", green = "#00786c", orange = "#bf512b", off = "#9aa8ab";
  const line = (x:number,y:number,a:number,b:number,color=ink,w=4) =>
    <line x1={x} y1={y} x2={a} y2={b} stroke={color} strokeWidth={w}/>;
  const label = (x:number,y:number,value:string,color=ink,size=31) =>
    <text x={x} y={y} fill={color} fontSize={size} fontWeight="600" textAnchor="middle">{value}</text>;
  const force = (x:number,y:number,d:number) => <>
    {line(x,y,x,y+d,orange,6)}
    <path d={`M${x-11},${y+d-18*Math.sign(d)} l11,${18*Math.sign(d)} l11,${-18*Math.sign(d)}`} fill={orange}/>
  </>;
  let visual, result, detail, hint;
  if (scene.physicsDemo === "lever") {
    const arm = 3 + (alt ? 3*p : 0), f = alt ? 4-2*phase(12,30) : 4;
    const x = 480+arm*62;
    visual = <>
      {line(55,217,905,217,ink,18)}
      {Array.from({length:13},(_,i)=><g key={i}>{line(108+i*62,210,108+i*62,224,"white",3)}</g>)}
      <polygon points="480,226 431,302 529,302" fill="#b1d6cd" stroke={ink} strokeWidth="3"/>
      {label(480,350,"支点")}
      {line(294,148,480,148,green)}{line(480,148,x,148,orange)}{line(480,128,480,170)}
      {label(387,120,"3 cm",green)}{label((480+x)/2,120,Number(arm.toFixed(1))+" cm",orange)}
      {force(294,228,136)}{force(x,228,f*34)}
      {label(294,410,"4 N")}{label(x,410,Number(f.toFixed(1))+" N")}
    </>;
    result = alt && f*arm<11.999 ? "左端有下沉趋势" : "两侧平衡";
    detail = "左力矩   4 × 3 = 12 N·cm";
    hint = "右力矩   "+Number((f*arm).toFixed(1))+" N·cm";
  } else if (scene.physicsDemo === "pulley") {
    const h = alt ? phase(cue,90) : phase(16,Math.max(40,cue-24));
    const y = alt ? 309-105*h : 125, end = alt ? 290-210*h : 195+105*h;
    const x = alt ? 395 : 339, load=382-105*h;
    // Round the height once so the displayed rope travel and work agree at every frame.
    const height = Math.round(30*h)/10, travel = (alt ? 2 : 1)*height;
    visual = <>
      {h>0&&<g data-travel={travel.toFixed(1)}>
        <path d={"M "+(x-98)+" 382 V "+load} stroke={green} strokeWidth="6" strokeDasharray="9 6"/>
        <path d={"M "+(x-109)+" "+(load+18)+" l11 -18 l11 18"} fill="none" stroke={green} strokeWidth="5"/>
        <path d={"M 618 "+(alt?290:195)+" V "+end} stroke={orange} strokeWidth="5" strokeDasharray="9 6"/>
        <circle cx="618" cy={end} r="8" fill={orange}/>
      </g>}
      {line(210,30,590,30,ink,10)}
      {alt ? line(339,30,339,y,green) : line(339,y,339,load,green)}
      {line(395,alt?y:30,395,alt?load:y)}
      {line(451,y,451,end,green)}
      <circle cx="395" cy={y} r="56" stroke={ink} strokeWidth="4" fill="#d2eee8"/>
      <g transform={`rotate(${(alt?-1:1)*h*105/56*180/Math.PI} 395 ${y})`}>{line(395,y,439,y)}</g>
      <path d={`M339 ${y} a56 56 0 0 ${alt?0:1} 112 0`} fill="none" stroke={green} strokeWidth="7"/>
      <rect x={x-74} y={load} width="148" height="72" rx="9" fill="#ffe0ab" stroke={ink} strokeWidth="3"/>
      {label(x,load+47,"20 N")}{force(451,end,alt?-42:76)}
      {label(544,end+13,alt?"10 N":"20 N",orange)}
      {label(766,215,"升高 "+height.toFixed(1)+" m",green)}{label(766,282,"拉绳 "+travel.toFixed(1)+" m",orange)}
    </>;
    result = alt ? "两段绳承重" : "一段绳承重";
    detail = alt ? "拉力   20 ÷ 2 = 10 N" : "拉力   20 N";
    hint = h >= 1 ? (alt?"10 × 6 = 60 J":"20 × 3 = 60 J")
      : second ? `已做功   ${Math.round(height*20)} J` : "目标高度   3 m";
  } else {
    const c=second&&!alt?off:green, d=second?off:green, y=alt?95:170;
    const resistor=(x:number,top:number,r:string,color:string)=><>
      <rect x={x-64} y={top-28} width="128" height="56" fill="white" stroke={color} strokeWidth="5"/>
      {label(x,top+11,r)}
    </>;
    const sw=(x:number,top:number)=><>
      <g transform={`rotate(${-32*phase(cue,12)} ${x} ${top})`}>{line(x,top,x+102,top,d,6)}</g>
      <circle cx={x} cy={top} r="8" fill={ink}/><circle cx={x+102} cy={top} r="8" fill={ink}/>
      {label(x+51,top+57,second?"断开":"闭合",d)}
    </>;
    visual = <>
      {line(100,y,100,380,c)}{line(860,y,860,380,c)}
      {line(100,380,460,380,c)}{line(500,380,860,380,c)}
      {line(460,334,460,426)}{line(500,355,500,405)}{label(418,358,"+")}{label(542,358,"−")}{label(480,468,"6 V")}
      {!second||alt?<path data-current="main" d="M450 380 H100 V288" stroke="#ffb84d" strokeWidth="7" fill="none" strokeDasharray="12 32" strokeDashoffset={-frame*2}/>:null}
      {alt ? <>
        {line(100,y,860,y,c)}{resistor(480,y,"6 Ω",c)}
        {line(100,260,219,260,d)}{sw(219,260)}{line(321,260,860,260,d)}{resistor(480,260,"3 Ω",d)}
        <path data-current="branch1" d="M100 95 H408" stroke="#ffb84d" strokeWidth="7" fill="none" strokeDasharray="12 32" strokeDashoffset={-frame*2}/>
        {!second&&<path data-current="branch2" d="M552 260 H860" stroke="#ffb84d" strokeWidth="7" fill="none" strokeDasharray="12 32" strokeDashoffset={-frame*2}/>}
        {label(480,45,"1 A",c)}{label(480,205,second?"0 A":"2 A",d)}
      </> : <>
        {line(100,y,429,y,c)}{sw(429,y)}{line(531,y,860,y,d)}
        {resistor(264,y,"6 Ω",c)}{resistor(695,y,"3 Ω",d)}
        {label(264,110,second?"0 A":"⅔ A",c)}{label(695,110,second?"0 A":"⅔ A",d)}
      </>}
    </>;
    result = second ? (alt?"第一支路仍接通":"通路被切断") : (alt?"各支路电压相同":"各处电流相等");
    detail = alt ? (second?"1 + 0 = 1 A":"1 + 2 = 3 A") : (second?"开关两端   6 V":"6 ÷ (6 + 3) = ⅔ A");
    hint = "总电流   "+(alt?(second?"1 A":"3 A"):(second?"0 A":"⅔ A"));
  }
  const hold = scene.beats?.[1]?.think || 0;
  const remaining = (scene.frames || 0) - frame;
  const predict = !alt && remaining <= hold && remaining > 0;
  if (predict) {
    result = "先预测 · " + Math.ceil(remaining / 30) + " 秒";
    detail = scene.physicsDemo === "lever" ? "右力减半，右力臂" :
      scene.physicsDemo === "pulley" ? "换成动滑轮，省力" : "改成并联，断开一支路";
    hint = scene.physicsDemo === "lever" ? "也减半，还是加倍？" :
      scene.physicsDemo === "pulley" ? "也能省功吗？" : "另一支路还有电流吗？";
  }
  const correction = scene.physicsDemo === "lever" ? "力减半，力臂要加倍" :
    scene.physicsDemo === "pulley" ? "省力，但不省功" : "另一支路仍有电流";
  const lever = scene.physicsDemo === "lever", pulley = scene.physicsDemo === "pulley";
  const focusX = lever ? 666+(alt ? 186*p : 0) : pulley ? 395 : alt ? 270 : 480;
  const focusY = lever ? 217 : pulley ? (alt ? 309-105*phase(cue,90) : 125) : alt ? 260 : 170;
  const t = Math.min(phase(cue-18,18), 1-phase(cue+90,20), alt ? 1 : Math.max(0,Math.min(1,(remaining-hold)/18)));
  const focus = t*t*(3-2*t);
  return <svg data-physics={scene.physicsDemo} style={{position:"absolute",left:X,top:286,fontFamily:T.sans}} width={W} height={550} viewBox="0 0 1680 550">
    <rect x="1000" y="45" width="665" height="435" rx="28" fill="#e3f1ec"/>
    <g data-focus={focus} transform={`translate(480 245) scale(${1+0.045*focus}) translate(-480 -245)`}>
      {visual}
      <circle cx={focusX} cy={focusY} r={lever ? 38 : 73} fill="none" stroke={orange} strokeWidth={5} opacity={focus}/>
    </g>
    <g opacity={focus}>{label(480,532,lever ? "观察右力臂" : pulley ? "观察滑轮轴的位置" : "观察开关与电流",green,30)}</g>
    {alt && frame > cue + 95 ? label(1332, 530, correction, green, 31) : null}
    {label(1332,145,result,green,47)}{line(1070,194,1594,194,"#bad8ce",2)}
    {label(1332,292,detail,ink,39)}{label(1332,389,hint,orange,41)}
  </svg>;
}

// Match teaching content and source data, never a scene index or turn id.
// Unsupported sequences retain their original blocks and authored timing.
function climateTopic(s:SpecScene) {
  const b=s.blocks??[], cues=s.beats??[];
  if(s.process||s.physicsDemo||s.prediction||!b.length||cues.some((x,i)=>!Number.isFinite(x.atFrames)||
      (i>0 && Number(x.atFrames)-Number(cues[i-1].atFrames)<36))) return;
  const types=b.map(x=>x.type).join("/");
  const matches=(...words:string[])=>words.length===cues.length&&words.every((w,i)=>String(cues[i].say??"").includes(w));
  const first=b[0];
  if(types==="chart" && matches("南北","哈尔滨","海口") && first.labels?.join?.("/")==="哈尔滨/北京/广州/海口"
    && String(first.yLabel).includes("年平均气温") && first.series?.[0]?.values?.join?.("/")==="4.5/12.3/22/24.3") return "cities";
  if(types==="numberline/card" && matches("纬度","两极","赤道") && first.min===0 && first.max===90) return "latitude";
  if(types==="table/card" && matches("沿海","年温差","内陆","靠海") && first.headers?.join?.("/")==="沿海/内陆") return "coast";
  if(types==="plot" && matches("海拔","0.6","山顶") && first.series?.[0]?.expression==="20-0.006*x"
    && first.xRange?.join?.("/")==="0/3000") return "height";
  if(types==="flow" && matches("环流","季风","降水") && first.steps?.length===3) return "monsoon";
  if(types==="table/card" && matches("暖流","寒流","热岛","人为") && first.headers?.join?.("/")==="暖流/寒流") return "currents";
  if(types==="table/card" && matches("纬度","坡向","年温差","判断") && first.rows?.length===3 && first.rows.every((row:any,i:number)=>row?.[0]===["纬度低降水多","背风坡必干旱","沿海一定更冷"][i])) return "errors";
  if(types==="tree" && matches("六个因素","纬度","洋流","答题") && first.branches?.length===6 &&
    first.branches.every((x:any)=>x?.label && x.children?.[0]?.label)) return "summary";
  if(types==="text/bullets" && matches("判断","东西","理由","掌握") &&
    first.text==="某山地西侧临海，东侧为内陆高原；暖湿气流来自西侧的海洋。") return "practice";
}

function ClimateDiagram({scene,topic}:{scene:SpecScene;topic:string}) {
  const f=useCurrentFrame(), blocks=scene.blocks!, data=blocks[0];
  const [a,b,c,d=scene.frames??450]=scene.beats!.map(x=>Number(x.atFrames));
  const phase=f< b?0:f<c?1:f<d?2:3;
  const pct=(start:number,end:number)=>Math.max(0,Math.min(1,(f-start)/Math.max(1,end-start)));
  const fade=(start:number)=>pct(start,start+15);
  const ink="#183951",sea="#126e9b",warm="#b64b22",green="#08786b",muted="#526c79",gold="#ffba52";
  const label=(x:number,y:number,t:string,col=ink,size=34,anchor="middle")=>
    <text x={x} y={y} textAnchor={anchor} fill={col} fontSize={size} fontWeight="600">{t}</text>;
  const box=(x:number,y:number,w:number,h:number,col:string,r=20)=>
    <rect x={x} y={y} width={w} height={h} fill={col} rx={r}/>;
  const line=(x:number,y:number,u:number,v:number,col=ink,width=4)=>
    <line x1={x} y1={y} x2={u} y2={v} stroke={col} strokeWidth={width} strokeLinecap="round"/>;
  const dot=(x:number,y:number,r:number,col:string)=><circle cx={x} cy={y} r={r} fill={col}/>;
  const wind=(x:number,y:number,u:number,v:number,col:string,p=1)=>{
    const w=Math.hypot(u-x,v-y);
    return <g transform={`translate(${x},${y}) rotate(${Math.atan2(v-y,u-x)*180/Math.PI})`} opacity={Math.min(1,5*p)}>
      {line(0,0,w*p,0,col,9)}
      {Array.from({length:5},(_,i)=>(i+f/42)%5<5*p&&<path key={i} transform={`translate(${w*((i+f/42)%5)/5},0)`} d="M-16 -14L5 0 -16 14" stroke={col} strokeWidth="7" fill="none"/>)}
      <path transform={`translate(${w*p},0)`} d="M-22 -19L12 0 -22 19Z" fill={col}/>
    </g>;
  };
  const rain=(x:number,y:number)=><g transform={`translate(${x},${y})`}>
    {dot(-48,0,38,"#7499ad")}{dot(0,-20,52,"#7499ad")}{dot(55,0,36,"#7499ad")}{box(-46,0,105,36,"#7499ad",0)}
    {Array.from({length:24},(_,i)=>{const xx=i*43%150-75, yy=43+(i*19+f*4)%66;return <g key={i}>{line(xx,yy,xx-5,yy+12,sea,4)}</g>})}
  </g>;
  const seaStrip=(width:number)=><>{box(0,414,width,146,"#449ec0",0)}
    {Array.from({length:12},(_,i)=><g key={i}>{line(20+i*41%(width-70)+Math.sin(f/12+i)*6,430+i%3*28,54+i*41%(width-70)+Math.sin(f/12+i)*6,430+i%3*28,"#ade3e9",5)}</g>)}</>;
  let art:React.ReactNode=null, notes:string[]=[], main="", sub="";
  if(topic==="cities"){
    const values:number[]=data.series[0].values;
    main="年平均气温";sub="单位　℃";
    notes=["由北向南看","哈尔滨  4.5 ℃","海口  24.3 ℃","相差  19.8 ℃"];
    art=<>{[0,10,20,30].map(t=><g key={t}>{line(100,464-13*t,1110,464-13*t,"#c0d5db",2)}{label(58,476-13*t,String(t),muted,28)}</g>)}
      {values.map((v,i)=>{const x=222+i*250,h=v*13*pct(a+i*13,b-6),hi=f>=b&&(i===0||i===3&&f>=c);
        return <g key={i} opacity={f>=b&&!hi ? .52 : 1}>{box(x-68,464-h,136,h,[sea,"#4d99ae","#de9655",warm][i],10)}
          {label(x,444-h,(h/13).toFixed(1),ink,37)}{label(x,521,data.labels[i],ink,34)}</g>})}
      <g opacity={fade(c+28)}>{line(220,59,970,59,green,3)}{label(595,46,"南北相差 19.8 ℃",green,32)}</g></>;
  } else if(topic==="latitude"){
    main="纬度与光热";sub="同一束光，受热面积不同";notes=["赤道附近较集中","高纬地区较分散","低纬通常更暖"];
    const t=pct(b,c),deg=90*Math.sin(Math.PI/2*t)*(1-pct(c,c+88)),angle=deg*Math.PI/180;
    const px=829-226*Math.cos(angle),py=282-226*Math.sin(angle);
    art=<>{dot(102,282,64,gold)}{dot(829,282,226,"#4599b2")}
      {[-60,-30,0,30,60].map(lat=>{const z=lat*Math.PI/180,y=282-226*Math.sin(z),l=226*Math.cos(z);
        return <g key={lat}>{line(829-l,y,829+l,y,lat?"#9dd2df":"#fff",lat?3:6)}
          {lat>=0&&label(842,lat===60?y+26:y-10,lat?lat+"°N":"赤道", "#fff",28)}</g>})}
      {[0,1,2].map(i=><g key={i} opacity={fade(a+i*12)}>{wind(116,282-i*99,829-Math.sqrt(226**2-(i*99)**2)-11,282-i*99,"#d78b1c")}</g>)}
      {line(829,282,px,py,"#ffdf8a",5)}{dot(px,py,14,gold)}
      {label(310,411,"北纬 "+Math.round(deg)+"°",sea,43)}{label(310,470,deg>25?"阳光斜射":"接近直射",warm,33)}
      {label(308,51,"太阳光线示意",muted,27)}</>;
  } else if(topic==="coast"){
    main="海洋的调节";sub="同纬度年内变化示意";notes=["沿海温差小","内陆温差大","内陆降水通常较少"];
    const curve=(amp:number,start:number,color:string)=>{
      const k=pct(start,start+112);
      const points=Array.from({length:121},(_,i)=>[124+8*i*k,269+amp*Math.cos(i*k*Math.PI/60)]);
      const [x,y]=points[120];
      return <g opacity={fade(start)}><polyline points={points.map(q=>q.join(",")).join(" ")} fill="none" stroke={color} strokeWidth="9"/>{dot(x,y,13,color)}</g>};
    art=<>{line(124,48,124,467,muted)}{line(124,467,1100,467,muted)}
      {label(66,78,"暖")}{label(66,461,"冷")}
      {["冬","春","夏","秋","冬"].map((x,i)=><g key={i}>{label(124+240*i,517,x)}</g>)}
      {label(332,90,"● 沿海",sea)}<g opacity={fade(c)}>{label(912,90,"● 内陆",warm)}</g>
      {curve(70,a,sea)}{curve(161,c,warm)}
      <g opacity={fade(d)}>{line(603,111,603,196,green,5)}{label(310,167,"夏季内陆更热",green,29)}</g></>;
  } else if(topic==="height"){
    main="海拔与气温";sub="每升高 100 米";notes=["山脚  20 ℃","约降低 0.6 ℃","山顶  2 ℃"];
    const u=pct(a,c+38),e=Math.round(u*30)*100,x=95+643*u,y=468-384*u;
    art=<><path d="M0 525L738 84 1180 525Z" fill="#49847c"/><path d="M738 84L1180 525H852L744 278Z" fill="#25635f"/>
      <path d="M548 198L738 84 874 220 775 183 704 233 671 187Z" fill="#fff" opacity={fade(c)}/>
      {line(95,468,x,y,green,9)}{dot(x,y,19,"white")}{dot(x,y,12,warm)}
      {label(264,94,e+" 米",ink,49)}{label(264,164,(20-e*.006).toFixed(1)+" ℃",warm,54)}
      {label(976,92,"估算示意",muted,28)}{label(407,488,"山脚", "#fff")}
      <g opacity={fade(c+32)}>{label(738,57,"山顶",sea,32)}</g></>;
  } else if(topic==="monsoon"){
    main="季风换向";sub="以东亚季风区为例";notes=["夏季海风带来水汽","冬季陆风较干","降水有季节差异"];
    const winter=f>=c, begin=winter?c:a;
    art=<>{seaStrip(585)}<path d="M470 560L580 403 784 375 963 290 1180 327V560Z" fill="#69916e"/>
      {label(260,533,"海洋","white")}{label(883,488,"大陆","white")}
      {label(242,88,winter?"冬季　较干":"夏季　多雨",winter?warm:sea,42)}
      {winter?wind(969,220,224,350,warm,pct(begin,begin+68)):wind(174,350,894,246,sea,pct(begin,begin+84))}
      {!winter&&<g opacity={fade(b)}>{rain(928,92)}</g>}
      {label(524,202,winter?"陆地 → 海洋":"海洋 → 陆地",ink,35)}</>;
  } else if(topic==="currents"){
    main="沿岸与城市";sub="自然条件与人类活动";notes=["暖流增温增湿","寒流降温减湿","城市热岛"];
    const city=f>=c,cold=f>=b, color=cold?sea:warm;
    art=city?<>{box(0,421,1180,139,"#6e9971",0)}
      {[98,175,218,292,236,163,91].map((h,i)=><g key={i} transform={`translate(${257+i*92},421)`}>
        {box(0,-h,81,h,"#496378",3)}
        {Array.from({length:Math.floor(h/44)},(_,k)=><g key={k}>{box(14,-36-k*44,18,21,"#efc581",0)}{box(49,-36-k*44,18,21,"#e3eaed",0)}</g>)}</g>)}
      {[105,174,990,1078].map(x=><g key={x}>{line(x,418,x,375,green,10)}{dot(x,355,36,green)}</g>)}
      <path d="M60 295Q240 280 354 151T614 58Q790 68 861 179T1114 295" fill="none" stroke={warm} strokeWidth="9" pathLength="1" strokeDasharray={`${pct(c,c+91)} 1`}/>
      {label(154,498,"郊区","white")}{label(579,498,"城区较暖","white")}{label(1023,498,"郊区","white")}</>:
      <>{box(0,0,1180,560,"#c4e7ef",0)}<path d="M681 0Q567 90 711 249T673 560H1180V0Z" fill={cold?"#dbbe8b":"#98c29b"}/>
      {wind(416,cold?65:493,416,cold?493:65,color,pct(cold?b:a,(cold?b:a)+65))}
      {label(205,273,cold?"寒流":"暖流",color,53)}{label(202,336,cold?"流向低纬":"流向高纬",ink,32)}
      {label(951,325,cold?"降温减湿":"增温增湿",ink,44)}
      {cold?dot(946,143,60,gold):rain(946,119)}
      {label(955,492,"沿岸陆地",ink)}</>;
  } else if(topic==="errors"){
    main="判断依据";sub="别把趋势当成定律";notes=["先找水汽来源","再看地形与环流","分清温差与气温"];
    art=<>{data.rows.slice(0,3).map((row:string[],i:number)=>{
      const start=[a,b,c][i], y=28+i*178;
      return <g key={i} opacity={fade(start)}>
        {box(26,y,1128,148,"#fff",18)}
        {label(66,y+89,row[0],ink,37,"start")}
        <g opacity={fade(start+39)}>{line(70,y+77,70+row[0].length*37*pct(start+39,start+61),y+77,warm,5)}
        {label(527,y+89,row[1],warm,34)}
        {label(653,y+89,["还要看水汽与坡向","也要看水汽来源","年温差小 ≠ 全年冷"][i],green,35,"start")}</g>
      </g>})}</>;
  } else if(topic==="summary"){
    main="气候成因";sub="把六个因素串起来";notes=["热量基础","水分与温差","区域与局地调节"];
    art=<>{[0,1,3,2,4,5].map((idx,i)=>{
      const node=data.branches[idx],x=26+i%3*385,y=i<3?26:341,start=i<3?b+30*i:c+30*(i-3);
      return <g key={idx}>
        {line(591,279,x+178,i<3?210:341,f>=start?green:"#cbdada",5)}
        {box(x,y,356,187,f>=start?"#fff":"#dce8e7")}
        {label(x+178,y+69,node.label,ink,39)}
        <g opacity={fade(start)}>{label(x+178,y+132,node.children[0].label,green,33)}</g>
      </g>})}
      {box(440,231,302,96,green,48)}{label(591,291,"气候差异","white",42)}</>;
  } else {
    main="先判断，再核对";sub="西侧临海，东侧为高原";
    notes=f<d?["哪侧迎风？","哪侧降水更多？","哪侧年温差更大？"]:["西侧迎风、多雨","东侧背风、少雨","东侧年温差通常更大"];
    art=<>{seaStrip(411)}
      <path d="M260 560L380 413 681 113 954 315H1180V560Z" fill="#498476"/>
      <path d="M681 113L954 315H1180V560H656Z" fill="#b38252"/>
      {label(123,63,"西",ink,42)}{label(1050,63,"东",ink,42)}
      {label(141,534,"海洋","white")}{label(1005,499,"内陆高原","white")}
      {wind(62,350,367,349,sea,pct(a,b))}{label(198,300,"暖湿气流",sea)}
      <g opacity={fade(d)}>{wind(369,347,562,143,sea,pct(d,d+38))}{rain(400,96)}
        {label(517,466,"迎风坡","white")}{label(830,413,"背风坡","white")}</g>
      {f>=b&&f<d&&label(890,169,"哪侧多雨？",warm,39)}</>;
  }
  const active=topic==="latitude"?(f<b?0:f<c?1:2):topic==="cities"?(f>=c+48?3:phase):topic==="coast"?(f<c?0:f<d?1:2):
    topic==="monsoon"?(f<c?0:f<c+78?1:2):Math.min(phase,notes.length-1);
  return <svg data-climate={topic} viewBox="0 0 1680 560" width="1680" height="560"
      style={{position:"absolute",left:120,top:282,fontFamily:"Microsoft YaHei, sans-serif"}}>
    <defs><clipPath id="lk-climate-panel"><rect width="1180" height="560" rx="26"/></clipPath></defs>
    <g clipPath="url(#lk-climate-panel)">{box(0,0,1180,560,"#eaf3f4")}{art}</g>
    {box(1204,0,476,560,"#f2eee7",26)}
    {label(1240,75,main,ink,40,"start")}{label(1240,131,sub,muted,30,"start")}
    {notes.map((t,i)=>{
      const y=170+i*94,lit=i===active;
      return <g key={i}>{box(1226,y,432,80,lit?"#fff":"transparent",14)}
        {dot(1257,y+40,lit?9:6,lit?warm:"#b4bdbb")}
        {label(1283,y+52,t,lit?warm:ink,32,"start")}</g>})}
  </svg>;
}


export function buildScenes(spec: LessonSpec): Scene[] {
  const scenes = Array.isArray(spec.scenes) ? spec.scenes : [];
  return scenes.map((scene, index) => {
    const blocks = Array.isArray(scene.blocks) ? scene.blocks.slice(0, 4) : [];
    const climate = climateTopic(scene);
    const plan = scene.animation;
    const animated = plan?.version===1 && Array.isArray(plan.actions) && plan.actions.length>=2
      && plan.actions.every((a,i)=>a.beat===i && Number.isFinite(scene.beats?.[i]?.atFrames))
      && !scene.prediction;
    const title = String(scene.heading || "").trim();
    // Keep the previous construction visible during a short, related derivation.
    // Never carry it across a new example, a long paragraph or a changed figure.
    const previous = scenes[index - 1]?.blocks?.find(b => b.type === "solid");
    const flow = blocks.find(b => b.type === "flow");
    const steps = flow?.steps;
    const sharedFigure = previous && /法向量|二面角|空间向量|normal vector|dihedral/i.test(title)
      && !/变式|练习|example|exercise/i.test(title)
      && Array.isArray(steps) && steps.length > 0 && steps.length <= 3
      && steps.every(s => typeof s === "string" ? s.length <= 20 :
        s && String(s.title || "").length <= 20 && String(s.detail || "").length <= 25)
      && blocks.every(b => b.type === "flow" || (b.type === "card" && textOf(b).length <= 36))
      ? {...previous, drawWindow: undefined, spotSpans: undefined, dimSpans: undefined}
      : null;
    // 标题占 120–260；正文从 292 起。底部约 180px 是字幕带，
    // 内容必须收在 y≈860 以前，不能指望字幕让位。内容较少时轻微下移居中，
    // 避免表格/结论卡孤零零贴在标题下面、下方留一大片空白。
    const heights = blocks.map((block) => blockHeight(block));
    const totalH = heights.reduce((sum, h) => sum + h, 0) + Math.max(0, blocks.length - 1) * 20;
    const areaTop = title ? 292 : 220;
    const free = 850 - areaTop - totalH;
    const offset = free > 120 ? Math.min(64, Math.round(free / 4)) : 0;
    let y = areaTop + offset;
    const derivation = blocks.length>1 && blocks.every(b=>b.type==="formula");
    const lineStarts=blocks.map((b,i)=>Number.isFinite(b.revealAtFrames)?Number(b.revealAtFrames):20+i*15);
    const stagger=derivation&&lineStarts.some((t,i)=>i>0&&t<=lineStarts[i-1]+5);
    if(stagger)lineStarts.forEach((_,i)=>{lineStarts[i]=10+Math.floor(i*Math.max(30,(scene.frames||180)-40)/blocks.length)});
    const contentBlocks = blocks.map((block, i) => {
      // 出现时刻由 Python 侧按节拍算好（beats.stamp_beats）：一拍旁白对应一次画面变化。
      // 没有节拍的旧 spec 走固定 stagger，与本改动前逐帧一致。
      const stamped = Number(block.revealAtFrames);
      const delay = derivation?lineStarts[i]:Number.isFinite(stamped) && stamped >= 0 ? stamped : 20 + i * 15;
      const boardBlock=derivation?{...block,writeStep:i+1,writeUntil:lineStarts[i+1]??scene.frames}:block;
      const node = <Dimmed key={i} spans={block.dimSpans}>{block.type==="geometry" && block.motion && blocks.length===1 && !sharedFigure
        ? <MovingTriangle block={block} y={y} delay={delay} duration={scene.frames || 120}/>
        : renderBlock(boardBlock, y, delay, i, Boolean(sharedFigure), blocks.length === 1)}</Dimmed>;
      y += heights[i] + 20;
      return node;
    });
    return {
      voice: String(scene.voice || `s${index + 1}`),
      frames: Number(scene.frames) > 0 ? Number(scene.frames) : 180,
      fitCaption: scene.fitCaption,
      prediction: scene.prediction,
      content: (
        <Stage eyebrow={String(spec.title || "")} page={`${index + 1} / ${scenes.length}`}
          progress={(index + 1) / Math.max(1, scenes.length)}>
          {title ? (
            <Title kicker={String(scene.kicker || "")} x={X} y={118} w={W} size={64} delay={0}>
              {title}
            </Title>
          ) : null}
          {sharedFigure && flow ? <ConstructionReference figure={sharedFigure} flow={flow} /> : null}
          {scene.process ? <ProcessMovie scene={scene}/> : scene.physicsDemo ? <PhysicsMovie scene={scene}/> : animated && plan ? <SubjectMovie scene={scene} plan={plan} previous={scenes[index-1]?.animation} range={plan.director?scenes.flatMap(s=>s.animation?.director===plan.director?s.animation?.params.values??[]:[]):undefined}/> : climate ? <ClimateDiagram scene={scene} topic={climate}/> : contentBlocks}
        </Stage>
      ),
    };
  });
}

export const SpecLesson: React.FC<{spec: LessonSpec}> = ({spec}) => (
  <Scenes scenes={buildScenes(spec)} />
);

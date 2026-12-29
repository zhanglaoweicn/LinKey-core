// SPDX-License-Identifier: AGPL-3.0-only
// LinKey lesson clock. Frames are always local to the closest scene.
import React, {Children, createContext, forwardRef, useContext, useEffect,
  useImperativeHandle, useMemo, useRef, useState} from "react";

const clamp=(x:number,lo:number,hi:number)=>Math.max(lo,Math.min(x,hi));
const Clock=createContext({frame:0, fps:30, running:false, volume:1, speed:1,
  width:1920,height:1080,durationInFrames:1});
export const useCurrentFrame=()=>useContext(Clock).frame;
export function useVideoConfig(){
  const {fps,width,height,durationInFrames}=useContext(Clock);
  return {fps,width,height,durationInFrames};
}
export function interpolate(x:number,points:number[],values:number[],opt:any={}){
  if(points.length<2 || points.length!==values.length) throw Error("Invalid interpolation range");
  let i=1;
  while(i<points.length-1 && x>points[i]) i++;
  const span=points[i]-points[i-1];
  if(!(span>0)) throw Error("Frame positions must increase");
  let t=(x-points[i-1])/span;
  const mode=t<0?opt.extrapolateLeft:t>1?opt.extrapolateRight:null;
  if(mode==="identity") return x;
  if(mode==="clamp") t=clamp(t,0,1);
  if(opt.easing) t=opt.easing(t);
  return values[i-1]+t*(values[i]-values[i-1]);
}
const linear=(t:number)=>t;
export const Easing={
  linear, quad:(t:number)=>t*t, cubic:(t:number)=>t*t*t,
  in:(fn:any)=>fn, out:(fn:any)=>(t:number)=>1-fn(1-t),
  inOut:(fn:any)=>(t:number)=>t<0.5?fn(t*2)/2:1-fn(2-t*2)/2,
  bezier:(a:number,b:number,c:number,d:number)=>(x:number)=>{
    if(x<=0 || x>=1)return x;
    const curve=(u:number,v:number,t:number)=>3*t*(1-t)*((1-t)*u+t*v)+t*t*t;
    let lo=0, hi=1;
    for(let i=0;i<20;i++){
      const m=(lo+hi)/2;
      if(curve(a,c,m)<x)lo=m;else hi=m;
    }
    return curve(b,d,(lo+hi)/2);
  }
};
export const AbsoluteFill=forwardRef<HTMLDivElement,any>(({style,...props},ref)=>
  <div {...props} ref={ref} style={{position:"absolute",inset:0,display:"flex",flexDirection:"column",...style}}/>);
export function Sequence({from=0,durationInFrames=Infinity,layout,children,style}:any){
  const c=useContext(Clock), frame=c.frame-from;
  if(frame<0 || frame>=durationInFrames)return null;
  return <Clock.Provider value={{...c,frame}}>
    {layout==="none"?children:<AbsoluteFill style={style}>{children}</AbsoluteFill>}
  </Clock.Provider>;
}
export function Series({children}:any){
  let at=0;
  return <>{Children.toArray(children).map((child:any)=>{
    if(!React.isValidElement<any>(child))return null;
    const start=at+(child.props.offset||0);
    at=start+child.props.durationInFrames;
    return React.cloneElement(child,{from:start});
  })}</>;
}
Series.Sequence=Sequence;
export function Html5Audio({src,volume=1,muted,trimBefore=0,startFrom=0}:any){
  const sound=useRef<HTMLAudioElement>(null), c=useContext(Clock);
  useEffect(()=>{
    const a=sound.current;
    if(!a)return;
    const t=(c.frame+trimBefore+startFrom)/c.fps;
    a.volume=muted?0:clamp(c.volume*(typeof volume==="function"?volume(c.frame):volume),0,1);
    a.playbackRate=c.speed;
    if(!c.running) a.pause();
    if(Math.abs(a.currentTime-t)>(c.running?0.12:0.01))a.currentTime=t;
    if(c.running && a.paused && (!Number.isFinite(a.duration)||t<a.duration))a.play().catch(()=>{});
  },[c,src,volume,muted,trimBefore,startFrom]);
  useEffect(()=>{const a=sound.current;return ()=>a?.pause()},[src]);
  return <audio ref={sound} src={src} preload="auto" style={{display:"none"}}/>;
}
export {Html5Audio as Audio};
export const Img=(props:any)=><img {...props}/>;
function Canvas({model,component:Lesson,scale=1,inputProps}:any){
  return <Clock.Provider value={model}><div style={{position:"relative",width:model.width,
    height:model.height,overflow:"hidden",transformOrigin:"top left",transform:"scale("+scale+")"}}>
    <Lesson {...inputProps}/>
  </div></Clock.Provider>;
}
function model(p:any){
  return {width:p.compositionWidth,height:p.compositionHeight,fps:p.fps,
    durationInFrames:p.durationInFrames,frame:p.frameToDisplay||0,running:false,volume:1,speed:1};
}
export function Thumbnail(p:any){
  return <Canvas model={model(p)} component={p.component} inputProps={p.inputProps}/>;
}
function time(seconds:number){
  return Math.floor(seconds/60)+":"+String(Math.floor(seconds%60)).padStart(2,"0");
}
export const Player=forwardRef<any,any>((p,ref)=>{
  const box=useRef<HTMLDivElement>(null);
  const last=p.durationInFrames-1;
  const [scale,resize]=useState(1);
  const [clock,draw]=useState(()=>({...model(p),frame:clamp(p.initialFrame||0,0,last)}));
  const live=useRef(clock);
  const controls=useMemo(()=>{
    const bus=new EventTarget();
    let handle=0,origin=0,base=0;
    function emit(type:string){
      bus.dispatchEvent(new CustomEvent(type,{detail:{frame:live.current.frame}}));
    }
    function set(delta:any){
      const prev=live.current;
      live.current={...prev,...delta};
      draw(live.current);
      if(prev.frame!==live.current.frame) emit("frameupdate");
    }
    function reset(){origin=performance.now();base=live.current.frame}
    function pause(){
      cancelAnimationFrame(handle);
      if(live.current.running){set({running:false});emit("pause")}
    }
    function tick(now:number){
      if(!live.current.running)return;
      const frame=base+Math.floor(Math.max(0,now-origin)*live.current.fps*live.current.speed/1000);
      if(frame>last){
        if(p.loop){set({frame:0});reset()}
        else {set({frame:last});pause();emit("ended");return}
      } else if(frame!==live.current.frame)set({frame});
      if(live.current.running)handle=requestAnimationFrame(tick);
    }
    function play(){
      if(live.current.running)return;
      if(live.current.frame>=last)set({frame:0});
      set({running:true});reset();emit("play");
      handle=requestAnimationFrame(tick);
    }
    function seekTo(n:number){
      if(!Number.isFinite(n))return;
      set({frame:clamp(Math.round(n),0,last)});reset();emit("seeked");
    }
    return Object.assign(bus,{play,pause,seekTo,seek:seekTo,getCurrentFrame:()=>live.current.frame,
      isPlaying:()=>live.current.running,toggle:()=>live.current.running?pause():play(),
      setVolume:(volume:number)=>set({volume:clamp(volume,0,1)}),
      getVolume:()=>live.current.volume,mute:()=>set({volume:0}),unmute:()=>set({volume:1}),
      speed:(speed:number)=>{set({speed});reset()},
      fullscreen:()=>document.fullscreenElement?document.exitFullscreen():box.current?.requestFullscreen(),
      dispose:()=>cancelAnimationFrame(handle)});
  },[last,p.loop]);
  useImperativeHandle(ref,()=>controls,[controls]);
  useEffect(()=>{
    const el=box.current!;
    const fit=()=>resize(Math.min(el.clientWidth/p.compositionWidth,el.clientHeight/p.compositionHeight)||1);
    const observer=new ResizeObserver(fit);observer.observe(el);fit();
    if(p.autoPlay)controls.play();
    return ()=>{observer.disconnect();controls.dispose()};
  },[controls]);
  const button={background:"transparent",color:"inherit",border:0,cursor:"pointer",whiteSpace:"nowrap" as const};
  return <div ref={box} tabIndex={0} style={{...p.style,position:"relative",overflow:"hidden",background:"#101826"}}
    onKeyDown={e=>{if(e.target!==box.current)return;
      if(e.key===" "){e.preventDefault();controls.toggle()}
      if(e.key==="ArrowLeft")controls.seekTo(clock.frame-clock.fps*5);
      if(e.key==="ArrowRight")controls.seekTo(clock.frame+clock.fps*5);
    }}>
    <div style={{position:"absolute",width:clock.width*scale,height:clock.height*scale,left:"50%",top:"50%",transform:"translate(-50%,-50%)"}}
      onClick={p.clickToPlay?controls.toggle:undefined}>
      <Canvas model={clock} scale={scale} component={p.component} inputProps={p.inputProps}/>
    </div>
    {p.controls && <div style={{position:"absolute",bottom:0,left:0,right:0,padding:"7px",display:"flex",gap:6,
      alignItems:"center",color:"white",font:"12px system-ui",background:"rgba(11,24,41,.86)"}}>
      <button style={button} onClick={controls.toggle}>{clock.running?"暂停":"播放"}</button>
      <span>{time(clock.frame/clock.fps)}</span>
      <input aria-label="进度" style={{flex:1,minWidth:30}} type="range" min={0} max={last} value={clock.frame}
        onChange={e=>controls.seekTo(+e.target.value)}/>
      <span>{time((last+1)/clock.fps)}</span>
      <select aria-label="倍速" value={clock.speed} onChange={e=>controls.speed(+e.target.value)}>
        {[0.5,0.75,1,1.25,1.5,2].map(n=><option key={n} value={n}>{n}×</option>)}
      </select>
      {p.showVolumeControls && <input aria-label="音量" style={{width:"10%",maxWidth:80}} type="range" min={0} max={1} step={0.01} value={clock.volume} onChange={e=>controls.setVolume(+e.target.value)}/>}
      {p.allowFullscreen && <button style={button} onClick={()=>controls.fullscreen()?.catch(()=>{})}>全屏</button>}
    </div>}
  </div>;
});

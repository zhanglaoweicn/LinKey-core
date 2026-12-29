"use client";
import {useEffect, useRef, useState} from "react";
import {apiFetch, apiUrl} from "@/shared/api/client";

import LessonMp4Export from "./LessonMp4Export";

type Scene = {title:string; text:string; issues:string[]; picture:boolean; voice:boolean; redraw?:boolean; rewrite?:boolean};
type Report = {score:number|null; layout:string; scenes:Scene[]; versions?:{id:string;label:string;bytes?:number}[]};

export default function LessonRepair({url,initial}:{url:string;initial:number}) {
  const turn = /^\/files\/outputs\/workspace\/chat\/video_lesson\/([A-Za-z0-9_-]{1,80})\/artifacts\/lesson\.html(?:[?#].*)?$/.exec(url)?.[1];
  const [open,setOpen]=useState(false);
  const [report,setReport]=useState<Report>();
  const [index,setIndex]=useState(0);
  const [mode,setMode]=useState("timing");
  const [text,setText]=useState("");
  const [file,setFile]=useState<File>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [preview,setPreview]=useState("");
  const [notice,setNotice]=useState("");
  const [version,setVersion]=useState("");
  const [compare,setCompare]=useState(false);
  const [instruction,setInstruction]=useState("");
  const pending=useRef<AbortController|null>(null);
  const [working,setWorking]=useState(false);
  const alive=useRef(true);
  useEffect(()=>{alive.current=true;return ()=>{alive.current=false;pending.current?.abort()}},[]);
  useEffect(()=>()=>{if(preview)URL.revokeObjectURL(preview)},[preview]);
  if(!turn)return null;
  const endpoint=apiUrl("/files/outputs/lesson-repair/"+turn);
  const scene=report?.scenes[index];
  function choose(i:number,r:Report){
    setIndex(i);setText(r.scenes[i].text);setMode("timing");setFile(undefined);setError("");setInstruction("");
  }
  async function load(id="",fallback?:string){
    setBusy(true);setError("");
    try{
      const target=endpoint+"?version="+encodeURIComponent(id);
      const res=await apiFetch(target);
      if(!res.ok)throw Error("这份课件没有可用的分镜源文件。");
      const r:Report=await res.json();
      let link=fallback||"";
      if(id&&!link){
        const page=await apiFetch(target+"&html=true");
        if(!page.ok)throw Error();
        const blob=await page.blob();
        if(!alive.current)return;
        link=URL.createObjectURL(new Blob([blob],{type:"text/html"}));
      }
      setVersion(id);setPreview(link);setReport(r);setNotice(r.layout);
      choose(Math.max(0,Math.min(report?index:initial-1,r.scenes.length-1)),r);
    }catch{if(fallback)URL.revokeObjectURL(fallback);setError(fallback?"修订版已保存，请重新打开课件查看。":"未能读取分镜，请确认课件保存在本机且源文件完整。")}
    finally{setBusy(false)}
  }
  const versions=report?.versions??[];
  const size=(n:number)=>n<1048576?Math.ceil(n/1024)+" KB":(n/1048576).toFixed(1)+" MB";
  const current=versions.find(v=>v.id===version);
  async function removeVersion(){
    if(!current||busy||!window.confirm("永久删除「"+current.label+"」？原课件与其他版本保留，删除后无法恢复。"))return;
    setBusy(true);setError("");
    try{
      const res=await apiFetch(endpoint+"?version="+encodeURIComponent(current.id),{method:"DELETE",headers:{"Content-Type":"application/json"},body:"{}"});
      if(!res.ok)throw Error();
      setPreview("");setVersion("");setReport(undefined);setCompare(false);
      await load();
    }catch{setError("删除未完成，请确认没有正在进行的导出或修订，再重新打开课件。")}
    finally{setBusy(false)}
  }
  async function repair(){
    if(busy||!scene||pending.current)return;
    if(mode==="rewrite"&&!window.confirm("将本幕标题、讲稿、板书文字和修改要求发送到已配置的语言模型，并把新讲稿发送给语音服务。两项均可能收费。继续？"))return;
    if(mode==="redraw"&&!window.confirm("将本幕插图描述、标注与修改要求发送到已配置的图片服务，可能消耗额度。继续？"))return;
    if(mode==="voice"&&!window.confirm("将仅把本幕讲稿发送到设置中的语音服务，可能消耗额度。确认重新配音？"))return;
    const controller=new AbortController();pending.current=controller;setWorking(true);
    setError("");setBusy(true);
    try{
      let image="";
      if(mode==="picture"){
        if(!file||file.size>3000000)throw Error("请选择不超过 3 MB 的 PNG 或 JPEG。");
        image=await new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result));reader.onerror=()=>reject(Error("图片读取失败"));reader.readAsDataURL(file)});
      }
      const res=await apiFetch(endpoint,{signal:controller.signal,method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({index,version,mode,image,instruction,text:mode==="voice"?text.trim():""})});
      if(!res.ok){const reason=await res.json().catch(()=>({}));throw Error(typeof reason.detail==="string"?reason.detail:"修复失败，原课件已保留。")}
      const html=await res.blob();
      if(!alive.current)return;
      const link=URL.createObjectURL(new Blob([html],{type:"text/html"}));
      setWorking(false);
      const saved=res.headers.get("X-Lesson-Version");
      if(saved){await load(saved,link);return}
      setPreview(link);
      setNotice(res.headers.get("X-Lesson-Layout")==="ok"?"抽检未发现遮挡":"排版未通过或未完成抽检，请查看预览");
    }catch(e){setError(controller.signal.aborted?"已停止等待。已提交的模型请求仍可能计费，请重新打开课件核对版本。":e instanceof Error?e.message:"修复失败，原课件已保留。")}
    finally{pending.current=null;setWorking(false);setBusy(false)}
  }
  const control="rounded-lg border border-[var(--lt-line)] bg-white px-3 py-2 text-slate-800";
  return <section className="mt-3 rounded-xl border border-[var(--lt-line)] p-3 text-sm">
    <button type="button" aria-expanded={open} className="w-full text-left font-semibold" onClick={()=>{setOpen(!open);if(!open&&!report&&!busy)void load()}}>
      课件检查与单幕修复　{open?"收起":"展开"}
    </button>
    {open&&<div className="mt-3 grid gap-3">
      {report&&scene&&<>
        <label>编辑基准　<select className={control+" max-w-full"} aria-label="版本历史" disabled={busy} value={version} onChange={e=>void load(e.target.value)}><option value="">原课件</option>{report.versions?.map(v=><option key={v.id} value={v.id}>{v.label}</option>)}</select></label>
        {versions.length>0&&<div className="flex flex-wrap items-center gap-3 text-xs">
          <span>本机 {versions.length} 个修订版 · 共 {size(versions.reduce((n,v)=>n+(v.bytes??0),0))}</span>
          {current&&<button type="button" disabled={busy} className="rounded border border-red-200 px-3 py-2 text-red-700" onClick={()=>void removeVersion()}>删除当前修订版（{size(current.bytes??0)}）</button>}
        </div>}
        <p>{version?"修订版":"原课件"} · {report.score==null?"无评分":"展示检查 "+report.score+" / 100"} · {report.layout}。评分不代表知识正确率。</p>
        <div className="flex flex-wrap gap-2">
          <select disabled={busy} aria-label="选择分镜" className={control+" max-w-full"} value={index} onChange={e=>choose(Number(e.target.value),report)}>
            {report.scenes.map((s,i)=><option key={i} value={i}>{i+1} · {s.title}{s.issues.length?"（建议复核）":""}</option>)}
          </select>
          <select disabled={busy} aria-label="修复方式" className={control} value={mode} onChange={e=>{setMode(e.target.value);setText(scene.text);setInstruction("");setError("");setFile(undefined)}}>
            <option value="timing">重新编排本幕动画</option>
            {scene.voice&&<option value="voice">修改讲稿并重新配音</option>}
            {scene.rewrite&&<option value="rewrite">AI 重讲本幕并配音</option>}
            {scene.redraw&&<option value="redraw">AI 重绘插图</option>}
            {scene.picture&&<option value="picture">替换本幕插图</option>}
          </select>
        </div>
        {scene.issues.length>0&&<p className="text-amber-800">{scene.issues.join(" · ")}</p>}
        {mode==="rewrite"||mode==="redraw"?<><textarea className={control} disabled={busy} maxLength={400} aria-label="修改要求" placeholder={mode==="rewrite"?"例如：拆成两步讲，补充易错原因":"例如：使用白底，突出主要结构"} value={instruction} onChange={e=>setInstruction(e.target.value)}/><p>只处理本幕。模型服务可能收费，请勿输入个人信息。</p></>:mode==="voice"?<><textarea disabled={busy} className={control} rows={4} aria-label="本幕讲稿" maxLength={1200} value={text} onChange={e=>{setText(e.target.value);setPreview("")}}/><p>只改配音和字幕，板书内容保持不变。语音服务可能收费。</p></>:mode==="picture"?<><p>替换独立插图，不上传图片。请使用 PNG 或 JPEG，最大 3 MB。</p><input disabled={busy} type="file" accept="image/png,image/jpeg" onChange={e=>{setFile(e.target.files?.[0]);setPreview("")}}/></>:<p>根据现有旁白重新安排出现顺序和高亮，沿用画面素材。无需模型额度。</p>}
        <div><button type="button" className="rounded-lg bg-teal-700 px-4 py-2 text-white disabled:opacity-50" disabled={busy||(mode==="voice"&&!text.trim())||(mode==="picture"&&!file)} onClick={()=>void repair()}>生成修订副本</button>　成功后自动保存到本机。可选择历史版本继续编辑，原版始终保留。</div>
      </>}
      {busy&&<div role="status">{working?"正在生成修订版，请勿重复提交。":"正在读取课件…"}{working&&<button type="button" className={control} onClick={()=>pending.current?.abort()}>取消修订</button>}</div>}
      {error&&<p role="alert">{error}</p>}
      {preview&&<><p>{notice}</p><label><input type="checkbox" checked={compare} onChange={e=>setCompare(e.target.checked)}/> 与原版并排对比</label><div className={compare?"grid gap-3 lg:grid-cols-2":""}>{compare&&<div>原版<iframe sandbox="allow-scripts" title="原版对照" className="aspect-video w-full" src={apiUrl(url)}/></div>}<div>修订版
        <iframe sandbox="allow-scripts" className="aspect-video w-full" title="修订副本预览" src={preview}/></div></div>
        <a download={"LinKey-"+(version||"修订")+".html"} href={preview} className="font-semibold text-teal-700">另存完整 HTML 课件</a>{version&&<LessonMp4Export key={version} version={version} url={url} title={"LinKey-"+version}/>}</>}
    </div>}
  </section>;
}

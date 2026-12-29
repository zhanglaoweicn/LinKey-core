"use client";
import {useRef,useState} from "react";
import {apiFetch,apiUrl} from "@/shared/api/client";
import {getActiveChildId} from "@/lib/tutor-profile-api";
import {clearPasteRead,loadPasteRead,pasteOwner} from "@/lib/paste-read-cache";

export default function ReadCachePanel({fresh,disabled=false}:{
  fresh?:{current:boolean};disabled?:boolean;
}){
  const [message,setMessage]=useState("");
  const [loading,setLoading]=useState(false);
  const request=useRef(0);
  async function update(clear=false){
    const owner=pasteOwner();
    const id=++request.current;
    setLoading(true);
    setMessage("");
    try{
      const res=await apiFetch(apiUrl("/api/homework/read-cache"),{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({child_id:getActiveChildId(),clear}),
        signal:AbortSignal.timeout(8000)
      });
      const data=await res.json();
      if(!res.ok || !data.ok) throw Error();
      if(id!==request.current || pasteOwner()!==owner) return;
      if(clear) clearPasteRead();
      const recent=loadPasteRead();
      setMessage((clear?"已清理。":"")+"识别缓存 "+data.pages+" 页 · "+
        (data.bytes/1048576).toFixed(1)+" MB · 本窗口粘贴记录 "+(recent?1:0)+" 页");
    }catch{
      if(id===request.current) setMessage("无法管理缓存，请稍后重试。");
    }finally{
      if(id===request.current) setLoading(false);
    }
  }
  return <details className="my-1 px-3 py-1 text-xs" onToggle={e=>{
    if(e.currentTarget.open) void update();
  }}>
    <summary className="cursor-pointer">读题缓存</summary>
    <div className="mt-2 flex flex-wrap items-center gap-3">
      <span role="status">{loading?"正在查询…":message}</span>
      <button type="button" className="underline" disabled={loading||disabled} onClick={()=>void update(true)}>清理本档案缓存</button>
      {fresh && <label><input type="checkbox" defaultChecked={fresh.current} disabled={disabled}
        onChange={e=>{fresh.current=e.target.checked;}}/> 后续读题跳过缓存</label>}
    </div>
    <p className="my-1 text-[var(--muted-foreground)]">缓存有效期 30 分钟。清理保留已归档试卷和当前选题。重新识别可能消耗模型额度。</p>
  </details>;
}

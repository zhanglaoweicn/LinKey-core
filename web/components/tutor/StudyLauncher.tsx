"use client";

import { useEffect, useRef, useState } from "react";
import {warmTeachingRenderer} from "@/lib/teaching-renderer";
import Link from "next/link";
import { useRouter } from "next/navigation";
import dynamic from "next/dynamic";
import {normalizeImage} from "@/lib/tutor-image";
const CameraModal=dynamic(()=>import("@/components/camera/CameraCaptureModal"),{ssr:false});
const loadPicker=()=>import("@/components/chat/home/PastedImageSolveDialog");
const SelectProblem=dynamic(()=>import("@/components/chat/home/PastedImageSolveDialog"),{ssr:false});
import { Upload, Camera, ArrowRight, Clapperboard, KeyRound, MessageCircle, Shapes } from "lucide-react";
import { startSolveInChat } from "@/lib/solve-modes";

const methods = [
  { id: "deep_solve", title: "对话解题", detail: "逐步讲解，随时追问", icon: MessageCircle, sample: "解方程 3(x − 2) = 12，为什么要先除以 3？", action: "开始讲解" },
  { id: "visualize", title: "画图讲", detail: "用图示理解关系", icon: Shapes, sample: "用图解释为什么 1/2 和 2/4 一样大。", action: "开始画图" },
  { id: "video_lesson", title: "视频课件", detail: "分步演示，可导出 MP4", icon: Clapperboard, sample: "讲解杠杆平衡条件，用一个例子演示力臂变化。", action: "生成课件" },
] as const;

const stages: Record<string, { hint: string; examples: string[] }> = {
  primary_low: {
    hint: "拍一道题，或者点下面的例子。我们可以画出来，慢慢数。",
    examples: ["原来有 8 个苹果，送出 3 个，还剩几个？", "请画出 12 颗糖，平均分给 3 个小朋友。", "演示怎样把 8 和 5 凑成 10 再相加。"],
  },
  primary_high: {
    hint: "写下题目和卡住的地方。遇到分数或面积题，可以试试画图讲。",
    examples: ["一根绳子长 12 米，用去四分之一，还剩多少米？", "用折纸图说明为什么 1/2 和 2/4 一样大。", "演示怎样把平行四边形拼成长方形。"],
  },
  junior: {
    hint: "把题目和你做到的那一步写下来，找出下一步的依据。",
    examples: methods.map(method => method.sample),
  },
  senior_high: {
    hint: "写下已知条件和你的思路。可以追问适用范围，也可以比较不同解法。",
    examples: ["求函数 x + 1/x 在 x > 0 时的最小值，比较两种解法。", "画图解释导数的正负与函数单调性的关系。", "演示如何将平抛运动分解为两个方向的运动。"],
  },
};

export default function StudyLauncher({video, configured, newcomer = false, heroCamera = false, profileId, gradeBand}: {
  video: boolean; configured: boolean | null; newcomer?: boolean; heroCamera?: boolean; profileId?: string; gradeBand?: string
}) {
  const stage = stages[gradeBand ?? ""];
  const guideKey = profileId ? "linkey.ask-guide.v1." + profileId : null;
  const [guide, setGuide] = useState(false);
  useEffect(() => {
    if (!guideKey || !newcomer) return;
    try { setGuide(!localStorage.getItem(guideKey)); } catch { setGuide(true); }
  }, [guideKey, newcomer]);
  function dismissGuide() {
    setGuide(false);
    try { if (guideKey) localStorage.setItem(guideKey, "seen"); } catch { /* 本次仍可关闭 */ }
  }
  const router = useRouter();
  const input = useRef<HTMLTextAreaElement>(null);
  const [question, setQuestion] = useState("");
  const [index, setIndex] = useState(0);
  const [sending, setSending] = useState(false);
  const choices = methods.slice(0, video ? 3 : 2);
  const current = choices[index] ?? choices[0];
  const example = stage?.examples[choices.indexOf(current)] ?? current.sample;
  function tryExample() {
    if (question.trim() || image || busy || sending) return;
    setQuestion(example);
    input.current?.focus();
  }
  const picker=useRef<HTMLInputElement>(null);
  const [pages,populate]=useState<string[]>([]);
  const [page,choosePage]=useState(0);
  const [busy,loading]=useState(false);
  const [error,report]=useState("");
  const [camera,openCamera]=useState(false);
  const [selecting,select]=useState(false);
  const [preview,zoom]=useState(false);
  const image=pages[page];
  const [draftPreview,setDraftPreview]=useState("");
  useEffect(()=>{
    if(!draftPreview)return;
    return ()=>URL.revokeObjectURL(draftPreview);
  },[draftPreview]);
  useEffect(()=>{
    if(!image && !busy && !camera)return;
    // Load code only. Never start recognition or model calls speculatively.
    void loadPicker().catch(()=>{});
    if(image)router.prefetch?.("/tutor/chat");
  },[image,busy,camera,router]);
  const preparing=Boolean(image||question.trim());
  useEffect(()=>{
    if(!preparing)return;
    const timer=setTimeout(()=>{
      void warmTeachingRenderer(current.id);
      if(!image)router.prefetch?.("/tutor/chat");
    },120);
    return ()=>clearTimeout(timer);
  },[preparing,current.id,image,router]);
  async function attach(files:File[]){
    if(busy||sending||!files.length)return;
    if(files.length!==1){report("每次请选择一个文件，多张试卷请用上方的「导入整卷」。");return}
    let file=files[0];
    const ext=file.name.split(".").pop()?.toLowerCase();
    if(!file.type||file.type==="application/octet-stream"){
      const mime=ext==="pdf"?"application/pdf":ext&&["jpg","jpeg","png","webp","bmp","gif"].includes(ext)?"image/"+(ext==="jpg"?"jpeg":ext):"";
      if(mime)file=new File([file],file.name,{type:mime});
    }
    if(file.size>30*1024*1024){report("文件超过 30 MB，请压缩后重试。");return}
    loading(true);report("");
    try{
      let next:string[];
      if(/\.(pdf|docx)$/i.test(file.name)||file.type==="application/pdf"){
        const data=/\.docx$/i.test(file.name)
          ?await (await import("@/lib/docx-pages")).docxToPages(file)
          :await (await import("@/lib/homework-api")).pdfToPages(file);
        if(!data.ok||!data.pages?.length){report(("error" in data && typeof data.error==="string" && data.error)||"无法转换文档，请检查文件或改用截图。");return}
        next=data.pages.map(p=>p.data_url);
        if(data.total&&data.total>next.length)report("文档共 "+data.total+" 页，仅导入前 "+next.length+" 页。其余页请单独导入。");
      }else if(file.type.startsWith("image/")){
        // Only for painting the local thumbnail. Never store or submit this URL.
        if(/^image\/(jpeg|png|webp)$/i.test(file.type) && typeof URL.createObjectURL==="function"){
          try{setDraftPreview(URL.createObjectURL(file))}catch{/* normalized preview still works */}
        }
        next=[await normalizeImage(file)];
      }else{report("请选择图片、PDF 或 Word（.docx）文件。");return}
      choosePage(0);populate(next);
    }catch{report("读取失败，请检查文件是否损坏、加密，或改用截图。")}
    finally{setDraftPreview("");loading(false)}
  }
  useEffect(()=>{
    const paste=(e:ClipboardEvent)=>{
      if(e.defaultPrevented||selecting||camera||preview||document.querySelector('dialog[open],[role="dialog"]'))return;
      if(e.target instanceof Element&&e.target.closest('input,textarea,[contenteditable=true]'))return;
      const files=Array.from(e.clipboardData?.files||[]);
      if(files.length){e.preventDefault();void attach(files)}
    };
    document.addEventListener("paste",paste);
    return ()=>document.removeEventListener("paste",paste);
  });
  const tool="inline-flex items-center gap-1.5 rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-2 text-sm font-medium disabled:opacity-50";
  const submit = () => {
    if ((!question.trim() && !image) || busy || sending || camera || selecting || preview) return;
    if(image&&current.id==="video_lesson"){select(true);return}
    setSending(true);
    const result=startSolveInChat({ mode:current.id, text:question.trim(),...(image?{imageDataUrl:image}:{}) }, href => router.push(href));
    if (result !== false) dismissGuide();
    if(result===false){setSending(false);report("临时存储不足或不可用，未发送。请缩小图片或框选单题后重试。")}
  };
  return <section aria-label="选择讲解方式" className="lk-launch">
    <div className="lk-guide">
      <div className="flex items-center justify-between gap-2">
        <strong>{guide ? "第一次提问" : "问一道题"}</strong>
        <button type="button" className="lt-link" aria-expanded={guide}
          onClick={() => guide ? dismissGuide() : setGuide(true)}>{guide ? "收起引导" : "怎么提问？"}</button>
      </div>
      {guide && <div className="mt-2 rounded-xl bg-[var(--lt-surface-2)] p-3">
        <p>{stage?.hint ?? "拍题、打字或选一个例子，再点右下角的按钮。"}</p>
        <div className="mt-2 flex flex-wrap items-center gap-3">
          {!preparing && <button type="button" disabled={busy || sending} className="lt-btn lt-btn-soft lt-btn-sm"
            onClick={tryExample}>填入例题</button>}
          <span aria-live="polite">{preparing ? `题目还没发送。检查后点「${image && current.id === "video_lesson" ? "读题并核对" : current.action}」。` : "例题只会填入输入框，可以改写。"}</span>

        </div>
      </div>}
    </div>
    <div className="lk-methods" role="group" aria-label="讲解方式">
      {choices.map(({ id, title, detail, icon: Icon }, i) =>
        <button type="button" key={id} aria-pressed={current.id === id} data-mode={id}
          onClick={() => {setIndex(i); input.current?.focus();}}>
          <span><Icon size={21} /></span><span><strong>{title}</strong><small>{detail}</small></span>
        </button>)}
    </div>
    <div className="lk-compose" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();void attach(Array.from(e.dataTransfer.files))}}
      onPaste={e=>{const files=Array.from(e.clipboardData.files||[]);if(files.length){e.preventDefault();e.stopPropagation();void attach(files)}}}>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <input ref={picker} hidden type="file" aria-label="选择题目文件" accept="image/*,.pdf,.docx"
          onChange={e=>{void attach(Array.from(e.target.files||[]));e.target.value=""}}/>
        <button type="button" className={tool} disabled={busy||sending} onClick={()=>picker.current?.click()}><Upload size={15}/>{image?"更换文件":"上传图片或文件"}</button>
        <button type="button" id="lk-home-camera" hidden={heroCamera} className={heroCamera ? "hidden" : tool} disabled={busy||sending} onClick={()=>openCamera(true)}><Camera size={15}/>拍照</button>
        <small className="text-[var(--lt-muted)]">图片、PDF、DOCX · 可拖入文件或 Ctrl+V 粘贴截图</small>
      </div>
      {busy&&<div className="flex items-center gap-3" role="status">
        {draftPreview&&<img className="h-20 w-28 rounded-lg border object-contain" alt="正在处理的本地预览" src={draftPreview}/>}
        <span>{draftPreview?"正在校正方向和压缩题图…":"正在读取文件…"}</span>
      </div>}
      {error&&<p role="alert" className="text-sm text-red-700">{error}</p>}
      {!busy&&image&&<div className="my-2 flex flex-wrap items-center gap-3 text-sm">
        <button type="button" aria-label="放大题图" onClick={()=>zoom(true)}><img alt="待讲解题图" src={image} className="h-20 w-28 rounded-lg border object-contain"/></button>
        {pages.length>1&&<label>仅讲当前页 <select aria-label="选择题目页" value={page} onChange={e=>choosePage(Number(e.target.value))}>
          {pages.map((_,i)=><option key={i} value={i}>第 {i+1} / {pages.length} 页</option>)}
        </select></label>}
        <button type="button" className={tool} disabled={busy||sending} onClick={()=>select(true)}>多道题？识别并框选</button>
        <button type="button" className={tool} disabled={busy||sending} onClick={()=>{populate([]);report("")}}>移除</button>
        <small className="w-full text-[var(--lt-muted)]">{current.id==="video_lesson"?"先读题并核对，再生成课件。":"整页可直接讲解。"}识别或讲解可能调用在线模型，请先遮住姓名等信息。</small>
      </div>}
      {preview&&<dialog ref={node=>{if(node&&!node.open)node.showModal()}} onClose={()=>zoom(false)} className="m-auto max-w-[92vw] rounded-xl p-3">
        <button type="button" className={tool} onClick={()=>zoom(false)}>关闭预览</button>
        <img src={image} alt="题图预览" className="max-h-[78vh] max-w-full object-contain"/>
      </dialog>}

      <textarea id="lk-home-question" ref={input} rows={2} value={question} aria-label="题目或知识点"
        onChange={e => setQuestion(e.target.value)}
        placeholder={image?"可选：写下你没看懂的地方，或指定讲第几题…":current.id === "video_lesson" ? "输入题目或知识点，说明你希望课件重点讲什么…" : (guide ? "在这里写下题目或粘贴截图…" : stage?.hint ?? "输入或粘贴一道题，也可以写下你没看懂的那一步…")}
        onKeyDown={e => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !e.nativeEvent.isComposing) {
            e.preventDefault(); submit();
          }
        }}/>
      <div className="lk-tools">
        {guide && !preparing ? <span /> : !question.trim() && !image ? <button className="lk-example" type="button"
          onClick={tryExample}>试一题 · {example}</button>
          : <small>{current.id === "video_lesson" ? "先生成交互课件，之后可导出视频" : "尚未发送 · Ctrl + Enter 发送"}</small>}
        <button type="button" className="lt-btn lt-btn-primary" onClick={submit}
          disabled={(!question.trim() && !image) || busy || sending}>
          {sending ? "正在打开…" : image&&current.id==="video_lesson"?"读题并核对":current.action}<ArrowRight size={16}/></button>
      </div>
    </div>
    {camera&&<CameraModal open onClose={()=>openCamera(false)} onCapture={file=>void attach([file])}/>}
    {selecting&&image&&<SelectProblem imageDataUrl={image} onClose={()=>select(false)} preferred={{id:current.id,title:current.title,note:question.trim()}}/>}
    {configured !== true && <div className="lk-model" style={{flexWrap:"wrap"}} role="status">
      <KeyRound size={16}/><span>{configured === null ? "暂时无法确认 AI 连接。可以先做离线实验。" : "讲题和识图需要连接 AI，可以请家长帮忙设置。"}</span>
      <Link href="/tutor/offline">直接做离线实验 · 学微课</Link>
      <Link href="/tutor/settings">设置 AI 连接 <ArrowRight size={14}/></Link>
    </div>}
  </section>;
}

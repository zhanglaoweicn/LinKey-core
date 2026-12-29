"use client";
/**
 * PastedImageSolveDialog — 复制图片粘贴到输入框后的「单图读题 → 选哪道题 → 选解题方式」。
 *
 * 对齐拍摄 / 导入的完整链路：粘贴的图片不再直接当普通附件发送，而是先读题
 * 圈出所有题，用户点选某一道，再选「讲这道题 / 先讲思路 / 动画解题 /
 * 画图讲 / 生成视频」，最后通过统一交接管线进入 /tutor/chat 的 ChatWorkspace。
 *
 * 解题方式、顺序和提示词来自 `lib/solve-modes`，与画布、题目列表、相机一致。
 *
 * 复用与 canvas 点题卡片同源的读题管线（readHomeworkPage）与题图裁切
 * （cropProblemImage），保证「选哪道题」和「用哪种方式」与拍摄流程完全一致。
 */

import ReadCachePanel from "@/components/solve/ReadCachePanel";
import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { useRouter } from "next/navigation";
import { Loader2, Maximize2, Plus, ScanLine, X } from "lucide-react";
import { problemPromptText, readHomeworkPage, type HomeworkProblem } from "@/lib/homework-api";
import { cropProblemImage, safeCropMargin } from "@/lib/problem-crop";
import { bbox1000, bboxStyle } from "@/lib/bbox";
import { savePasteRead, samePaste, pasteOwner, originalKey } from "@/lib/paste-read-cache";
import {
  INSTANT_SOLVE_MODES,
  startSolveInChat,
  type SolveModeId,
} from "@/lib/solve-modes";
import QuestionReview from "@/components/solve/QuestionReview";
import { QuestionScope, combineQuestion, type Scope } from "@/components/solve/QuestionScope";
import { readingStem, questionBadge, questionLabel, missingNumbers } from "@/lib/question-label";
import SolveModePicker from "@/components/solve/SolveModePicker";
import ProblemCrop from "@/components/common/ProblemCrop";
import ProblemImagePreview from "@/components/solve/ProblemImagePreview";


interface PastedImageSolveDialogProps {
  preferred?:{id:SolveModeId;title:string;note:string};
  imageDataUrl: string;
  onClose: () => void;
  /** 已读过的同一张图：直接进入选题，不重复读题。 */
  initialProblems?: HomeworkProblem[];
}

// bbox 归一化收拢到 lib/bbox（2026-12-09）：按分量判栅格/归一化单位，
// 修掉"同一数组混用两种单位 → 框被裁掉"。

export function mergeReviewed(list: HomeworkProblem[], selected: HomeworkProblem, next: HomeworkProblem) {
  const box = bbox1000(next.bbox);
  const edited = list.map(p => p === selected ? next : p);
  if (!box || !next.id.startsWith("manual-")) return edited;
  const [x,y,w,h] = box;
  const matches = list.filter(p => {
    if (p === selected) return false;
    const other = bbox1000(p.bbox);
    if (!other) return false;
    const [a,b,c,d] = other;
    const area = Math.max(0, Math.min(x+w,a+c)-Math.max(x,a)) *
                 Math.max(0, Math.min(y+h,b+d)-Math.max(y,b));
    const iou = area / (w*h+c*d-area);
    const tokens = (t:string) => t.normalize("NFKC").replace(/^\s*\d+[.、]\s*/, "").replace(/[^0-9A-Za-z\u4e00-\u9fff]/g,"").replace(/U/g,"");
    const one=tokens(next.question_text), two=tokens(p.question_text);
    return iou >= .8 || (area >= .85*Math.min(w*h,c*d) && Math.min(one.length,two.length)>=6 &&
      (one.includes(two) || two.includes(one)));
  });
  return matches.length===1 ? edited.filter(p=>p!==matches[0]) : edited;
}

export function mathReadWarning(p: HomeworkProblem) {
  if (/则\s*[=＝]\s*$|[,，]{2,}/.test(p.question_text)) return "题干可能缺少符号或下标，请对照原图补全。";
  if (/多项式/.test(p.question_text) && /ax\s*[+＋]\s*ax/.test(p.question_text))
    return "多项式可能漏读了指数或下标，请与原图核对。";
  const keys=Object.keys(p.options??{}).filter(k=>p.options?.[k]?.trim());

  const suspect = keys.filter(k => /NH(?=\s*(?:可用|用|能用|气体|可被))/.test(p.options?.[k] || ""));
  if (suspect.length) return "选项 " + suspect.join("、") + " 的 NH 后可能缺下标，请对照原图核对化学式。";
  const marks = Object.entries(p.options || {}).filter(([,v]) =>
    /[+＋]\s*(?:0|[oO]{2})\s*[)）]|已知集合/.test(v)).map(([k]) => k);
  if (marks.length) return "请对照原图核对选项 " + marks.join("、") + "，尤其注意 0、∞ 和区间端点。";
  if(keys.length && keys.length<4 && keys.every(k=>/^[ABCD]$/.test(k)))
    return "只读到 "+keys.length+" 个选项，请对照原图检查漏项。";
  if (/集合/.test(p.question_text) && /[A-Z]\s*U\s*[A-Z]/.test(p.question_text))
    return "请核对原图中的并集符号 ∪ 和集合边界。";
  return "";
}

/**
 * 读题结果的顺序经常不是页面顺序（2026-12-07 密卷实测：1、3、5、6、9、11、
 * 12、A、4、命题、10）。用户按题号找会完全找不到，所以先按题框位置排：
 * 单栏从上到下；两栏先左栏再右栏。
 */
function orderProblems(list: HomeworkProblem[]): HomeworkProblem[] {
  if (list.length < 2) return list;
  const items = list.map((problem, index) => ({ problem, index, box: bbox1000(problem.bbox) }));
  if (items.some((item) => !item.box)) return list;
  const lefts = items.map((item) => (item.box as number[])[0]);
  const twoColumn = Math.max(...lefts) - Math.min(...lefts) > 380;
  items.sort((a, b) => {
    const [ax, ay] = a.box as number[];
    const [bx, by] = b.box as number[];
    if (twoColumn) {
      const ac = ax > 450 ? 1 : 0;
      const bc = bx > 450 ? 1 : 0;
      if (ac !== bc) return ac - bc;
    }
    return ay - by || ax - bx || a.index - b.index;
  });
  return items.map((item) => item.problem);
}

/** 用 canvas 按 bbox 裁一个保持比例的缩略图（不解码到服务端）。 */
function shortQuestion(text: string): string {
  const flat = String(text || "").replace(/\s+/g, " ").trim();
  return flat.replace(/^\d{1,2}\s*[.．、]\s*/, "");
}

/** 读题偶尔把某题的选项单独切成一段（“A. [1,)”）。它不是一道题，选中只会
 *  让模型讲半截选项；列表里直接忽略，并在标题里说明忽略了几段。 */
function isOptionFragment(text: string): boolean {
  const flat = String(text || "").replace(/\s+/g, " ").trim();
  if (!flat || flat.length > 80) return false;
  if (!/^[A-DＡ-Ｄ]\s*[.．、·]/.test(flat)) return false;
  return !/[?？]|求|已知|若|证明|计算/.test(flat);
}

/** 读题偶尔把材料导语、页脚也切成一段（“资兴作为……回答第9~11题。”
 *  “高三地理 第4页（共10页）”）。它们没有题号也没有选项，选中只会让
 *  模型讲一段背景或页码；列表里必须当成材料而不是题目。 */
function isNonQuestion(text: string): boolean {
  const flat = String(text || "").replace(/\s+/g, " ").trim();
  if (!flat) return true;
  if (/^(?:考生)?注意事项[:：]?/.test(flat) && /考生号|答题卡|答卷前/.test(flat) && !/题[：:]\s*求/.test(flat)) return true;
  const hasQno = /^\s*\d{1,2}\s*[.．、]/.test(flat);
  const hasOptions = /(^|\s)[A-DＡ-Ｄ]\s*[.．、]/.test(flat);
  if (hasQno || hasOptions) return false;
  if (/第\s*\d+\s*页/.test(flat)) return true;
  return /(?:完成|回答|据此完成)\s*第?\s*\d+\s*[~～\-—－至到、,，]\s*\d+\s*题/.test(flat);
}

/** 小图/低清页的 OCR 框偶尔全挤在页首一条窄带里（2026-12-07 物理卷：
 *  4 道题的框都落在整页 6%–17% 高度），按框裁图只会裁到“注意事项”。
 *  框明显不可信时改用整页原图，让模型按题干自己找。 */
// 仅处理单栏连续题。读题服务有时把邻题的文字块误判为本题的配图。
export function refineExamRows(list: HomeworkProblem[], ink: number[]) {
  const rows = list.filter(p=>!isNonQuestion(p.question_text) && !isOptionFragment(p.question_text))
    .map(p=>({p,b:bbox1000(p.bbox)})).sort((a,b)=>(a.b?.[1]??0)-(b.b?.[1]??0));
  if (rows.length<3 || rows.some(({b})=>!b || b[0]>180 || b[2]<510)) return list;
  const cuts = new Map<HomeworkProblem,number[]>();
  const changes = new Map<HomeworkProblem,HomeworkProblem>();
  for (const {p,b} of rows) cuts.set(p,[...b!]);
  for(let i=1;i<rows.length;i++){
    const prev=rows[i-1].p, next=rows[i].p;
    if([prev,next].some(p=>p.id.startsWith("manual-"))) continue;
    const a=cuts.get(prev)!, b=cuts.get(next)!;
    const gap=b[1]-a[1]-a[3];
    if(Math.abs(gap)>22 || !ink.length || Math.abs(gap)<.1) continue;
    const scale=ink.length/1000;
    const target=(gap>0 ? b[1]+7 : b[1]-gap/2)*scale;
    let best=-1, score=Infinity;
    for(let y=Math.max(1,Math.floor(target-9*scale));y<=Math.min(ink.length-2,target+9*scale);y++){
      const penalty=ink[y]*3+ink[y-1]+ink[y+1]+Math.abs(y-target);
      if(penalty<score){score=penalty;best=y}
    }
    const split=best/scale;
    if(best<0 || ink[best]>5 || split-a[1]<15 || b[1]+b[3]-split<15) continue;
    a[3]=split-a[1]; b[3]+=b[1]-split; b[1]=split;
  }
  for(const {p} of rows){
    if(p.id.startsWith("manual-"))continue;
    const b=cuts.get(p)!, fig=bbox1000(p.figure_bbox);
    const overlaps = fig && rows.some(({p:other})=>{
      const q=cuts.get(other)!;
      return other!==p && Math.min(q[1]+q[3],fig[1]+fig[3])-Math.max(q[1],fig[1])>.32*fig[3];
    });
    const otherText = overlaps && !/如图|图中|下图|见图|共用图/.test(p.question_text);
    const original=bbox1000(p.bbox)!;
    if(otherText || b.some((v,i)=>Math.abs(v-original[i])>.1))
      changes.set(p,{...p,bbox:b,figure_bbox:otherText?null:p.figure_bbox});
  }
  return list.map(p=>changes.get(p)??p);
}

function pageInk(img: HTMLImageElement) {
  try {
    const canvas=document.createElement("canvas");
    canvas.width=Math.min(720,img.naturalWidth);
    canvas.height=Math.min(2000,img.naturalHeight);
    const ctx=canvas.getContext("2d");
    if(!ctx)return [];
    ctx.drawImage(img,0,0,canvas.width,canvas.height);
    const pixels=ctx.getImageData(0,0,canvas.width,canvas.height).data;
    const ink=Array<number>(canvas.height).fill(0);
    for(let i=0;i<pixels.length;i+=4)if(pixels[i]<160 && pixels[i+3]>128)ink[Math.floor(i/4/canvas.width)]++;
    return ink;
  } catch { return []; }
}

function hasUnreliableLayout(list: HomeworkProblem[], selected: HomeworkProblem): boolean {
  const box = bbox1000(selected.bbox);
  if (!box) return true;
  const [x, y, w, h] = box;
  return list.some(problem => {
    if (problem === selected || String(problem.id).startsWith("manual-")) return false;
    const other = bbox1000(problem.bbox);
    if (!other) return false;
    const [a, b, c, d] = other;
    const dx = Math.min(x+w, a+c) - Math.max(x, a);
    const dy = Math.min(y+h, b+d) - Math.max(y, b);
    return dx > 0 && dy > 0 && dx*dy > 0.6*Math.min(w*h, c*d);
  });
}

type ReadState = "reading" | "done" | "empty" | "failed";

export default function PastedImageSolveDialog({
  imageDataUrl,
  onClose,
  preferred,
  initialProblems,
}: PastedImageSolveDialogProps) {
  const router = useRouter();
  const hasCached = Boolean(initialProblems && initialProblems.length > 0);
  const [problems, setProblems] = useState<HomeworkProblem[]>(initialProblems ?? []);
  const [readState, setReadState] = useState<ReadState>(hasCached ? "done" : "reading");
  const [pageImage, setPageImage] = useState(imageDataUrl);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<HomeworkProblem | null>(null);
  const panel=useRef<HTMLDivElement>(null);
  useEffect(()=>{if(selected && panel.current)panel.current.scrollTop=0},[selected]);
  const [zoomImage, setZoomImage] = useState(false);

  // 原图放大覆层支持 Esc 关闭（2026-12-09 a11y）：题目卡预览有 Esc，这里原来没有。
  useEffect(() => {
    if (!zoomImage) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setZoomImage(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [zoomImage]);
  /** 已选题的原题图放大（2026-12-08）：缩略图太小，看不清图上的标注。 */
  const [previewProblem, setPreviewProblem] = useState<HomeworkProblem | null>(null);
  const [busy, setBusy] = useState(false);
  // 读题可能卡在模型/网络上：必须能取消、能重试，并且把已用时间显示出来。
  // 之前只有一个无上限的转圈，单次轮询挂起时弹窗会永远停在这里。
  const [elapsed, setElapsed] = useState(0);
  // OCR 偶尔整题漏切（2026-12-07 生物卷第 1 题）：允许用户在缩略图上
  // 手动框一块补题，不把“没识别到”变成无路可走。
  const [editing,setEditing] = useState(false);
  const [redraw,setRedraw] = useState<HomeworkProblem | null>(null);
  const [drawMode, setDrawMode] = useState(false);
  const [drawRect, setDrawRect] = useState<[number, number, number, number] | null>(null);
  const drawStartRef = useRef<{ x: number; y: number } | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const runIdRef = useRef(0);

  const [owner]=useState(pasteOwner);
  const [reused,setReused]=useState(hasCached);
  const [refreshing,setRefreshing]=useState(false);
  const original=useRef<string|undefined>(undefined);
  const startRead = useCallback(async (reuse=false) => {
    const runId = runIdRef.current + 1;
    runIdRef.current = runId;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setReadState("reading");
    setError("");
    setProblems([]);
    setSelected(null);
    setElapsed(0);
    try {
      const hit=reuse ? await samePaste(imageDataUrl,owner) : null;
      if(runId!==runIdRef.current || controller.signal.aborted) return;
      if(owner!==pasteOwner()){setReadState("failed");setError("学习档案已切换，请关闭后重新导入。");return;}
      if(hit){
        original.current=hit.original;
        setPageImage(hit.imageDataUrl);
        setProblems(hit.problems);
        setReused(true);
        setReadState("done");
        return;
      }
      const res = await readHomeworkPage({ imageDataUrl, signal: controller.signal });
      if (runId !== runIdRef.current) return;
      if (res.kind === "aborted") {
        setReadState("failed");
        setError("已取消读题，可重试");
        return;
      }
      if (!res.ok) {
        setReadState("failed");
        setError(res.error || "读题失败，请重试");
        return;
      }
      const list = res.problems ?? [];
      if (list.length === 0) {
        setReadState("empty");
        return;
      }
      setProblems(list);
      setReadState("done");
      const aligned = res.image?.space === "corrected" && res.image.url?.startsWith("data:image/")
        ? res.image.url : imageDataUrl;
      setPageImage(aligned);
      const digest=aligned!==imageDataUrl ? await originalKey(imageDataUrl) : undefined;
      if(runId===runIdRef.current && !controller.signal.aborted){
        original.current=digest;
        savePasteRead(aligned,list,digest,owner);
      }
    } catch {
      if (runId !== runIdRef.current) return;
      setReadState("failed");
      setError("读题失败，请重试");
    }
  }, [imageDataUrl,owner]);

  // 只读一次：弹窗打开即读题，避免重挂载重复计费；离开弹窗时中断挂起请求。
  // 同一张图已经读过（“再选一题”）时初始 state 直接是 done，不再请求。
  useEffect(() => {
    if (hasCached) return ()=>{runIdRef.current++;abortRef.current?.abort();};
    // setTimeout 而不是直接调用：startRead 会同步 setState，放进 effect 体会
    // 触发 react-hooks/set-state-in-effect；延到下一个任务同样只跑一次。
    const timer = window.setTimeout(() => void startRead(true), 0);
    return () => {
      window.clearTimeout(timer);
      runIdRef.current += 1;
      abortRef.current?.abort();
    };
  }, [hasCached, startRead]);

  useEffect(() => {
    if (readState !== "reading") return;
    const startedAt = Date.now();
    const timer = window.setInterval(() => {
      setElapsed(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [readState]);

  async function refreshPage(){
    if(busy || refreshing || owner!==pasteOwner()) return;
    const run=++runIdRef.current;
    const controller=new AbortController();
    abortRef.current=controller;
    setRefreshing(true);
    setBusy(true);
    setError("");
    try{
      const res=await readHomeworkPage({imageDataUrl,refresh:true,signal:controller.signal});
      if(run!==runIdRef.current || controller.signal.aborted || owner!==pasteOwner()) return;
      if(!res.ok || !res.problems?.length){
        setError("重新识别未成功，已保留上次结果。");
        return;
      }
      const aligned=res.image?.space==="corrected" && res.image.url?.startsWith("data:image/") ? res.image.url : imageDataUrl;
      const digest=aligned!==imageDataUrl ? await originalKey(imageDataUrl) : undefined;
      if(run!==runIdRef.current || controller.signal.aborted || owner!==pasteOwner()) return;
      original.current=digest;
      setSelected(null);
      setPageImage(aligned);
      setProblems(res.problems);
      setReused(false);
      savePasteRead(aligned,res.problems,digest,owner);
    }catch{
      if(run===runIdRef.current) setError("重新识别未成功，已保留上次结果。");
    }finally{
      if(run===runIdRef.current){setRefreshing(false);setBusy(false);}
    }
  }

  function missingQuestion(text?: string) {
    const value = text?.trim() || "";
    return !value || /^[（(]?(手动框选的题目|题干见附图)[）)]?$/.test(value)
      || (/homework-\d{14}\.jpg/i.test(value) && /手动框选的题目|深度解题|题干见附图/.test(value));
  }
  const reviewed = useRef(new WeakSet<HomeworkProblem>());
  const [scope,setScope]=useState<Scope>({});
  useEffect(()=>setScope({}),[selected]);
  const onChoose = useCallback(
    async (mode: SolveModeId) => {
      if (!selected || busy) return;
      if(owner!==pasteOwner()){setError("学习档案已切换，请关闭后重新导入。");return;}
      setBusy(true);
      setError("");
      const run=runIdRef.current;
      const manual = String(selected.id).startsWith("manual-");
      if (!missingQuestion(selected.question_text) && !reviewed.current.has(selected) &&
          (manual || mathReadWarning(selected))) {
        setBusy(false);
        setEditing(true);
        return;
      }
      const useFullPage = !manual && hasUnreliableLayout(problems, selected);
      try {
        // 与画布 / 题目列表 / 相机同一份解题方式和提示词；这里只负责裁题图。
        const cropped = useFullPage
          ? ""
          : await cropProblemImage(
              pageImage,
              selected.bbox,
              1400,
              selected.figure_bbox,
              manual ? 0 : safeCropMargin(selected,problems),
            );
        if (!useFullPage && !cropped) {
          setError("裁图失败，请返回重新框选或重新导入图片。");
          setBusy(false);
          return;
        }
        if(run!==runIdRef.current)return;

        if (missingQuestion(selected.question_text)) {
          if (!cropped) {
            setBusy(false);
            setError("请重新框选一道完整的题目，或补充题干。");
            return;
          }
          const controller=new AbortController();
          abortRef.current=controller;
          const read=await readHomeworkPage({imageDataUrl:cropped,signal:controller.signal});
          if(run!==runIdRef.current)return;
          const item=read.ok&&read.problems?.length===1?read.problems[0]:null;
          if (!item || missingQuestion(item.question_text)) {
            setBusy(false);
            setError("未识别到一道完整的题目，尚未发送。请核对选区，若是聊天截图请重新导入原题，或点「核对题干和选项」补充。");
            return;
          }
          const updated = {...selected, question_text:item.question_text, options:item.options};
          setProblems(prev => prev.map(p => p === selected ? updated : p));
          setSelected(updated);
          setBusy(false);
          setEditing(true);
          return;
        }
        const combined=await combineQuestion([{n:1,image:pageImage,problems}],0,problems.indexOf(selected),scope,
          problemPromptText(selected),useFullPage?pageImage:cropped||undefined);
        if(run!==runIdRef.current)return;
        if(owner!==pasteOwner()){setBusy(false);setError("学习档案已切换，请关闭后重新导入。");return;}
        const result=startSolveInChat(
          {
            mode,
            text: preferred?.note ? combined.text+"\n"+preferred.note : combined.text,
            imageDataUrl: combined.image,
            ...(useFullPage || !cropped || !combined.image ? { checkImage: true } : {}),
          },
          (href) => {
            // ChatWorkspace 只在**挂载时**消费 pending payload。粘贴发生在聊天页
            // 本身时，router.push 同路由不会重挂载；重载“当前会话”又会在已有
            // session 的恢复流程里丢掉交接（实测：弹窗关了但没发题）。
            // 统一跳到新的 /tutor/chat：每次选一题开始一段新对话，和画布/
            // 题目列表的交接一致，pending 一定由新挂载的 ChatWorkspace 消费。
            if (typeof window !== "undefined" && window.location.pathname.startsWith("/tutor/chat")) {
              const search = window.location.search || "";
              onClose();
              window.location.assign(`/tutor/chat${search}` || href);
            } else {
              router.push(href);
            }
          },
        );
        if(result===false){setBusy(false);setError("临时存储不足，未发送。请重新框选或缩小图片。")}
      } catch {
        setError("交接失败，请重试");
        setBusy(false);
      }
    },
    [selected, busy, pageImage, problems, router, onClose, scope, preferred],
  );

  const { ordered, ignoredFragments } = useMemo(() => {
    const kept = problems.filter(
      (problem) =>
        String(problem.id).startsWith("manual-") || (!isOptionFragment(problem.question_text) &&
        !isNonQuestion(problem.question_text)),
    );
    return {
      ordered: orderProblems(kept),
      ignoredFragments: problems.length - kept.length,
    };
  }, [problems]);
  const missing = missingNumbers(ordered);
  const labels = useMemo(() => {
    // 为每道题生成稳定的题号标签：优先题面首行；空则按序号。
    return ordered.map((p, i) => {
      const first = shortQuestion(readingStem(p.question_text || "")).split("\n").find((s) => s.trim())?.trim();
      return first ? first.slice(0, 56) : `第 ${i + 1} 题`;
    });
  }, [ordered]);

  const pointFromEvent = (event: ReactPointerEvent<HTMLDivElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    const clamp = (v: number) => Math.min(1, Math.max(0, v));
    return {
      x: clamp((event.clientX - rect.left) / Math.max(1, rect.width)),
      y: clamp((event.clientY - rect.top) / Math.max(1, rect.height)),
    };
  };

  const onDrawStart = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!drawMode) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    const point = pointFromEvent(event);
    drawStartRef.current = point;
    setDrawRect([point.x, point.y, 0, 0]);
  };

  const onDrawMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const start = drawStartRef.current;
    if (!drawMode || !start) return;
    const point = pointFromEvent(event);
    setDrawRect([
      Math.min(start.x, point.x),
      Math.min(start.y, point.y),
      Math.abs(point.x - start.x),
      Math.abs(point.y - start.y),
    ]);
  };

  const onDrawEnd = (event: ReactPointerEvent<HTMLDivElement>) => {
    const start = drawStartRef.current;
    drawStartRef.current = null;
    if (!drawMode || !start) return;
    const point = pointFromEvent(event);
    const rect: [number, number, number, number] = [
      Math.min(start.x, point.x),
      Math.min(start.y, point.y),
      Math.abs(point.x - start.x),
      Math.abs(point.y - start.y),
    ];
    if (rect[2] < 0.03 || rect[3] < 0.02) {
      setDrawRect(null);
      setError("选区太小，请拖动框住题干和选项。");
      return;
    }
    setError("");
    if (redraw) {
      const updated = {...redraw, id:"manual-"+Date.now(), bbox:rect, figure_bbox:null};
      setProblems(prev=>prev.map(p=>p===redraw?updated:p));
      setSelected(updated);
      setDrawMode(false);
      setDrawRect(null);
      setRedraw(null);
      setError("");
      return;
    }
    const manual: HomeworkProblem = {
      id: `manual-${Date.now()}`,
      question_text: "（手动框选的题目）",
      bbox: rect,
      options: {},
    };
    setProblems((prev) => [...prev, manual]);
    setSelected(manual);
    setDrawRect(null);
    setDrawMode(false);
    event.stopPropagation();
  };

  return (
    <div
      className="lt-dialog-backdrop fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label="粘贴的图片：选择题目与解题方式"
      onClick={() => {
        // 读题中/裁题交接中防误关：点遮罩不关弹窗，进度丢一次就是一次读题钱。
        if (busy || readState === "reading") return;
        onClose();
      }}
    >
      <div
        ref={panel} className="lt-card w-full max-w-[880px] max-h-[calc(100dvh-2rem)] !overflow-y-auto overscroll-contain !bg-[var(--lt-surface)] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* 顶部 */}
        <div className="relative overflow-hidden px-5 pb-4 pt-5" style={{ background: "linear-gradient(115deg,#11294d,#1e4782)" }}>
          <span className="lt-hero-orb" aria-hidden="true" />
          <div className="relative z-10 flex items-start gap-3">
            <span className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-white/10 text-[#c8e4ff]">
              <ScanLine size={17} strokeWidth={1.9} />
            </span>
            <div className="min-w-0 flex-1">
              <h2 className="text-[17px] font-semibold text-[#fff]">{selected ? "核对题目" : "选择要解的题目"}</h2>
              <p className="mt-1 text-[12px] text-[rgba(224,239,255,0.72)]">
                {readState === "reading"
                  ? `正在识别图片里的题目…${elapsed > 0 ? `（已用 ${elapsed} 秒）` : ""}`
                  : selected && missingQuestion(selected.question_text) ? "选区待识别 · 请框住完整题干和选项"
                  : selected ? "请对照原图检查题干和选项"
                  : readState === "done" ? `识别到 ${ordered.filter(p=>!missingQuestion(p.question_text)).length} 道题 · 按原卷顺序排列${ignoredFragments ? `（已忽略 ${ignoredFragments} 段非题目内容）` : ""}`
                  : readState === "empty" ? "这张图里没识别到题目" : "读题失败"}
              </p>
            </div>
            <button
              type="button"
              aria-label="关闭"
              onClick={onClose}
              className="grid h-7 w-7 shrink-0 place-items-center rounded-md text-[rgba(224,239,255,0.7)] hover:bg-white/10 hover:text-white"
            >
              <X size={14} />
            </button>
          </div>
        </div>

        <div className="p-4">
          {/* 读题中 / 空 / 失败 */}
          {readState !== "done" ? (
            <div className="flex flex-col items-center justify-center gap-2 py-10 text-center">
              {readState === "reading" ? (
                <>
                  <Loader2 size={20} className="animate-spin text-[var(--lt-coral)]" />
                  <p className="text-[13px] text-[var(--lt-muted)]">正在定位题号、题干和选项…</p>
                  <p className="text-[11.5px] text-[var(--lt-muted)]">
                    多题试卷需要稍长时间
                    {elapsed >= 20 ? "；比平时慢，可以取消后重试。" : "。"}
                  </p>
                  <button
                    type="button"
                    onClick={() => abortRef.current?.abort()}
                    className="lt-btn lt-btn-soft lt-btn-sm"
                  >
                    取消读取
                  </button>
                </>
              ) : readState === "empty" ? (
                <>
                  <p className="text-[13px] text-[var(--lt-muted)]">这张图里没识别到题目，可能不够清楚。</p>
                  <p>可直接框选原图，无需重新读整页。生成课件前请补全题干。</p>
                  <button type="button" onClick={() => { setReadState("done"); setDrawMode(true); }} className="lt-btn lt-btn-soft lt-btn-sm">手动框选题目</button>
                  <div className="flex items-center gap-2">
                    <button type="button" onClick={() => void startRead()} className="lt-btn lt-btn-soft lt-btn-sm">重试</button>
                    <button type="button" onClick={onClose} className="lt-btn lt-btn-soft lt-btn-sm">关闭</button>
                  </div>
                </>
              ) : (
                <>
                  <p className="text-[13px] text-[#b23a2c]">{error || "读题失败"}</p>
                  <p>可直接框选原图，无需重新读整页。生成课件前请补全题干。</p>
                  <button type="button" onClick={() => { setError(""); setReadState("done"); setDrawMode(true); }} className="lt-btn lt-btn-soft lt-btn-sm">手动框选题目</button>
                  <div className="flex items-center gap-2">
                    <button type="button" onClick={() => void startRead()} className="lt-btn lt-btn-soft lt-btn-sm">重试</button>
                    <button type="button" onClick={onClose} className="lt-btn lt-btn-soft lt-btn-sm">关闭</button>
                  </div>
                </>
              )}
            </div>
          ) : null}

          {readState === "done" && selected && !String(selected.id).startsWith("manual-") && hasUnreliableLayout(problems, selected) && <p role="status">题框缺失或重叠，将附整页图片。只想发送这一题，请点「重框这道题」。</p>}
          {readState==="done" && !selected && !drawMode && <ReadCachePanel disabled={busy}/>}
          {readState==="done" && !selected && !drawMode && <div className="my-2 flex items-center gap-2 text-xs">
            <span role="status">{refreshing?"正在重新识别…":reused?"已沿用本页识别结果":"已识别本页"}</span>
            {refreshing ? <button type="button" className="lt-btn lt-btn-soft lt-btn-sm" onClick={()=>abortRef.current?.abort()}>取消重新识别</button> :
              <button type="button" disabled={busy} className="lt-btn lt-btn-soft lt-btn-sm" onClick={()=>void refreshPage()}>重新识别本页</button>}
          </div>}
          {readState === "done" && error && <p role="alert" className="text-sm text-red-700">{error}</p>}
          {readState==="done" && !selected && missing.length>0 && <p role="status" className="mb-2 text-sm text-amber-700">题号不连续，请核对第 {missing.join("、")} 题。若漏题，可点「补一题」。</p>}
          {/* 已识别：左侧缩略图 + 可点题框，右侧题目列表 */}
          {readState === "done" && !selected && !refreshing ? (
            <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
              {/* 缩略图 + 题框 */}
              <div className="relative self-start overflow-hidden rounded-xl border border-[var(--lt-line)] bg-black/5">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={pageImage} onLoad={e=>{
                  const ink=pageInk(e.currentTarget);
                  setProblems(prev=>refineExamRows(prev,ink));
                }} alt="粘贴的图片" className="block w-full select-none" draggable={false} />
                <button
                  type="button"
                  onClick={(event) => {
                    event.stopPropagation();
                    if (redraw) { setSelected(redraw); setRedraw(null); }
                    setError("");
                    setDrawMode((value) => !value);
                    setDrawRect(null);
                    drawStartRef.current = null;
                  }}
                  className="absolute right-[96px] top-2 z-30 inline-flex items-center gap-1 rounded-md bg-black/65 px-2 py-1 text-[10.5px] font-medium text-white backdrop-blur transition-colors hover:bg-black/80"
                >
                  <Plus size={11} strokeWidth={2} />
                  {drawMode ? "取消框选" : "补一题"}
                </button>
                <button
                  type="button"
                  onClick={(event) => {
                    event.stopPropagation();
                    setZoomImage(true);
                  }}
                  className="absolute right-2 top-2 z-10 inline-flex items-center gap-1 rounded-md bg-black/65 px-2 py-1 text-[10.5px] font-medium text-white backdrop-blur transition-colors hover:bg-black/80"
                >
                  <Maximize2 size={11} strokeWidth={2} />
                  放大原图
                </button>
                {drawMode ? (
                  <div
                    className="absolute inset-0 z-20 cursor-crosshair touch-none bg-black/10"
                    onPointerDown={onDrawStart}
                    onPointerMove={onDrawMove}
                    onPointerUp={onDrawEnd}
                    onPointerCancel={() => { drawStartRef.current=null; setDrawRect(null); }}
                  >
                    {drawRect ? (
                      <span
                        className="pointer-events-none absolute rounded border-2 border-[var(--lt-coral)] bg-[rgba(225,91,56,0.18)]"
                        style={{
                          left: `${drawRect[0] * 100}%`,
                          top: `${drawRect[1] * 100}%`,
                          width: `${drawRect[2] * 100}%`,
                          height: `${drawRect[3] * 100}%`,
                        }}
                      />
                    ) : null}
                  </div>
                ) : null}
                {ordered.map((p, i) => {
                  const st = bboxStyle(p.bbox);
                  if (!st) return null;
                  return (
                    <button
                      key={p.id || i}
                      type="button"
                      onClick={() => setSelected(p)}
                      aria-label={`选择${questionLabel(ordered,i)}：${labels[i]}`}
                      className="absolute rounded-md border border-blue-500/60 bg-blue-500/5 transition-colors hover:border-blue-600 hover:bg-blue-500/15"
                      style={st}
                    >
                      <span style={{left:Number.parseFloat(String(st.left))>4 ? "-15px":"0"}} className="absolute top-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-blue-600 px-0.5 text-[9px] font-semibold leading-none text-white shadow">
                        {questionBadge(ordered,i)}
                      </span>
                    </button>
                  );
                })}
                <span className="pointer-events-none absolute bottom-2 left-2 rounded-full bg-black/60 px-2 py-0.5 text-[10.5px] text-white/90">
                  {drawMode ? (redraw ? "重新框住本题，含选项和配图" : "拖动框住整道题（含选项）") : "点图中框选，或点右侧题目"}
                </span>
              </div>

              {/* 题目列表：缩略图是主识别方式，OCR 文字只做辅助 */}
              <div inert={drawMode} className="flex max-h-[min(62vh,580px)] flex-col gap-1.5 overflow-y-auto pr-1">
                {ordered.map((p, i) => (
                  <button
                    key={p.id || i}
                    type="button"
                    onClick={() => setSelected(p)}
                    className="flex items-center gap-2 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-2 py-1.5 text-left transition-colors hover:border-[rgba(225,91,56,0.4)] hover:bg-white"
                  >
                    <span className="grid h-5 w-5 shrink-0 place-items-center rounded-md bg-[rgba(225,91,56,0.12)] text-[10.5px] font-semibold text-[var(--lt-coral)]">
                      {questionBadge(ordered,i)}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-[10px] font-medium text-[var(--lt-muted)]">
                        {questionLabel(ordered,i)}
                        {mathReadWarning(p) && <span className="ml-2 text-amber-700">需核对</span>}
                      </span>
                      <span className="line-clamp-2 block text-[12px] leading-snug text-[var(--lt-ink)]">
                        {labels[i]}
                      </span>
                    </span>
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          {/* 已选题：解题方式选择（与 canvas 点题卡片同源） */}
          {readState === "done" && selected ? (
            <div>
              <button
                type="button"
                disabled={editing || busy} onClick={() => { if(missingQuestion(selected.question_text)) setProblems(prev=>prev.filter(p=>p!==selected)); setSelected(null); setEditing(false); setError(""); }}
                className="mb-2 inline-flex items-center gap-1 text-[12px] text-[var(--lt-muted)] hover:text-[var(--lt-coral)]"
              >
                ← 换一道题
              </button>
              {!editing && <div className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-3">
                <div className="flex items-center justify-between">
                  <strong className="text-sm">{questionLabel(ordered,ordered.indexOf(selected))} · 原题</strong>
                  <button type="button" className="text-xs text-[var(--lt-blue)]" aria-label="放大已选题图片" onClick={()=>setPreviewProblem(selected)}>放大查看</button>
                </div>
                <ProblemCrop image={pageImage} bbox={selected.bbox} figureBBox={selected.figure_bbox} expanded exact/>
                <p className="mt-3 text-xs text-[var(--lt-muted)]">识别文字</p>
                <div className="mt-1 whitespace-pre-wrap break-words text-sm leading-6">{missingQuestion(selected.question_text)
                   ? (busy ? "正在识别选区题干…" : "请确认选区包含完整题干和选项。")
                   : selected.question_text}</div>
                <div className="mt-1 grid gap-x-4 gap-y-1 text-sm sm:grid-cols-2">
                  {Object.entries(selected.options??{}).sort().map(([k,v])=><div className="break-words" key={k}><b>{k}.</b> {v}</div>)}
                </div>
              </div>}

              {!editing && !mathReadWarning(selected) && <p className="mt-2 text-xs text-[var(--lt-muted)]" role="status">
                {/【材料】|\b(passage|why|according to|what did)\b/i.test(selected.question_text || "")
                  ? "阅读题请核对原文和选项。缺少材料时，点「重框这道题」框入原文和目标题，再核对题干。"
                  : /log|对数|底数/i.test(selected.question_text || "")
                    ? "请核对对数底数、括号、正负号和取值范围。"
                    : /杠杆|力臂|支点/.test(selected.question_text || "")
                      ? "请核对支点、力的方向、力臂和单位，确保示意图在框内。"
                      : "请核对题号与原图，确保图形和选项完整。"}
              </p>}
              {mathReadWarning(selected) && !reviewed.current.has(selected) &&
                <p role="status" className="mt-2 rounded-lg bg-amber-500/10 p-2 text-xs text-amber-800 dark:text-amber-300">{mathReadWarning(selected)}</p>}
              {editing ? <QuestionReview problem={selected} image={pageImage}
                exact={problems.length>1 || String(selected.id).startsWith("manual-")}
                onCancel={()=>setEditing(false)}
                onApply={next=>{reviewed.current.add(next);setError("");const edited=mergeReviewed(problems,selected,next);setProblems(edited);savePasteRead(pageImage,edited,original.current,owner);setSelected(next);setEditing(false);}}/>
                : <div className="my-2 flex gap-2">
                  <button type="button" disabled={busy} className="lt-btn lt-btn-soft lt-btn-sm" onClick={()=>setEditing(true)}>核对题干和选项</button>
                  <button type="button" disabled={busy} className="lt-btn lt-btn-soft lt-btn-sm" onClick={()=>{
                    setRedraw(selected);setSelected(null);setDrawMode(true);setError("");setDrawRect(null);
                  }}>重框这道题</button>
                </div>}
              {!editing&&<QuestionScope pages={[{n:1,image:pageImage,problems}]} b={0} i={problems.indexOf(selected)} value={scope} change={setScope}/>}
              {!editing && (missingQuestion(selected.question_text) ? <button type="button" className="lt-btn lt-btn-primary" disabled={busy||editing} onClick={()=>void onChoose(preferred?.id ?? "deep_solve")}>识别选区题干</button> : preferred?<button type="button" className="lt-btn lt-btn-primary" disabled={busy||editing} onClick={()=>void onChoose(preferred.id)}>{mathReadWarning(selected) && !reviewed.current.has(selected) ? "先核对识别结果" : "确认选题 · "+preferred.title}</button>:<SolveModePicker
                modes={INSTANT_SOLVE_MODES}
                disabled={busy || editing}
                onSelect={(mode) => void onChoose(mode)}
              />)}

              {busy ? (
                <p className="mt-2 flex items-center gap-1.5 text-[12px] text-[var(--lt-muted)]">
                  <Loader2 size={12} className="animate-spin" /> 正在准备…
                </p>
              ) : null}
            </div>
          ) : null}
        </div>
      </div>
      {zoomImage ? (
        <div
          className="fixed inset-0 z-[80] flex items-center justify-center bg-black/90 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="原图预览"
          onClick={(event) => {
            event.stopPropagation();
            setZoomImage(false);
          }}
        >
          <button
            type="button"
            onClick={(event) => {
              event.stopPropagation();
              setZoomImage(false);
            }}
            className="absolute right-4 top-4 inline-flex items-center gap-1 rounded-md bg-white/15 px-2.5 py-1.5 text-[12px] font-medium text-white hover:bg-white/25"
          >
            <X size={13} /> 关闭
          </button>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={pageImage}
            alt="原图预览"
            className="max-h-[92vh] max-w-[92vw] select-none object-contain"
            draggable={false}
          />
        </div>
      ) : null}
      {previewProblem ? (
        <ProblemImagePreview
          image={pageImage}
          exact={problems.length>1 || String(previewProblem.id).startsWith("manual-")}
          bbox={previewProblem.bbox}
          figureBBox={previewProblem.figure_bbox}
          label="已选题目"
          onClose={() => setPreviewProblem(null)}
        />
      ) : null}
    </div>
  );
}

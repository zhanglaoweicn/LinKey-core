import {questionRecord} from "@/lib/question-record";
import { extractVisualizeResult } from "@/lib/visualize-types";
import { extractVideoLessonResult } from "@/lib/video-lesson-types";

type Mode = "visualize" | "video_lesson" | "deep_solve";
type Image = { type: string; base64?: string | null; url?: string | null; mime_type?: string | null };
type Snapshot = {workspaceId?: string | null; config?: Record<string, unknown>; attachments?: Image[]};
function scope(s?: Snapshot) {
  return JSON.stringify([s?.workspaceId ?? null, s?.config?.child_id ?? null]);
}
type Turn = {
  requestSnapshot?: Snapshot;
  id?: number; role: string; content: string; capability?: string;
  attachments?: Image[]; failedSubmission?: boolean; parentMessageId?: number | null;
  events?: {type: string; source?: string; metadata?: Record<string, unknown>}[];
};

function pixels(a: Image) {
  if(a.type!=="image") return "";
  const value=a.base64 || (a.url?.startsWith("data:image/") ? a.url : "");
  if(!value.startsWith("data:")) return value;
  const comma=value.indexOf(",");
  if(comma<0 || comma>100 || !a.mime_type ||
     value.slice(0,comma)!=="data:"+a.mime_type+";base64") return value;
  return value.slice(comma+1);
}

function sameImages(a:Image[], b:Image[]){
  return a.length===b.length && a.every((img,i)=>img.mime_type===b[i].mime_type &&
    !!pixels(img) && pixels(img)===pixels(b[i]));
}

function complete(images:Image[],snapshot?:Snapshot){
  const saved=snapshot?.attachments;
  return images.every(pixels) && (!saved?.length || sameImages(images,saved));
}

function completed(m: Turn): Mode | null {
  const events = m.events ?? [];
  if (events.some(e => e.type === "error" || e.type === "wait_for_input" ||
      ["cancelled","failed","aborted","interrupted"].includes(String(e.metadata?.status)))) return null;
  if (m.capability === "visualize") {
    return extractVisualizeResult(events.find(e => e.type === "result")?.metadata) ? "visualize" : null;
  }
  if (events.some(e => e.type === "result" &&
      (m.capability === "video_lesson" || e.source === "video_lesson") &&
      extractVideoLessonResult(e.metadata))) return "video_lesson";
  return m.capability === "deep_solve" && m.content.trim() &&
    events.some(e => e.type === "result" || e.type === "done") ? "deep_solve" : null;
}

// A navigation index over one already visible conversation branch. No persistent copy or API.
export function indexSolutions(rows: ReadonlyArray<{
  msg: Turn; pairedUserMessage: Turn | null; originalIndex: number;
}>) {
  type Hit = {at:number; images:Image[]; mode:Mode};
  const byText=new Map<string,Hit[]>();
  function key(text:string,images:Image[],snapshot?:Snapshot){
    return JSON.stringify([scope(snapshot),questionRecord(text,images).historyKey,
      images.map(img=>[img.mime_type,pixels(img).length])]);
  }
  for(const {msg,pairedUserMessage:user,originalIndex} of rows){
    if(msg.role!=="assistant" || !user || user.failedSubmission ||
       (msg.parentMessageId!=null && msg.parentMessageId!==user.id)) continue;
    const mode=completed(msg);
    const images=user.attachments ?? [];
    if(!mode || !complete(images,user.requestSnapshot) || (!user.content.trim() && !images.length)) continue;
    const id=key(user.content,images,user.requestSnapshot);
    const group=byText.get(id) ?? [];
    group.push({at:originalIndex,images,mode});
    byText.set(id,group);
  }
  return (raw:string,images:Image[],current:number,snapshot?:Snapshot)=>{
    const result:Partial<Record<Mode,number>>={};
    if(!complete(images,snapshot)) return result;
    const group=byText.get(key(raw,images,snapshot));
    if(!group) return result;
    for(let i=group.length-1;i>=0;i--){
      const hit=group[i];
      if(hit.at!==current && result[hit.mode]===undefined && sameImages(images,hit.images))
        result[hit.mode]=hit.at;
    }
    return result;
  };
}

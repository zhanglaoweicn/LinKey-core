/** One page per tab. A corrected page and its boxes always travel together. */
import type {HomeworkProblem} from "@/lib/homework-api";
import {browserStorage} from "@/shared/storage";
import {getActiveChildId} from "@/lib/tutor-profile-api";
import {activeWorkspaceId} from "@/lib/workspace-scope";

const KEY="linkey.paste-read";
const AGE=30*60*1000;
export function pasteOwner(){
  const child=getActiveChildId();
  return child ? JSON.stringify([activeWorkspaceId(),child]) : "";
}
export interface PasteReadCache {
  imageDataUrl:string;
  problems:HomeworkProblem[];
  at:number;
  owner:string;
  original?:string;
}
export async function originalKey(image:string){
  try{
    const data=new TextEncoder().encode(image);
    const bytes=await crypto.subtle.digest("SHA-256",data);
    return Array.from(new Uint8Array(bytes),v=>v.toString(16).padStart(2,"0")).join("");
  }catch{return undefined;}
}
export function savePasteRead(imageDataUrl:string, problems:HomeworkProblem[], original?:string, owner=pasteOwner()){
  if(!owner || owner!==pasteOwner() || !imageDataUrl.startsWith("data:image/") || !problems.length) return;
  try{
    const raw=JSON.stringify({owner,imageDataUrl,problems,original,at:Date.now()} satisfies PasteReadCache);
    browserStorage.removeRaw("session",KEY);
    browserStorage.writeRaw("session",KEY,raw);
  }catch{ /* Storage limits must not block solving. */ }
}
export function loadPasteRead():PasteReadCache|null{
  try{
    const raw=browserStorage.readRaw("session",KEY);
    if(!raw) return null;
    const item:PasteReadCache=JSON.parse(raw);
    const age=Date.now()-item.at;
    if(!item.owner || item.owner!==pasteOwner() || !Number.isFinite(age) || age<0 || age>=AGE ||
       !item.imageDataUrl?.startsWith("data:image/") || !Array.isArray(item.problems) ||
       !item.problems.length || !item.problems.every(p=>p && typeof p==="object")){
      browserStorage.removeRaw("session",KEY);
      return null;
    }
    return item;
  }catch{return null;}
}
export async function samePaste(image:string,owner:string){
  const item=loadPasteRead();
  if(!item || item.owner!==owner) return null;
  if(item.imageDataUrl===image) return item;
  if(!item.original || await originalKey(image)!==item.original || owner!==pasteOwner()) return null;
  return item;
}

export function clearPasteRead(){
  if(loadPasteRead()) browserStorage.removeRaw("session",KEY);
}

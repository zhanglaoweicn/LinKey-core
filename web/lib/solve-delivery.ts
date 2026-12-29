import type {PendingPromptPayload} from "@/lib/pending-prompt";

export function matchesSolveOwner(p:PendingPromptPayload,owner:string,now=Date.now()){
 if(!p.solveOwner)return true;
 return owner===p.solveOwner && typeof p.createdAt==="number" && now>=p.createdAt && now-p.createdAt<=120000;
}

export function mainSendButton(p:PendingPromptPayload,owner:string,capability:string,images:{filename:string}[],expected:string){
 if(!matchesSolveOwner(p,owner)||p.checkImage||p.autoSend===false||capability!==(p.capability||"deep_solve"))return null;
 if(p.solveOwner && (p.imageDataUrl ? !expected||images.length!==1||images[0].filename!==expected : images.length!==0))return null;
 const buttons=document.querySelectorAll<HTMLButtonElement>('button[data-lk-main-send="ready"]:not(:disabled)');
 return buttons.length===1?buttons[0]:null;
}
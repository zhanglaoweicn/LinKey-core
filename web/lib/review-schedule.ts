import {evidenceOf,type EvidenceSnapshot} from "./review-evidence";
export type Rating="再练一次"|"提示后完成"|"独立完成"|"复测通过";
const day=86400000;
const reasons=["短时再练","明天脱离提示再试","明天核对不同写法","三天后独立回忆","一周后再巩固","提前练习，保留原计划"] as const;
export function scheduleReason(reason:unknown){
 return reasons.find(r=>r===reason);
}
type Previous={due:number;level:Rating;evidence?:EvidenceSnapshot}|null;
export function retestReady(previous:Previous,now:number){
 const last=evidenceOf(previous?.evidence);
 return Boolean(previous && previous.due>0 && previous.due<=now &&
   ["独立完成","复测通过"].includes(previous.level) && last &&
   last.basis==="独立作答" && last.comparison!=="待人工核对" && now-last.at>=day);
}
export function schedule(previous:Previous,level:Exclude<Rating,"复测通过">,evidence:EvidenceSnapshot){
 const now=evidence.at;
 const after=(delay:number,index:number)=>({level,due:now+delay,reason:reasons[index]});
 if(level==="再练一次")return after(10*60000,0);
 if(level==="提示后完成"||evidence.basis!=="独立作答")return after(day,1);
 if(evidence.comparison==="待人工核对")return after(day,2);
 const repeat=retestReady(previous,now)&&evidence.comparison==="文本一致";
 if(repeat)return {...after(7*day,4),level:"复测通过" as const};
 return after(3*day,3);
}
export function planReview(previous:Previous,level:Exclude<Rating,"复测通过">,evidence:EvidenceSnapshot){
 const planned=schedule(previous,level,evidence);
 if(previous && previous.due>evidence.at && previous.due<planned.due)
   return {...planned,due:previous.due,reason:reasons[5]};
 return planned;
}
export function dueFirst<T extends {weak:boolean;due:number}>(rows:T[],now:number){
 // Long-overdue cards cannot be displaced indefinitely by fresh weak ones.
 const rank=(r:T)=>now-r.due>=day?0:r.weak?1:2;
 return rows.filter(r=>r.due<=now).sort((a,b)=>rank(a)-rank(b)||a.due-b.due);
}
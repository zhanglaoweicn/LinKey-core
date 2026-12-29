import { expect, it } from "vitest";
import { indexSolutions } from "@/lib/solution-history";
import { buildSolvePrompt } from "@/lib/solve-modes";
const q = "若 x + 2 = 6，求 x";
const image = {type:"image",base64:"abcd",mime_type:"image/jpeg"};
const user = {role:"user", id:1, content:q, attachments:[image]};
const msg = {role:"assistant", content:"讲解", parentMessageId:1, capability:"video_lesson",
  events:[{type:"result",metadata:{artifacts:[{type:"html",url:"/lesson"}]}}]};
const row = {originalIndex:2,pairedUserMessage:user,msg};
it("matches the precise problem and the original pixels, never its own row",()=>{
 const lookup = indexSolutions([row]);
 expect(lookup(buildSolvePrompt("visualize",{text:q}),[image],1)).toEqual({video_lesson:2});
 expect(lookup(q,[image],2)).toEqual({});
 expect(lookup(q.replace("+","-"),[image],3)).toEqual({});
 expect(lookup(q,[],3)).toEqual({});
 expect(lookup(q,[{...image,base64:"efgh"}],3)).toEqual({});
 expect(indexSolutions([])(q,[image],3)).toEqual({});
});
it("rejects failed, cancelled, unresolved, non-image and mismatched turns",()=>{
 for (const r of [
  {...row,msg:{...msg,events:[]}},
  {...row,msg:{...msg,parentMessageId:3}},
  {...row,msg:{...msg,events:[...msg.events,{type:"done",metadata:{status:"cancelled"}}]}},
  {...row,msg:{...msg,events:[...msg.events,{type:"error",metadata:{}}]}},
  {...row,pairedUserMessage:{...user,failedSubmission:true}},
  {...row,pairedUserMessage:{...user,attachments:[{type:"file"}]}}
 ]) expect(indexSolutions([r])(q,[image],3)).toEqual({});
});
it("indexes three complete formats without overwriting one another",()=>{
 const lookup=indexSolutions([row,
  {...row,originalIndex:4,msg:{...msg,capability:"deep_solve",events:[{type:"done"}]}},
  {...row,originalIndex:6,msg:{...msg,capability:"visualize",events:[{type:"result",metadata:{render_type:"html",code:{content:"<div>test</div>"}}}]}}
 ]);
 expect(lookup(q,[image],7)).toEqual({deep_solve:4,video_lesson:2,visualize:6});
});
it("keeps child, workspace and missing attachment boundaries",()=>{
 const a={workspaceId:"math",config:{child_id:"a"}};
 const find=indexSolutions([{...row,pairedUserMessage:{...user,requestSnapshot:a}}]);
 expect(find(q,[image],1,a)).toEqual({video_lesson:2});
 expect(find(q,[image],1,{...a,config:{child_id:"b"}})).toEqual({});
 expect(find(q,[image],1,{...a,workspaceId:"english"})).toEqual({});
 expect(find(q,[image],1,{...a,attachments:[image,image]})).toEqual({});
 expect(find(q,[image],1)).toEqual({});
});

it("finds both same-length photos with identical placeholder text",()=>{
 const other={...image,base64:"efgh"};
 const make=(at:number,img:typeof image)=>({...row,originalIndex:at,pairedUserMessage:{...user,
    content:buildSolvePrompt("video_lesson",{text:"",imageDataUrl:"present"}),attachments:[img]}});
 const find=indexSolutions([make(2,image),make(4,other),make(6,image)]);
 expect(find("（题干见附图）",[image],6)).toEqual({video_lesson:2});
 expect(find("（题干见附图）",[other],1)).toEqual({video_lesson:4});
 expect(find("（题干见附图）",[image],1)).toEqual({video_lesson:6});
});
it("keeps recognized conditions and options across official image prompts",()=>{
 const text=q+"\nA. 4  B. 6";
 const find=indexSolutions([{...row,pairedUserMessage:{...user,
    content:buildSolvePrompt("video_lesson",{text,imageDataUrl:"present"})}}]);
 const url={type:"image",url:"data:image/jpeg;base64,abcd",mime_type:"image/jpeg"};
 for(const mode of ["deep_solve","visualize","video_lesson"] as const){
   expect(find(buildSolvePrompt(mode,{text}),[url],1)).toEqual({video_lesson:2});
 }
 expect(find("请一步一步讲这道题，并核对答案：\n题目："+text,[image],1)).toEqual({video_lesson:2});
 expect(find(text.replace("A. 4","A. 5"),[image],1)).toEqual({});
 expect(find(text,[url],1,{attachments:[{...image,base64:"efgh"}]})).toEqual({});
 expect(find(text,[{...url,mime_type:"image/png"}],1)).toEqual({});
 expect(find(text+"\n只给提示",[image],1)).toEqual({});
});

import {questionRecord, imageFollowup} from "@/lib/question-record";
it("carries the exact edited passage, crop and choices across all three modes",()=>{
 const text="阅读材料：小明测得 -3℃。\n题目：哪项正确？\nA. -3℃\nB. 3℃";
 let raw=buildSolvePrompt("deep_solve",{text,imageDataUrl:"present"});
 for(const mode of ["visualize","video_lesson","deep_solve","visualize"] as const){
   const item=questionRecord(raw,[image]);
   expect(item.text).toBe(text);
   expect(item.images[0]).toBe(image);
   raw=buildSolvePrompt(mode,{text:imageFollowup(raw,[image])});
   expect(raw.split("附图核对：")).toHaveLength(2);
 }
 const edited=text.replace("-3℃","-5℃");
 expect(questionRecord(imageFollowup(edited,[image]),[image]).text).toContain(edited);
 expect(questionRecord(edited,[image]).text).toEqual(edited);
 expect(questionRecord("请一步一步讲这道题，并核对答案：\n题目："+raw.split("\n题目：").slice(1).join("\n题目："),[image]).text).toBe(text);
});

it("keeps a hint distinct from a completed answer",()=>{
 const raw=buildSolvePrompt("guided",{text:q,imageDataUrl:"present"});
 const record=questionRecord(raw,[image]);
 expect(record.text).toEqual(q);
 expect(record.historyKey).not.toEqual(q);
 expect(indexSolutions([row])(raw,[image],1)).toEqual({});
});

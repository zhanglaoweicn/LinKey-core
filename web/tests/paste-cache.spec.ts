import {beforeEach,expect,it,vi} from "vitest";
import {savePasteRead,loadPasteRead,samePaste,pasteOwner,originalKey} from "@/lib/paste-read-cache";
import type {HomeworkProblem} from "@/lib/homework-api";
const ctx=vi.hoisted(()=>({workspace:"math",child:"a"}));
vi.mock("@/lib/workspace-scope",()=>({activeWorkspaceId:()=>ctx.workspace}));
vi.mock("@/lib/tutor-profile-api",()=>({getActiveChildId:()=>ctx.child}));
const photo="data:image/jpeg;base64,AAAA";
const aligned="data:image/jpeg;base64,BBBB";
const problems=[{id:"1",question_text:"x+2=3",bbox:[1,2,3,4]}] as HomeworkProblem[];
beforeEach(()=>{sessionStorage.clear();ctx.child="a";ctx.workspace="math";});
it("isolates profiles, workspaces, stale writes and other photos",async()=>{
 const a=pasteOwner();
 savePasteRead(photo,problems);
 expect(await samePaste(aligned,a)).toBeNull();
 ctx.child="b";
 expect(loadPasteRead()).toBeNull();
 savePasteRead(photo,problems,undefined,a);
 expect(loadPasteRead()).toBeNull();
 savePasteRead(photo,problems);
 ctx.workspace="english";
 expect(loadPasteRead()).toBeNull();
});
it("rejects expired and old unscoped entries",()=>{
 sessionStorage.setItem("linkey.paste-read",JSON.stringify({imageDataUrl:photo,problems,at:Date.now()}));
 expect(loadPasteRead()).toBeNull();
 savePasteRead(photo,problems);
 const now=Date.now();
 const clock=vi.spyOn(Date,"now").mockReturnValue(now+1800001);
 try{expect(loadPasteRead()).toBeNull();}finally{clock.mockRestore();}
});
it("restores corrected coordinates for the original photo",async()=>{
 const digest=await originalKey(photo);
 expect(digest).toHaveLength(64);
 savePasteRead(aligned,problems,digest);
 expect(await samePaste(photo,pasteOwner())).toMatchObject({imageDataUrl:aligned,problems});
});
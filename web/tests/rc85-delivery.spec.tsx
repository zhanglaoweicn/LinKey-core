import {afterEach,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import StudyLauncher from "@/components/tutor/StudyLauncher";
import {consumePendingPromptPayload,dataUrlToBlob} from "@/lib/pending-prompt";
import {fileToPendingAttachment,toOutgoingAttachment} from "@/features/chat/controllers/pending-attachments";
import {mainSendButton,matchesSolveOwner} from "@/lib/solve-delivery";
import {browserStorage} from "@/shared/storage";
import {startSolveInChat} from "@/lib/solve-modes";
vi.mock("next/dynamic",()=>({default:()=> (props:any)=>props.preferred?
 <button onClick={()=>startSolveInChat({mode:props.preferred.id,text:"计算 2+2",imageDataUrl:props.imageDataUrl},push)}>模拟核对</button>:null}));
const push=vi.hoisted(()=>vi.fn());
vi.mock("next/navigation",()=>({useRouter:()=>({push})}));
vi.mock("@/lib/tutor-image",()=>({normalizeImage:async(file:File)=>"data:image/jpeg;base64,"+btoa(file.type)}));
afterEach(()=>{cleanup();vi.restoreAllMocks();sessionStorage.clear();localStorage.clear();push.mockClear()});
for(const [label,action,mode] of [["对话解题","开始讲解","deep_solve"],["画图讲","开始画图","visualize"],["视频课件","生成课件","video_lesson"]]){
 it.each(["upload","paste","drop"])("%s to "+mode+" with no transcript",async source=>{
  render(<StudyLauncher configured video/>);
  const file=new File(["test"],"题.JPG",{type:source==="upload"?"":"image/jpeg"});
  const input=screen.getByRole("textbox");
  if(source==="upload")fireEvent.change(screen.getByLabelText("选择题目文件"),{target:{files:[file]}});
  if(source==="paste")fireEvent.paste(input,{clipboardData:{files:[file]}});
  if(source==="drop")fireEvent.drop(input,{dataTransfer:{files:[file]}});
  await screen.findByAltText("待讲解题图");
  fireEvent.click(screen.getByText(label));fireEvent.click(screen.getByText(mode==="video_lesson"?"读题并核对":action));
  if(mode==="video_lesson"){
   expect(push).not.toHaveBeenCalled();
   fireEvent.click(screen.getByText("模拟核对"));
  }
  expect(push).toHaveBeenCalledWith("/tutor/chat");
  const p=consumePendingPromptPayload()!;
  expect(consumePendingPromptPayload()).toBeNull();
  expect(p.capability).toBe(mode);
  expect(p.text).toContain(mode==="video_lesson"?"计算 2+2":"题干见附图");
  const blob=dataUrlToBlob(p.imageDataUrl!)!;
  const a=await fileToPendingAttachment(new File([blob],"test.jpg",{type:blob.type}));
  expect(toOutgoingAttachment(a)).toMatchObject({type:"image",base64:btoa("image/jpeg")});
  const view=render(<><button aria-label="结束录音并发送"/><button data-lk-main-send="ready">main</button></>);
  expect(mainSendButton(p,"default",mode,[a],a.filename)).toBe(view.getByText("main"));
  expect(mainSendButton(p,"other",mode,[a],a.filename)).toBeNull();
  expect(mainSendButton(p,"default",mode,[],a.filename)).toBeNull();
  expect(mainSendButton(p,"default",mode,[a,a],a.filename)).toBeNull();
  expect(mainSendButton(p,"default","other",[a],a.filename)).toBeNull();
  expect(matchesSolveOwner(p,"default",p.createdAt!+120001)).toBe(false);
 });
}
it("storage failure keeps image on home",async()=>{
 render(<StudyLauncher configured video/>);
 fireEvent.paste(screen.getByRole("textbox"),{clipboardData:{files:[new File(["a"],"a.png",{type:"image/png"})]}});
 await screen.findByAltText("待讲解题图");
 vi.spyOn(browserStorage,"writeRaw").mockReturnValue(false);
 fireEvent.click(screen.getByText("开始讲解"));
 expect(screen.getByRole("alert").textContent).toContain("未发送");
 expect(screen.getByAltText("待讲解题图")).toBeTruthy();
 expect(push).not.toHaveBeenCalled();
});
it.each(["deep_solve","visualize","video_lesson"] as const)("requires confirmation on fallback %s",mode=>{
 startSolveInChat({mode,text:"题",checkImage:true,imageDataUrl:"data:image/jpeg;base64,QQ=="},push);
 expect(consumePendingPromptPayload()).toMatchObject({autoSend:false,checkImage:true,capability:mode});
});
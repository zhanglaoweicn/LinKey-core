import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, it, expect, vi } from "vitest";
import { useRef } from "react";
import LessonCheckpoints from "@/components/video-lesson/LessonCheckpoints";
import { useLessonAnswers } from "@/components/video-lesson/useLessonAnswers";
import { apiFetch } from "@/shared/api/client";

vi.mock("@/shared/api/client", () => ({apiFetch:vi.fn(),apiUrl:(s:string)=>s}));
beforeEach(()=>{
  vi.mocked(apiFetch).mockReset().mockImplementation(async()=>new Response(JSON.stringify({ok:true,recorded:false})));
});
it("keeps hints after closing and hides the answer until retry",async()=>{
  render(<LessonCheckpoints turnId="lesson" childId="kidA" gradeBand="junior" onJump={()=>{}}
    checkpoints={[{question:"试一试",options:["一","二"],answer:1,hint:"提示内容",explain:"完整讲解"}]}/>);
  fireEvent.click(screen.getByText("看提示"));
  fireEvent.click(screen.getByText("收起提示"));
  fireEvent.click(screen.getByText("一"));
  expect(screen.queryByText("完整讲解")).toBeNull();
  await screen.findByText("仅本次判分，未关联知识卡");
  expect(JSON.parse(String(vi.mocked(apiFetch).mock.calls[0][1]?.body))).toMatchObject({hint_used:true,child_id:"kidA"});
  fireEvent.click(screen.getByText("再答一次"));
  fireEvent.click(screen.getByText("二"));
  await screen.findByText("仅本次判分，未关联知识卡");
  expect(screen.getByText("完整讲解")).toBeTruthy();
  expect(JSON.parse(String(vi.mocked(apiFetch).mock.calls[1][1]?.body))).toMatchObject({retry:true});
});
function Host(){
  const ref=useRef<HTMLIFrameElement>(null);
  const text=useLessonAnswers(ref,"/files/outputs/workspace/chat/video_lesson/test/artifacts/lesson.html","kidB");
  return <><iframe ref={ref} title="lesson"/><span>{text}</span></>;
}
it("uses only the current frame, local lesson and parent profile",async()=>{
  render(<Host/>);
  const source=(screen.getByTitle("lesson") as HTMLIFrameElement).contentWindow;
  const data={type:"lk:checkpoint",child_id:"wrong",scene_index:1,selected:0,attempt:1};
  window.dispatchEvent(new MessageEvent("message",{source:window,data}));
  expect(apiFetch).not.toHaveBeenCalled();
  for(let i=0;i<2;i++)window.dispatchEvent(new MessageEvent("message",{source,data}));
  await waitFor(()=>expect(apiFetch).toHaveBeenCalledTimes(1));
  expect(JSON.parse(String(vi.mocked(apiFetch).mock.calls[0][1]?.body))).toMatchObject({child_id:"kidB"});
  await screen.findByText("仅本次判分，未关联知识卡");
});

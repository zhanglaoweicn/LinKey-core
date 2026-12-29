import {afterEach,expect,it} from "vitest";
import {cleanup,render,screen} from "@testing-library/react";
import {VideoLessonProgress} from "@/features/chat/messages/VideoLessonProgress";
import type {StreamEvent} from "@/features/chat/model/protocol";
afterEach(cleanup);
function progress(stage:string,metadata:Record<string,unknown>={}):StreamEvent {
 return {stage,metadata,type:"progress",source:"video_lesson",timestamp:1,content:"请稍候"};
}
const media=progress("render_check",{phase:"media",first_line:"先看看已知条件。"});
it("shows first scene and clears stale text when the writer starts over",()=>{
 const {rerender}=render(<VideoLessonProgress isStreaming events={[media]}/>);
 expect(screen.getByText("先看看已知条件。")).toBeTruthy();
 expect(screen.getByText("准备配音和画面")).toBeTruthy();
 rerender(<VideoLessonProgress isStreaming events={[media,progress("code_generation")]}/>);
 expect(screen.queryByText("先看看已知条件。")).toBeNull();
 expect(screen.getByText("设计分镜")).toBeTruthy();
});
it("prioritizes verified board over preview and clears it on completion",()=>{
 const board:StreamEvent={...progress("board",{reuse:"verified_text",question:"求面积"}),
 type:"content",content:"**答案：40**\n1. 先确定长和宽。\n2. 将长和宽相乘。"};
 const {rerender}=render(<VideoLessonProgress isStreaming events={[board,media]}/>);
 expect(screen.getByText(/已核验板书/)).toBeTruthy();
 expect(screen.queryByText("先看看已知条件。")).toBeNull();
 rerender(<VideoLessonProgress isStreaming={false} events={[board,media]}/>);
 expect(screen.queryByText(/已核验板书/)).toBeNull();
});
it("does not claim compilation during picture analysis",()=>{
 render(<VideoLessonProgress isStreaming events={[progress("render_check",{phase:"input"})]}/>);
 expect(screen.getByText("识别题图")).toBeTruthy();
 expect(screen.queryByText("编译检查")).toBeNull();
});

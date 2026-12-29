import {afterEach,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import {VideoLessonProgress} from "@/features/chat/messages/VideoLessonProgress";
import type {StreamEvent} from "@/features/chat/model/protocol";
const fetchAudio=vi.hoisted(()=>vi.fn());
vi.mock("@/shared/api/client",()=>({apiUrl:(x:string)=>x,apiFetch:fetchAudio}));
vi.mock("@/lib/tutor-profile-api",()=>({getActiveChildId:()=>"student"}));
afterEach(()=>{cleanup();vi.restoreAllMocks();fetchAudio.mockReset();});
const token="a".repeat(48);
function event(first_audio=token,stage="render_check"):StreamEvent{
 return {stage,type:"progress",metadata:{first_audio},source:"video_lesson",timestamp:1,content:"生成中"};
}
it("only fetches on demand and releases audio on rewrite",async()=>{
 const create=vi.fn(()=>"blob:test");
 const revoke=vi.fn();
 Object.assign(URL,{createObjectURL:create,revokeObjectURL:revoke});
 const play=vi.spyOn(HTMLMediaElement.prototype,"play").mockResolvedValue(undefined);
 const pause=vi.spyOn(HTMLMediaElement.prototype,"pause").mockImplementation(()=>{});
 fetchAudio.mockResolvedValue(new Response("sound",{headers:{"content-type":"audio/mpeg"}}));
 const view=render(<VideoLessonProgress isStreaming events={[event()]}/>);
 expect(fetchAudio).not.toHaveBeenCalled();
 fireEvent.click(screen.getByText("试听第一幕"));
 await waitFor(()=>expect(play).toHaveBeenCalledOnce());
 expect(JSON.parse(fetchAudio.mock.calls[0][1].body)).toEqual({token,child_id:"student"});
 view.rerender(<VideoLessonProgress isStreaming events={[event(),event("","code_generation")]}/>);
 expect(pause).toHaveBeenCalledOnce();
 expect(revoke).toHaveBeenCalledWith("blob:test");
 expect(fetchAudio).toHaveBeenCalledOnce();
});
it("rejects URLs and handles expiry",async()=>{
 const view=render(<VideoLessonProgress isStreaming events={[event("https://example.invalid")]}/>);
 expect(screen.queryByText("试听第一幕")).toBeNull();
 fetchAudio.mockResolvedValue(new Response(null,{status:404}));
 view.rerender(<VideoLessonProgress isStreaming events={[event()]}/>);
 fireEvent.click(screen.getByText("试听第一幕"));
 expect(await screen.findByText(/试听暂不可用/)).toBeTruthy();
});
it("aborts pending download on completion",()=>{
 fetchAudio.mockReturnValue(new Promise(()=>{}));
 const view=render(<VideoLessonProgress isStreaming events={[event()]}/>);
 fireEvent.click(screen.getByText("试听第一幕"));
 view.rerender(<VideoLessonProgress isStreaming={false} events={[event()]}/>);
 expect(fetchAudio.mock.calls[0][1].signal.aborted).toBe(true);
});

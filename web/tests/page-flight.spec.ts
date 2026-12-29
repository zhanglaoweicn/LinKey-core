import {it,expect,vi,afterEach,beforeEach} from "vitest";
import {readHomeworkPage as read} from "@/lib/homework-api";
const ctx=vi.hoisted(()=>({workspace:"w",child:"A",fetch:vi.fn()}));
vi.mock("@/lib/workspace-scope",()=>({activeWorkspaceId:()=>ctx.workspace}));
vi.mock("@/lib/tutor-profile-api",()=>({getActiveChildId:()=>ctx.child}));
vi.mock("@/shared/api/client",()=>({apiUrl:(url:string)=>url,apiFetch:ctx.fetch}));
const imageDataUrl="data:image/png;base64,YWJj";
const response=(data:unknown)=>({json:async()=>data});
beforeEach(()=>{
 vi.useFakeTimers();
 ctx.workspace="w";ctx.child="A";
 ctx.fetch.mockReset().mockImplementation(async (_,init)=>response(init.method==="POST"?
   {ok:true,job_id:"j"}:{ok:true,status:"done",stage:"read",problems:[{id:1}]}));
});
afterEach(()=>vi.useRealTimers());
it("shares upload and poll, keeps progress and edits independent",async()=>{
 const a=vi.fn(),b=vi.fn();
 const p=read({imageDataUrl,onStage:a}),q=read({imageDataUrl,onStage:b});
 await vi.advanceTimersByTimeAsync(499);
 expect(ctx.fetch).toHaveBeenCalledTimes(1);
 await vi.advanceTimersByTimeAsync(1);
 const [x,y]=await Promise.all([p,q]);
 expect(ctx.fetch).toHaveBeenCalledTimes(2);
 expect(a).toHaveBeenCalledWith("read");expect(b).toHaveBeenCalledWith("read");
 expect(x.ok && y.ok).toBe(true);
 expect(x.problems).not.toBe(y.problems);
 const next=read({imageDataUrl});
 await vi.advanceTimersByTimeAsync(501);await next;
 expect(ctx.fetch).toHaveBeenCalledTimes(4);
});
it("cancels one listener without stopping another",async()=>{
 const c=new AbortController();
 const a=read({imageDataUrl,signal:c.signal}),b=read({imageDataUrl});
 c.abort();expect((await a).kind).toBe("aborted");
 await vi.advanceTimersByTimeAsync(501);expect((await b).ok).toBe(true);
});
it("drops queued images on profile switch",async()=>{
 const jobs=["a","b","c"].map(sessionId=>read({imageDataUrl,sessionId}));
 await vi.advanceTimersByTimeAsync(1);
 expect(ctx.fetch).toHaveBeenCalledTimes(2);
 ctx.child="B";
 await vi.advanceTimersByTimeAsync(1000);
 expect((await Promise.all(jobs)).every(x=>x.kind==="aborted")).toBe(true);
 expect(ctx.fetch).toHaveBeenCalledTimes(2);
});
it("separates crops, supports bare base64 and releases cancelled jobs",async()=>{
 const c=new AbortController();
 const jobs=[0,0.5].map(x=>read({imageDataUrl:"YWJj",signal:c.signal,focusBox:{x,y:0,w:.4,h:.4}}));
 await vi.advanceTimersByTimeAsync(1);
 expect(ctx.fetch).toHaveBeenCalledTimes(2);
 expect(ctx.fetch.mock.calls[0][1].body.get("image_base64")).toBe("YWJj");
 c.abort();await Promise.all(jobs);
 await vi.advanceTimersByTimeAsync(3001);
 expect(ctx.fetch).toHaveBeenCalledTimes(2);
});
it("stops before polling across workspaces",async()=>{
 const job=read({imageDataUrl});
 await vi.advanceTimersByTimeAsync(1);ctx.workspace="new";
 await vi.advanceTimersByTimeAsync(501);
 expect((await job).kind).toBe("aborted");
 expect(ctx.fetch).toHaveBeenCalledTimes(1);
});

it("keeps a forced re-read separate from a normal page job",async()=>{
 const calls=[read({imageDataUrl}),read({imageDataUrl,refresh:true})];
 await vi.advanceTimersByTimeAsync(1);
 expect(ctx.fetch).toHaveBeenCalledTimes(2);
 expect(ctx.fetch.mock.calls[0][1].body.has("refresh")).toBe(false);
 expect(ctx.fetch.mock.calls[1][1].body.get("refresh")).toBe("1");
 await vi.advanceTimersByTimeAsync(500);
 expect((await Promise.all(calls)).every(r=>r.ok)).toBe(true);
});
it("asks a capable server immediately and stops after completion",async()=>{
 ctx.fetch.mockImplementation(async (_,init)=>response(init.method==="POST"?
   {ok:true,job_id:"fast",wait_supported:true}:{ok:true,status:"done",problems:[{id:1}]}));
 const pending=read({imageDataUrl});
 await vi.advanceTimersByTimeAsync(5);
 expect(ctx.fetch).toHaveBeenCalledTimes(2);
 expect(ctx.fetch.mock.calls[1][0]).toContain("fast?wait_ms=3500");
 expect((await pending).ok).toBe(true);
});

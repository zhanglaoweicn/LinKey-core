import {it,expect,vi} from "vitest";
import {getTeachingPlan} from "@/lib/homework-api";
const ctx=vi.hoisted(()=>({workspace:"w",child:"A",fetch:vi.fn()}));
vi.mock("@/lib/workspace-scope",()=>({activeWorkspaceId:()=>ctx.workspace}));
vi.mock("@/lib/tutor-profile-api",()=>({getActiveChildId:()=>ctx.child}));
vi.mock("@/shared/api/client",()=>({apiUrl:(url:string)=>url,apiFetch:ctx.fetch}));
it("shares pending teaching plans only within one child/workspace and exact solution",async()=>{
 ctx.fetch.mockResolvedValue({json:async()=>({ok:true})});
 const p={question_text:"x-3=4",solution_text:"x=7"};
 const jobs=[getTeachingPlan(p),getTeachingPlan({...p}),getTeachingPlan({...p,solution_text:"x=8"})];
 ctx.child="B";jobs.push(getTeachingPlan(p));
 ctx.workspace="w2";jobs.push(getTeachingPlan(p));
 expect(ctx.fetch).toHaveBeenCalledTimes(4);
 for(const item of await Promise.all(jobs))expect(item.ok).toBe(true);
 await getTeachingPlan(p);
 expect(ctx.fetch).toHaveBeenCalledTimes(5);
});
it("clears a failed plan immediately",async()=>{
 ctx.fetch.mockRejectedValueOnce(Error("offline")).mockResolvedValue({json:async()=>({ok:true})});
 const p={question_text:"x-3=4"};
 const results=await Promise.allSettled([getTeachingPlan(p),getTeachingPlan(p)]);
 expect(results.map(r=>r.status)).toEqual(["rejected","rejected"]);
 expect(ctx.fetch).toHaveBeenCalledTimes(1);
 expect((await getTeachingPlan(p)).ok).toBe(true);
});

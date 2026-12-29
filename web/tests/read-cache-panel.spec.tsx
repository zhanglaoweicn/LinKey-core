import {it,expect,vi} from "vitest";
import {fireEvent,render,screen} from "@testing-library/react";
import ReadCachePanel from "@/components/solve/ReadCachePanel";
const ctx=vi.hoisted(()=>({fetch:vi.fn(),clear:vi.fn()}));
vi.mock("@/lib/tutor-profile-api",()=>({getActiveChildId:()=>"kid"}));
vi.mock("@/lib/paste-read-cache",()=>({pasteOwner:()=>"owner",clearPasteRead:ctx.clear,loadPasteRead:()=>null}));
vi.mock("@/shared/api/client",()=>({apiUrl:(url:string)=>url,apiFetch:ctx.fetch}));
it("checks counts on demand and clears only after server confirmation",async()=>{
 const fresh={current:false};
 ctx.fetch.mockImplementation(async (_url,options)=>({ok:true,json:async()=>({
   ok:true,pages:JSON.parse(options.body).clear?0:2,bytes:0
 })}));
 render(<ReadCachePanel fresh={fresh}/>);
 expect(ctx.fetch).not.toHaveBeenCalled();
 fireEvent.click(screen.getByText("读题缓存"));
 expect(await screen.findByText(/识别缓存 2 页/)).toBeTruthy();
 fireEvent.click(screen.getByRole("checkbox"));
 expect(fresh.current).toBe(true);
 ctx.fetch.mockRejectedValueOnce(Error("offline"));
 fireEvent.click(screen.getByText("清理本档案缓存"));
 expect(await screen.findByText(/无法管理缓存/)).toBeTruthy();
 expect(ctx.clear).not.toHaveBeenCalled();
 fireEvent.click(screen.getByText("清理本档案缓存"));
 expect(await screen.findByText(/已清理/)).toBeTruthy();
 expect(ctx.clear).toHaveBeenCalledOnce();
 expect(JSON.parse(ctx.fetch.mock.calls.at(-1)?.[1].body)).toEqual({child_id:"kid",clear:true});
});

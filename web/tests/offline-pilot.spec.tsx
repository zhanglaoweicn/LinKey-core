import {render,screen,fireEvent,cleanup,waitFor} from "@testing-library/react";
import {it,expect,afterEach,vi} from "vitest";
import OfflinePilot from "@/components/tutor/OfflinePilot";

const ctx=vi.hoisted(()=>({child:"A",fetch:vi.fn()}));
vi.mock("@/shared/api/client",()=>({apiFetch:ctx.fetch}));
vi.mock("@/lib/tutor-profile-api",()=>({getActiveChildId:()=>ctx.child}));
vi.mock("@/lib/workspace-scope",()=>({activeWorkspaceId:()=>"W"}));
afterEach(()=>{cleanup();ctx.fetch.mockReset();ctx.child="A"});

it("scopes built-in lessons to the current card and closes on a profile change",async()=>{
 const hash="a".repeat(64);
 const items=[{card_id:"physics-044",title:"杠杆平衡"},{card_id:"physics-055",title:"电路"}].map(x=>({...x,schema:2,review:"pilot",sha256:hash}));
 ctx.fetch.mockResolvedValueOnce({json:async()=>({items})}).mockResolvedValueOnce({ok:true,json:async()=>({sha256:hash,html:"<p>平衡</p>"})});
 render(<OfflinePilot cardId="physics-044"/>);
 fireEvent.click(await screen.findByText("杠杆平衡"));
 expect(screen.queryByText("电路")).toBeNull();
 const frame=await screen.findByTitle("杠杆平衡");
 expect(frame.getAttribute("sandbox")).toBe("allow-scripts");
 expect(frame.getAttribute("srcdoc")).toContain("平衡");
 ctx.fetch.mockResolvedValueOnce({ok:true,json:async()=>({items})});
 ctx.child="B";
 await waitFor(()=>expect(screen.queryByTitle("杠杆平衡")).toBeNull());
});

it("keeps the parent page usable if local lessons are unavailable",async()=>{
 ctx.fetch.mockRejectedValueOnce(Error("offline"));
 render(<><div>知识点</div><OfflinePilot/></>);
 await waitFor(()=>expect(ctx.fetch).toHaveBeenCalledTimes(1));
 expect(screen.getByText("知识点")).toBeTruthy();
 expect(screen.queryByLabelText("离线探究")).toBeNull();
});

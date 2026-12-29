import {cleanup,render,screen,fireEvent} from "@testing-library/react";
import {afterEach,it,expect,vi} from "vitest";
import {snapshot,evidenceOf} from "@/lib/review-evidence";
import {ReviewCard} from "@/components/homework/TeachingPlanDialog";
vi.mock("@/lib/tutor-profile-api",()=>({getActiveChildId:()=>"a"}));
afterEach(()=>{cleanup();localStorage.clear()});
it("retains metadata without drafts or inferred grades",()=>{
 const saved=snapshot("private","reference",true,false,true);
 expect(saved).toMatchObject({task:"迁移",basis:"独立作答",comparison:"待人工核对"});
 expect(evidenceOf({...saved,answer:"secret"})).toEqual(saved);
 expect(JSON.stringify(saved)).not.toContain("private");
 expect(snapshot("  ","",true,true,false).basis).toBe("仅自评");
 expect(snapshot("a","a",true,true,false).basis).toBe("提示后作答");
 expect(snapshot("a","a",false,false,false).comparison).toBe("未比对");
});
it("discards invalid or legacy evidence",()=>{
 const e=snapshot("a","a",true,false,false);
 expect(evidenceOf(e)?.comparison).toBe("文本一致");
 for(const v of [null,{}, {...e,at:Date.now()+60000},{...e,basis:"仅自评"},{...e,task:"raw"}]) expect(evidenceOf(v)).toBeUndefined();
});
it("remembers reference exposure across task switches",()=>{
 render(<ReviewCard card={{errors:[],check:"q",answer:"a",transfer:"q2",transfer_answer:"b"} as any} owner="a" cardId="x" title="t" question="q" close={()=>{}}/>);
 fireEvent.click(screen.getByText("做完再看参考"));
 fireEvent.click(screen.getByText("换一题试试"));
 fireEvent.click(screen.getByText("基础自测"));
 fireEvent.change(screen.getByLabelText("我的作答"),{target:{value:"secret"}});
 expect((screen.getByText("独立完成") as HTMLButtonElement).disabled).toBe(true);
 fireEvent.click(screen.getByText("提示后完成"));
 expect(screen.getByText(/基础 · 提示后作答/)).toBeTruthy();
 expect(localStorage.getItem("linkey.review.v1/a/x")).not.toContain("secret");
});
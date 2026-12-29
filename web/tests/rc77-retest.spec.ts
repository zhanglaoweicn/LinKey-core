import {it,expect} from "vitest";
import {retestReady,planReview} from "@/lib/review-schedule";
import {snapshot} from "@/lib/review-evidence";
const e=snapshot("a","a",true,false,false), day=86400000;
const old={level:"独立完成" as const,due:e.at,evidence:{...e,at:e.at-day}};
it("requires elapsed time and due date",()=>{
 expect(retestReady(old,e.at)).toBe(true);
 expect(retestReady({...old,due:e.at+1},e.at)).toBe(false);
 expect(retestReady({...old,evidence:{...e,at:e.at-day+1}},e.at)).toBe(false);
});
it("never promotes a legacy rating or earlier unresolved attempt",()=>{
 expect(retestReady({...old,evidence:undefined},e.at)).toBe(false);
 expect(retestReady({...old,evidence:{...old.evidence,comparison:"待人工核对"}},e.at)).toBe(false);
});
it("requires comparison, independence and matching self rating",()=>{
 for(const x of [snapshot("a","a",false,false,false),snapshot("a","a",true,true,false),snapshot("b","a",true,false,false)])
 expect(planReview(old,"独立完成",x).level).not.toBe("复测通过");
 expect(planReview(old,"提示后完成",e).level).not.toBe("复测通过");
 expect(planReview(old,"独立完成",{...e,task:"迁移"})).toMatchObject({level:"复测通过",due:e.at+7*day});
});
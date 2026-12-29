import {it,expect} from "vitest";
import {dueFirst,planReview} from "@/lib/review-schedule";
import {snapshot} from "@/lib/review-evidence";
const e=snapshot("a","a",true,false,false), day=86400000;
it("separates retry, supported and independent windows",()=>{
 expect(planReview(null,"再练一次",e).due).toBe(e.at+600000);
 expect(planReview(null,"提示后完成",e).due).toBe(e.at+day);
 expect(planReview(null,"独立完成",e).due).toBe(e.at+3*day);
});
it("avoids a long interval on an unresolved comparison",()=>{
 expect(planReview({due:1,level:"独立完成"},"独立完成",{...e,comparison:"待人工核对"})).toMatchObject({level:"独立完成",due:e.at+day});
});
it("early practice cannot push back the next appointment",()=>{
 const due=e.at+5000;
 expect(planReview({due,level:"独立完成"},"独立完成",e)).toMatchObject({due,level:"独立完成"});
});
it("keeps overdue work ahead of recent weak items without admitting future cards",()=>{
 const xs=[{weak:false,due:day+1},{weak:true,due:day+2},{weak:false,due:0},{weak:true,due:3*day}];
 expect(dueFirst(xs,2*day)).toEqual([xs[2],xs[1],xs[0]]);
});
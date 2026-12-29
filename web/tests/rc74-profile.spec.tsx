import {cleanup,render,screen,fireEvent,act} from "@testing-library/react";
import {afterEach,it,expect} from "vitest";
import {historyDays,LearningProfile} from "@/components/homework/LearningProfile";
import {learningEvent} from "@/lib/learning-event";
import {record} from "@/lib/work-review";
afterEach(()=>{cleanup();localStorage.clear()});
it("counts each handwritten attempt once and separates owners",()=>{
 const at=Date.now();
 record("a/b",{kp:"x",at,mode:"提示后练习",count:3,flagged:true});
 learningEvent("a/b","work_review","attempt_only");
 learningEvent("a/b","独立完成","self_rating");
 expect(historyDays("a/b",7)).toMatchObject([{help:1,solo:0,rating:1,other:0}]);
 expect(historyDays("a",30)).toEqual([]);
});
it("uses local calendar days, ignores damaged and future entries",()=>{
 const now=new Date(2026,11,26,12).getTime();
 const at=new Date(2026,11,19,23).getTime();
 localStorage.setItem("linkey.activity.v1/a",JSON.stringify([null,...[at,now+1,"1"].map(at=>({at,kind:"hint",evidence:"interaction"}))]));
 expect(historyDays("a",7,now)).toEqual([]);
 expect(historyDays("a",30,now)).toMatchObject([{other:1}]);
 localStorage.setItem("linkey.activity.v1/a","{");
 expect(historyDays("a",30,now)).toEqual([]);
});
it("refreshes without displaying raw activity text",()=>{
 const {rerender}=render(<LearningProfile owner="a" now={Date.now()}/>);
 fireEvent.click(screen.getByText(/本机学习档案/));
 act(()=>learningEvent("a","private content","interaction"));
 expect(screen.getByText(/有记录的天数/)).toBeTruthy();
 expect(screen.queryByText(/private content/)).toBeNull();
 rerender(<LearningProfile owner="b" now={Date.now()}/>);
 expect(screen.getByText(/还没有学习记录/)).toBeTruthy();
});
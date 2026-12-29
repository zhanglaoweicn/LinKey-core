import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import {it,expect,afterEach,vi} from "vitest";
import FamilyCheck from "@/app/tutor/settings/FamilyCheck";
import {ReviewCard} from "@/components/homework/TeachingPlanDialog";
import {reviewRows} from "@/components/homework/TodayReview";
import {historyDays} from "@/components/homework/LearningProfile";
import {leaveLesson,takeLesson} from "@/lib/lesson-bridge";
const profile=vi.hoisted(()=>({id:"student-a"}));
vi.mock("@/lib/tutor-profile-api",()=>({getActiveChildId:()=>profile.id}));
vi.mock("@/components/tutor/TutorProfileProvider",()=>({useTutorProfile:()=>({activeProfile:profile})}));
afterEach(()=>{cleanup();vi.useRealTimers();profile.id="student-a";localStorage.clear();sessionStorage.clear()});
const card={version:2,location:"章节",check:"2+2",answer:"4",transfer:"3+2",transfer_answer:"5",errors:[]};
const view=()=>render(<ReviewCard card={card} question="题" owner={profile.id} cardId="math-001" title="计算" close={()=>{}}/>);
const answer=(value:string)=>{
 fireEvent.change(screen.getByLabelText("我的作答"),{target:{value}});
 fireEvent.click(screen.getByText("做完再看参考"));
 fireEvent.click(screen.getByText("独立完成"));
};
it("follows a family across course, review, student switch and delayed transfer",()=>{
 vi.useFakeTimers();
 const a=profile.id;
 const token=leaveLesson(a,"demo",3,"private lesson text");
 expect(takeLesson(a,token)?.href).toContain("step=3");
 view();answer("4");cleanup();
 expect(reviewRows(a)[0].level).toBe("独立完成");
 expect(historyDays(a,7)[0].rating).toBe(1);
 profile.id="student-b";
 expect(reviewRows(profile.id)).toEqual([]);expect(historyDays(profile.id,7)).toEqual([]);
 view();expect(screen.getByText(/初次学习/)).toBeTruthy();cleanup();
 profile.id=a;vi.advanceTimersByTime(4*86400000);
 view();fireEvent.click(screen.getByText(/用变式复测/));answer("5");
 expect(reviewRows(a)[0].level).toBe("复测通过");
 expect(historyDays(a,7)).toHaveLength(2);
 expect(sessionStorage.length).toBe(0);
});
it("a stale view cannot write to another student",()=>{
 view();profile.id="student-b";answer("4");
 expect(localStorage.length).toBe(0);
});
it("manual check marks reset without recording a result",()=>{
 render(<FamilyCheck/>);
 fireEvent.click(screen.getByLabelText("读题"));
 expect(screen.getByText(/已勾选 1/)).toBeTruthy();
 fireEvent.click(screen.getByText("重新自查"));
 expect(screen.getByText(/已勾选 0/)).toBeTruthy();
 expect(localStorage.length+sessionStorage.length).toBe(0);
});
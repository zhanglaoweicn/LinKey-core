import {it,expect,afterEach,vi} from "vitest";
import {leaveLesson,takeLesson} from "@/lib/lesson-bridge";
afterEach(()=>{sessionStorage.clear();vi.useRealTimers()});
it("carries the question only once and encodes the return step",()=>{
 const token=leaveLesson("a","q&other=3",2,"private");
 expect(token).not.toContain("private");
 expect(takeLesson("a",token)).toMatchObject({text:"private",href:"/tutor/courseware/player?turn=q%26other%3D3&step=2"});
 expect(takeLesson("a",token)).toBeNull();
});
it("rejects another child, stale links and invalid steps",()=>{
 const token=leaveLesson("a","q",1,"text");
 expect(takeLesson("b",token)).toBeNull();
 expect(takeLesson("a",token)).toBeNull();
 expect(leaveLesson("a","q",-1,"text")).toBe("");
 vi.useFakeTimers();const t=leaveLesson("a","q",1,"text");
 vi.advanceTimersByTime(121000);expect(takeLesson("a",t)).toBeNull();
});
it("an old link cannot consume a newer draft",()=>{
 const old=leaveLesson("a","q",2,"old");
 const latest=leaveLesson("a","s",3,"new");
 expect(takeLesson("a",old)).toBeNull();
 expect(takeLesson("a",latest)?.text).toBe("new");
});
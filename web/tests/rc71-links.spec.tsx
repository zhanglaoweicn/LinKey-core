import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { Queue, reviewRows, LearningPanel } from "@/components/homework/TodayReview";
vi.mock("@/components/tutor/TutorProfileProvider",()=>({useTutorProfile:()=>({activeProfile:{id:"default"}})}));
vi.mock("@/lib/api",()=>({apiUrl:(p:string)=>p,apiFetch:async(p:string)=>({json:async()=>p.endsWith("labels")?{labels:{a:"旧卡"}}:{}})}));
afterEach(()=>{cleanup();localStorage.clear()});
it("keeps comparison distinct from prerequisites",()=>{
 const data={title:"温度",before:[{id:"one",name:"测量",strength:"soft",review:"human_reviewed"}],after:[],
 connections:[{id:"two",name:"温差",kind:"contrast" as const,reason:"先比较变化量"}],review:undefined}
 render(<LearningPanel data={data} id="x" owner="default"/>)
 expect(screen.getByText(/建议顺序/)).toBeTruthy()
 const summary=screen.getByText(/易混辨析/)
 expect(summary.closest("details")?.open).toBe(false)
 fireEvent.click(summary)
 expect(summary.closest("details")?.open).toBe(true)
 expect(screen.getByText("打开相关知识卡").getAttribute("href")).toBe("/tutor/kp/two")
 expect(localStorage.length).toBe(0)
})

import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { Queue, reviewRows, LearningPanel } from "@/components/homework/TodayReview";
vi.mock("@/components/tutor/TutorProfileProvider",()=>({useTutorProfile:()=>({activeProfile:{id:"default"}})}));
vi.mock("@/lib/api",()=>({apiUrl:(p:string)=>p,apiFetch:async(p:string)=>({json:async()=>p.endsWith("labels")?{labels:{a:"旧卡"}}:{}})}));
afterEach(()=>{cleanup();localStorage.clear()});
it("separates profiles and due dates, reads RC59 records",async()=>{
  localStorage.setItem("linkey.review.v1/default/a",JSON.stringify({level:"独立完成",due:1}));
  localStorage.setItem("linkey.review.v1/default/b",JSON.stringify({level:"提示后完成",title:"明天",due:Date.now()+86400000}));
  localStorage.setItem("linkey.review.v1/default/x","bad");
  localStorage.setItem("linkey.review.v1/other/c",JSON.stringify({level:"再练一次",due:1}));
  expect(reviewRows("default").map(r=>r.id)).toEqual(["a","b"]);
  render(<Queue owner="default"/>);
  expect(await screen.findByText("旧卡")).toBeTruthy();
  expect(screen.queryByText("明天")).toBeNull();
  fireEvent.click(screen.getByText(/需巩固/));
  expect(screen.getByText("明天")).toBeTruthy();
});
it("links both directions and updates the number line",()=>{
  const data={title:"有理数",before:[{name:"起点",id:"a"}],after:[{name:"后续点",id:"b"}],
    review:{version:2,location:"",check:"基础",answer:"答案",transfer:"",errors:[]}};
  render(<LearningPanel data={data} id="math-002" owner="default"/>);
  expect(screen.getByText("起点").getAttribute("href")).toBe("/tutor/kp/a");
  expect(screen.getByText("后续点").getAttribute("href")).toBe("/tutor/kp/b");
  fireEvent.click(screen.getByText("开始自测"));
  fireEvent.click(screen.getByText(/拖动数轴/));
  fireEvent.change(screen.getByLabelText("数轴位置"),{target:{value:7}});
  expect(screen.getByText(/距原点 7/)).toBeTruthy();
});

import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { ReviewCard } from "@/components/homework/TeachingPlanDialog";

afterEach(()=>{cleanup();localStorage.clear()});
const card = {version:2,location:"章节",check:"基础条件",answer:"参考",transfer:"变式",variant:true,
  transfer_answer:"变式参考",errors:[],probe:{prompt:"问题",choices:["甲","乙"],correct:1,feedback:["核对单位","正确"]}};
const view = (owner="default")=><ReviewCard card={card} question="题" owner={owner} cardId="x" title="考点" close={vi.fn()}/>;
it("separates answers, clears draft and feedback",()=>{
  render(view());
  fireEvent.click(screen.getByText("甲"));
  expect(screen.getByText(/核对单位/)).toBeTruthy();
  fireEvent.change(screen.getByRole("textbox"),{target:{value:"作答"}});
  expect((screen.getByText("独立完成") as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByText("换一题试试"));
  expect(screen.queryByText("变式参考")).toBeNull();
  expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toBe("");
  fireEvent.click(screen.getByText("做完再看参考"));
  expect(screen.getByText("变式参考")).toBeTruthy();
});
it("keeps self assessment per owner without draft",()=>{
  render(view());
  fireEvent.change(screen.getByRole("textbox"),{target:{value:"作答原文"}});
  fireEvent.click(screen.getByText("独立完成"));
  const key="linkey.review.v1/default/x";
  const value=JSON.parse(localStorage.getItem(key)!);
  expect(value.level).toBe("独立完成");
  expect(localStorage.getItem(key)).not.toContain("作答原文");
  cleanup(); render(view("other"));
  expect(screen.getByText(/初次学习/)).toBeTruthy();
  cleanup(); localStorage.setItem(key,JSON.stringify({...value,due:Date.now()-1000,evidence:{...value.evidence,at:Date.now()-4*86400000}})); render(view());
  expect(screen.getByText(/延迟复测/)).toBeTruthy();
  fireEvent.change(screen.getByRole("textbox"),{target:{value:"参考"}});
  fireEvent.click(screen.getByText("做完再看参考"));
  fireEvent.click(screen.getByText("独立完成"));
  expect(screen.getByText(/复测通过/)).toBeTruthy();
});

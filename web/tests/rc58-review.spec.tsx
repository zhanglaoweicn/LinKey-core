import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { ReviewCard } from "@/components/homework/TeachingPlanDialog";

afterEach(cleanup);
const card = {version:1,location:"湘教版",check:"试题",answer:"参考",transfer:"新题",errors:[{pattern:"误区",hint:"提示",prerequisite:"基础"}]};
it("selects focus without auto-generating",()=>{
  const draw=vi.fn(),movie=vi.fn(),close=vi.fn();
  render(<ReviewCard card={card} question="原题" title="考点" draw={draw} movie={movie} close={close}/>);
  fireEvent.click(screen.getByText("误区"));
  expect(screen.getByRole("status").textContent).toContain("基础");
  expect(draw).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("画图解题 · 易错点"));
  expect(draw).toHaveBeenCalledWith(expect.stringContaining("误区"));
  fireEvent.click(screen.getByText("视频解题"));
  expect(movie).toHaveBeenCalledWith(expect.stringContaining("原题"));
  expect(close).toHaveBeenCalledTimes(2);
});
it("hides unavailable actions",()=>{
  render(<ReviewCard card={card} question="题" title="考点" close={vi.fn()}/>);
  expect(screen.queryByText("视频解题")).toBeNull();
});

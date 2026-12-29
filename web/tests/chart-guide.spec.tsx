import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import {afterEach, it, vi, expect} from "vitest";
import type {Chart} from "chart.js";
import ChartGuide from "@/components/visualize/ChartGuide";
vi.mock("@/components/tutor/TutorSpeakButton",()=>({default:({text}:{text:string})=><button aria-label={text}>朗读</button>}));
afterEach(cleanup);
function make(data:(number|null)[]) {
  return {config:{type:"line"},data:{labels:["春","夏","秋"],datasets:[{label:"雨量",data}]},
    canvas:document.createElement("canvas"),ctx:{},getDatasetMeta:()=>({data:[]}),
    setActiveElements:vi.fn(),update:vi.fn()} as unknown as Chart;
}
it("keeps gaps and highlights tied maxima without inventing a trend",()=>{
  const chart=make([20,null,20]);
  render(<ChartGuide chart={chart}/>);
  expect(chart.update).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("逐项读图"));
  expect(chart.setActiveElements).toHaveBeenLastCalledWith([{datasetIndex:0,index:0}]);
  fireEvent.click(screen.getByText("下一项"));
  expect(screen.getByText(/没有记录/)).toBeTruthy();
  fireEvent.click(screen.getByText("下一项"));
  expect(screen.queryByText(/上一项/)).toBeNull();
  fireEvent.click(screen.getByText("核对预测"));
  expect(screen.getByText(/并列最高/)).toBeTruthy();
  expect(chart.setActiveElements).toHaveBeenLastCalledWith([{datasetIndex:0,index:0},{datasetIndex:0,index:2}]);
  fireEvent.click(screen.getByText("再试一次"));
  expect(chart.setActiveElements).toHaveBeenLastCalledWith([]);
});
it("skips unsupported and misaligned series",()=>{
  const chart=make([1,2]);
  const {container}=render(<ChartGuide chart={chart}/>);
  expect(container.innerHTML).toBe("");
});

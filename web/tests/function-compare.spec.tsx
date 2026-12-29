import {render, fireEvent} from "@testing-library/react";
import {expect, it} from "vitest";
import FunctionLabRenderer from "@/components/visualize/FunctionLabRenderer";

it("compares at the same x without clamping offscreen results", () => {
  const ui = render(<FunctionLabRenderer spec={{kind:"function-lab",expression:"a*x",xRange:[0,4],yRange:[0,3],
    parameters:[{name:"a",symbol:"A",value:1,min:0,max:3,step:1}]}}/>);
  fireEvent.change(ui.getByLabelText(/取点 x/),{target:{value:"2"}});
  fireEvent.click(ui.getByText("保留当前曲线"));
  fireEvent.change(ui.getByLabelText("参数 A"),{target:{value:"2"}});
  expect(ui.container.querySelector("output")!.textContent).toContain("当前值 4（图外） · 虚线原值 2 · Δy ≈ 2");
  fireEvent.click(ui.getByText("重置参数"));
  expect(ui.container.querySelector("output")!.textContent).not.toContain("Δy");
});

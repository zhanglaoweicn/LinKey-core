import {fireEvent, render} from "@testing-library/react";
import {expect, it} from "vitest";
import TimelineRenderer from "@/components/visualize/TimelineRenderer";

it("steps across the era boundary and restores the overview", () => {
  const events = [-2, -1, 1, 2].map((y,i) => ({id:String(i),label:"节点"+i,start_year:y,end_year:y}));
  const ui = render(<TimelineRenderer spec={{kind:"timeline", events}}/>);
  const click = (name:string) => fireEvent.click(ui.getByText(name));
  const nodes = () => [...ui.container.querySelectorAll("svg circle")].map(c => Number(c.getAttribute("cx")));
  const xs = nodes();
  expect(xs).toHaveLength(4);
  expect(xs[2]-xs[1]).toBeCloseTo(xs[1]-xs[0]);
  click("逐步讲解");
  expect(nodes()).toHaveLength(1);
  click("下一步");
  expect(nodes()).toHaveLength(2);
  click("上一步");
  expect(nodes()).toHaveLength(1);
  click("显示全部");
  expect(nodes()).toHaveLength(4);
});

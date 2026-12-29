import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import FractionBars from "@/components/visualize/FractionBars";

it("compares original fractions, updates and restores", () => {
  render(<FractionBars data={{values:[[1,2],[2,4]]}}/>);
  for(let i=0;i<3;i++) fireEvent.click(screen.getByText("下一步"));
  expect(screen.getByText(/1\/2 = 2\/4/)).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("下方涂色份数"),{target:{value:"3"}});
  expect(screen.getByText(/1\/2 < 3\/4/)).toBeInTheDocument();
  fireEvent.click(screen.getByText("恢复原题"));
  expect(screen.getByText("先看同一个整体")).toBeInTheDocument();
});

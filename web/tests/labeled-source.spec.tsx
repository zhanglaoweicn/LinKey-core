import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { LabeledDiagram } from "@/components/homework/DiagramRenderer/labeled";
import type { LabeledSpec } from "@/components/homework/DiagramRenderer/types";

const spec: LabeledSpec = {
  kind: "labeled", body: { x: 100, y: 60, w: 520, h: 280 },
  parts: [
    { label: "图②：第二个位置", at: [440, 90] },
    { label: "①第一个位置", at: [220, 90] },
    { label: "②第二条提示", at: [440, 160] }
  ],
};

it("shows the original figure once, orders labels and supports self-test", () => {
  const { container } = render(<LabeledDiagram spec={spec} source="/figure.jpg" />);
  expect(screen.getByAltText("原题图")).toHaveAttribute("src", "/figure.jpg");
  expect(container.querySelector("svg")).toBeNull();
  expect(Array.from(container.querySelectorAll("strong"), x=>x.textContent)).toEqual(["图①","图②"]);
  fireEvent.click(screen.getByText("遮住讲解自测"));
  expect(screen.queryByText("第二条提示")).toBeNull();
  fireEvent.click(screen.getByText("图②"));
  expect(screen.getByText("第二条提示")).toBeInTheDocument();
});

it("reserves room for text beyond the old schematic edges", () => {
  const { container } = render(<LabeledDiagram spec={spec} />);
  expect(Number(container.querySelector("svg")?.getAttribute("viewBox")?.split(" ")[2])).toBeGreaterThan(720);
});

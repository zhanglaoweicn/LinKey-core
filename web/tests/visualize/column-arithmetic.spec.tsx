import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ColumnArithmeticDiagram } from "@/components/homework/DiagramRenderer/columnarithmetic";
import type { ColumnArithmeticSpec } from "@/components/homework/DiagramRenderer/types";

describe("ColumnArithmeticDiagram", () => {
  it("renders aligned operands, result and carry marks", () => {
    const spec: ColumnArithmeticSpec = {
      kind: "column-arithmetic",
      operator: "+",
      a: "56",
      b: "78",
      result: "134",
      carries: [1, 1],
      caption: "个位 6+8=14，写 4 进 1；十位 5+7+1=13。",
    };
    render(<ColumnArithmeticDiagram spec={spec} />);
    const figure = screen.getByRole("img", { name: /56 \+ 78 = 134/ });
    expect(figure).toBeInTheDocument();
    expect(figure.textContent).toContain("个位 6+8=14");
    // Digits and the two carry marks are rendered as SVG cells.
    expect(screen.getAllByText("1").length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText("4").length).toBeGreaterThanOrEqual(1);
  });

  it("renders subtraction borrow marks and multiplication partials", () => {
    const subtraction: ColumnArithmeticSpec = {
      kind: "column-arithmetic",
      operator: "-",
      a: "52",
      b: "38",
      result: "14",
      borrows: [1, 0],
      caption: "个位 2 不够减 8，向十位借一。",
    };
    const { rerender } = render(<ColumnArithmeticDiagram spec={subtraction} />);
    expect(screen.getByRole("img", { name: /52 - 38 = 14/ })).toBeInTheDocument();
    expect(screen.getByText("个位 2 不够减 8，向十位借一。")).toBeInTheDocument();

    const multiplication: ColumnArithmeticSpec = {
      kind: "column-arithmetic",
      operator: "×",
      a: "56",
      b: "78",
      result: "4368",
      partials: [
        { digit: 8, place: 0, value: "448" },
        { digit: 7, place: 1, value: "3920" },
      ],
      caption: "先算 56×8，再算 56×70，最后相加。",
    };
    rerender(<ColumnArithmeticDiagram spec={multiplication} />);
    expect(screen.getByRole("img", { name: /56 × 78 = 4368/ })).toBeInTheDocument();
    expect(screen.getByText("先算 56×8，再算 56×70，最后相加。")).toBeInTheDocument();
  });
});

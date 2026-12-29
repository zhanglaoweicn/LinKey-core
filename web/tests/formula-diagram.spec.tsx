import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { FormulaDiagram } from "@/components/homework/DiagramRenderer/formula";

it("renders a multi-step derivation with step notes", () => {
  render(
    <FormulaDiagram
      spec={{
        kind: "formula",
        title: "先化简，再求值",
        steps: [
          { latex: "3x+2x^2-1-x-3x^2", note: "去括号" },
          { latex: "-x^2+2x-1", note: "合并同类项" },
          { latex: "0", note: "代入 x=1" },
        ],
      }}
    />,
  );
  expect(screen.getByRole("img", { name: "先化简，再求值" })).toBeInTheDocument();
  expect(screen.getByText("去括号")).toBeInTheDocument();
  expect(screen.getByText("合并同类项")).toBeInTheDocument();
  expect(screen.getByText("代入 x=1")).toBeInTheDocument();
});

it("still renders a single-formula payload", () => {
  render(
    <FormulaDiagram
      spec={{ kind: "formula", title: "求根公式", latex: "x=1" }}
    />,
  );
  expect(screen.getByRole("img", { name: "求根公式" })).toBeInTheDocument();
});

import { describe, expect, it } from "vitest";

import { collapseQuestionLabel } from "@/lib/pending-prompt";

describe("collapseQuestionLabel", () => {
  it("folds a doubled label from an OCR'd paper problem", () => {
    expect(collapseQuestionLabel("请一步一步讲这道题：\n题目：题目：求 x²-3x+2=0 的根")).toBe(
      "请一步一步讲这道题：\n题目：求 x²-3x+2=0 的根"
    );
  });

  it("keeps a single label untouched", () => {
    const text = "题目：求 x²-3x+2=0 的根";
    expect(collapseQuestionLabel(text)).toBe(text);
  });

  it("folds mixed half-width colon and English labels", () => {
    expect(collapseQuestionLabel("Question: Question: solve for x")).toBe(
      "Question: solve for x"
    );
  });

  it("folds three stacked labels in one call", () => {
    expect(collapseQuestionLabel("题目：题目：题目：题干")).toBe("题目：题干");
  });

  it("does not touch the label appearing inside the problem body", () => {
    const text = "题目：阅读材料，回答问题：题目：二字在文中的作用";
    expect(collapseQuestionLabel(text)).toBe(text);
  });
});

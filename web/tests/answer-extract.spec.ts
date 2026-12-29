import { describe, expect, it } from "vitest";

import { extractAnswer } from "@/lib/answer-extract";

describe("extractAnswer", () => {
  it("pulls a bold answer line written at the end", () => {
    const result = extractAnswer(
      "先逐块认读剖面图。\n\n1. **找岩浆岩**：三类岩体。\n2. **排序**：玄武岩脉最晚。\n\n**答案：C（3 次）**",
    );
    expect(result?.answer).toBe("C（3 次）");
    expect(result?.body).not.toContain("答案");
    expect(result?.body).toContain("找岩浆岩");
  });

  it("reads the line under a 答案 heading", () => {
    const result = extractAnswer(
      "## 答案\n\n**1. C 2. A 3. D**\n\n## 解题过程\n\n1. 先算日出。",
    );
    expect(result?.answer).toBe("1. C 2. A 3. D");
    expect(result?.body).toContain("解题过程");
    expect(result?.body).not.toContain("1. C 2. A 3. D");
  });

  it("keeps the blank-answer (hint) mode intact", () => {
    expect(extractAnswer("过程……\n\n**答案：____**")).toBeNull();
  });

  it("ignores prose that happens to contain the word 答案", () => {
    expect(extractAnswer("这道题的答案需要你结合图来判断。\n1. 先看等高线。")).toBeNull();
  });

  it("ignores 答案 inside a code fence", () => {
    expect(extractAnswer("```\n答案：C\n```\n1. 说明")).toBeNull();
  });
});

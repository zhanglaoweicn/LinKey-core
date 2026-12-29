import { describe, expect, it } from "vitest";

import { extractAnswerSteps } from "@/lib/answer-steps";

describe("extractAnswerSteps", () => {
  it("recognises a sequential numbered list", () => {
    const steps = extractAnswerSteps(
      ["1. 先求 AB：用勾股定理", "2. 再求 sin A：对边比斜边", "3. 检查单位"].join("\n"),
    );
    expect(steps.map((s) => s.index)).toEqual([1, 2, 3]);
    expect(steps[0].title).toContain("勾股定理");
  });

  it("ignores numbered lines inside code fences", () => {
    const steps = extractAnswerSteps(
      ["```", "1. not a step", "2. not either", "```", "1. 真第一步", "2. 真第二步"].join("\n"),
    );
    expect(steps.map((s) => s.title)).toEqual(["真第一步", "真第二步"]);
  });

  it("does not treat a single numbered line as steps", () => {
    expect(extractAnswerSteps("1. 只有一个编号，不算步骤")).toEqual([]);
  });

  it("keeps the longest run starting at 1", () => {
    const steps = extractAnswerSteps(
      ["1. 一步", "2. 两步", "", "重新来：", "1. 甲方案", "2. 乙方案", "3. 丙方案"].join("\n"),
    );
    expect(steps.map((s) => s.title)).toEqual(["甲方案", "乙方案", "丙方案"]);
  });

  it("recognises bold numbered steps", () => {
    const steps = extractAnswerSteps(
      ["**1. 定义域：x≠0**", "解释一句。", "**2. 奇偶性：偶函数**", "**3. 零点：±1**"].join("\n"),
    );
    expect(steps.map((s) => s.index)).toEqual([1, 2, 3]);
    expect(steps[0].title).toContain("定义域");
  });

  it("supports (1) style numbering", () => {
    const steps = extractAnswerSteps(["（1）先配方", "（2）再求顶点"].join("\n"));
    expect(steps.map((s) => s.index)).toEqual([1, 2]);
  });

  it("captures each step's explanation as text", () => {
    const steps = extractAnswerSteps(
      ["1. 先求 AB：用勾股定理，AB²=3²+4²", "2. 再求 sin A：对边比斜边，得 3/5"].join("\n"),
    );
    expect(steps[0].text).toContain("勾股定理");
    expect(steps[0].text).toContain("3²+4²");
    expect(steps[1].text).toContain("3/5");
  });

  it("step text falls back to title when the line is a bare heading", () => {
    const steps = extractAnswerSteps(["1. 第一步", "2. 第二步"].join("\n"));
    expect(steps[0].text).toBe(steps[0].title);
  });
});

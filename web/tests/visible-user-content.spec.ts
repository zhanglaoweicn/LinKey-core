import { describe, expect, it } from "vitest";

import { guidedPrefix } from "@/lib/answer-mode";
import { visibleQuestionText, withoutGuidedPrompt } from "@/lib/visible-user-content";

describe("visibleQuestionText", () => {
  it("keeps only the question after a 题目： marker", () => {
    const raw = "请一步一步讲这道题：\n读图要求：……\n题目：求抛物线 y=x^2 的顶点。";
    expect(visibleQuestionText(raw)).toBe("求抛物线 y=x^2 的顶点。");
  });

  it("strips the Chinese first-line instruction when there is no marker", () => {
    expect(visibleQuestionText("请一步一步讲这道题：\n化简 (3x+2x²-1)-(x+3x²)")).toBe(
      "化简 (3x+2x²-1)-(x+3x²)",
    );
  });

  it("strips the English first-line instruction used by 错题本 entries", () => {
    // 英文界面下错题本/今日页曾拼 t("Explain this problem step by step:")，
    // 中文正则匹配不到，学生气泡会原样露出这句内部提示词。
    expect(visibleQuestionText("Explain this problem step by step:\n求抛物线 y=x^2 的顶点。")).toBe(
      "求抛物线 y=x^2 的顶点。",
    );
  });

  it("leaves an ordinary learner message untouched", () => {
    const raw = "Explain why the sky is blue:\n瑞利散射和波长的四次方有关。";
    expect(visibleQuestionText(raw)).toBe(raw);
  });

  it("returns the original when stripping would leave nothing", () => {
    expect(visibleQuestionText("Explain this problem step by step:")).toBe(
      "Explain this problem step by step:",
    );
  });
});

it("hides only the automatic guided-mode prefix, preserving the student question", () => {
  const text = "我的题目：36 + 27，为什么进位？";
  expect(withoutGuidedPrompt(guidedPrefix() + "\n\n" + text)).toBe(text);
  expect(withoutGuidedPrompt(text)).toBe(text);
  expect(visibleQuestionText(guidedPrefix() + "\n\n36+27")).toBe("36+27");
});

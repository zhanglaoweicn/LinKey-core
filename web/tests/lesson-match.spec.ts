import { describe, expect, it } from "vitest";

import { findLessonForQuestion, questionSimilarity } from "@/lib/lesson-match";

const lessons = [
  {
    turn_id: "turn_a",
    title: "正方体体对角线",
    question:
      "请把这道题讲成一段2-4分钟的视频微课，重点讲清每一步为什么这么做：\n正方体 ABCD-A₁B₁C₁D₁ 的棱长为2，求对角线 AC₁ 的长。",
  },
  {
    turn_id: "turn_b",
    title: "二次函数图象",
    question: "请逐步讲解这道题：\n已知函数 f(x)=x²-4x+3，求它的最小值。",
  },
];

describe("lesson matching", () => {
  it("matches the same question written with a different prompt prefix", () => {
    const turn = findLessonForQuestion(
      "正方体 ABCD-A₁B₁C₁D₁ 的棱长为 2，求对角线 AC₁ 的长。",
      lessons,
    );
    expect(turn).toBe("turn_a");
  });

  it("returns the closest lesson for a lightly re-transcribed question", () => {
    const turn = findLessonForQuestion("已知函数 f(x)=x^2-4x+3，求它的最小值", lessons);
    expect(turn).toBe("turn_b");
  });

  it("does not match a different problem", () => {
    const turn = findLessonForQuestion("解方程 x²-9=0，并写出两根。", lessons);
    expect(turn).toBeNull();
  });

  it("scores identical text higher than unrelated text", () => {
    const same = questionSimilarity("求 3 和 4 的斜边", "求 3 和 4 的斜边");
    const diff = questionSimilarity("求 3 和 4 的斜边", "解方程 x²-9=0");
    expect(same).toBeGreaterThan(diff);
    expect(same).toBeGreaterThan(0.99);
  });
});

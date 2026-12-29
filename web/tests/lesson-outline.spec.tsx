import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import LessonOutline from "@/components/video-lesson/LessonOutline";
import type { LessonContextPayload } from "@/lib/lesson-context-api";

const CONTEXT: LessonContextPayload = {
  ok: true,
  turn_id: "builtin_math-003",
  card_id: "math-003",
  kp: {
    id: "math-003",
    title: "有理数的加减法",
    subject: "math",
    grade: "七年级上",
    chapter: "有理数",
  },
  outline: [
    {
      chapter: "有理数",
      items: [
        {
          id: "math-003",
          title: "有理数的加减法",
          chapter: "有理数",
          has_lesson: true,
          turn_id: "builtin_math-003",
          duration_s: 110,
          source: "local",
          current: true,
          watched: true,
          completed: true,
          last_at: 1,
        },
        {
          id: "math-004",
          title: "有理数的乘除法",
          chapter: "有理数",
          has_lesson: false,
          turn_id: "",
          duration_s: 0,
          source: "",
          current: false,
          watched: false,
          completed: false,
          last_at: 0,
        },
      ],
    },
  ],
  progress_summary: { total: 2, with_lesson: 1, watched: 1, completed: 1 },
  prev: null,
  next: null,
  related: { prerequisites: [], successors: [] },
  questions: [],
  mistakes: [],
  progress: null,
};

it("renders chapter outline, watch progress and links", () => {
  render(<LessonOutline context={CONTEXT} />);
  expect(screen.getByText("已看 1/1")).toBeTruthy();
  expect(screen.getByText("七年级上 · 有理数")).toBeTruthy();
  const current = screen.getByRole("link", { name: /有理数的加减法/ });
  expect(current.getAttribute("href")).toBe(
    "/tutor/courseware/player?turn=builtin_math-003",
  );
  const pending = screen.getByRole("link", { name: /有理数的乘除法/ });
  expect(pending.getAttribute("href")).toBe("/tutor/kp/math-004");
  expect(screen.getByText("去知识点页")).toBeTruthy();
});

import React from "react";
import { render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import BoardLesson from "@/components/video-lesson/BoardLesson";
import type { AnswerStep } from "@/lib/answer-steps";

const fixture = vi.hoisted(() => ({
  t: (key: string, opts?: Record<string, unknown>) =>
    opts
      ? key.replace(/\{\{(\w+)\}\}/g, (_match, name: string) =>
          String(opts[name] ?? ""),
        )
      : key,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: fixture.t }),
}));

const STEPS: AnswerStep[] = [
  { index: 1, title: "先求 AB", text: "先求 AB：用勾股定理", anchor: "先求 AB" },
  { index: 2, title: "再求 sin A", text: "再求 sin A：对边比斜边", anchor: "再求 sin A" },
];

beforeEach(() => {
  vi.clearAllMocks();
});

it("renders the question and step list", () => {
  render(<BoardLesson question="求 sin A" steps={STEPS} />);
  expect(screen.getByText("求 sin A")).toBeTruthy();
  expect(screen.getByText("先求 AB")).toBeTruthy();
  expect(screen.getByText("再求 sin A")).toBeTruthy();
});

it("renders nothing with fewer than two steps", () => {
  const { container } = render(
    <BoardLesson question="x" steps={STEPS.slice(0, 1)} />,
  );
  expect(container.textContent).toBe("");
});

it("renders the step count badge", () => {
  render(<BoardLesson question="x" steps={STEPS} />);
  expect(screen.getByText("2 步")).toBeTruthy();
});

it("hides the question block when empty", () => {
  const { container } = render(<BoardLesson question="   " steps={STEPS} />);
  const questionBlock = container.querySelector("p.rounded-xl.bg-\\[var\\(--muted\\)\\]");
  expect(questionBlock).toBeNull();
});

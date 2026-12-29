import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import SolveTeachingActions from "@/features/chat/messages/SolveTeachingActions";
import { COMPOSER_PREFILL_EVENT } from "@/components/common/AnswerStepRail";

vi.mock("@/lib/homework-api", () => ({
  fetchFollowupPrompts: vi.fn(async () => ({
    ok: true,
    followups: [
      { id: "f1", label: "先复述第一步", prompt: "这一步为什么先移项？" },
      { id: "f2", label: "检查关键条件", prompt: "如果把常数项改掉会怎样？" },
    ],
  })),
}));

vi.mock("@/components/homework/TeachingPlanDialog", () => ({
  default: ({ open, questionText }: { open: boolean; questionText: string }) =>
    open ? <div role="dialog" aria-label="考点拆解与推荐">{questionText}</div> : null,
}));

afterEach(() => {
  cleanup();
});

describe("post-solve teaching actions", () => {
  it("opens the teaching plan for the solved question", async () => {
    render(<SolveTeachingActions question="解方程 2x+3=7" solution="答案：x=2" />);
    await userEvent.click(screen.getByRole("button", { name: "考点拆解" }));
    expect(screen.getByRole("dialog", { name: "考点拆解与推荐" }).textContent).toContain(
      "解方程 2x+3=7",
    );
  });

  it("loads follow-up prompts and drops the chosen one into the composer", async () => {
    const received: string[] = [];
    const listener = (event: Event) => {
      received.push(String((event as CustomEvent<string>).detail || ""));
    };
    window.addEventListener(COMPOSER_PREFILL_EVENT, listener);
    try {
      render(<SolveTeachingActions question="解方程 2x+3=7" solution="答案：x=2" />);
      await userEvent.click(screen.getByRole("button", { name: "推荐追问" }));
      await waitFor(() => {
        expect(screen.getByText("这一步为什么先移项？")).toBeTruthy();
      });
      await userEvent.click(screen.getByText("这一步为什么先移项？"));
      expect(received).toContain("这一步为什么先移项？");
    } finally {
      window.removeEventListener(COMPOSER_PREFILL_EVENT, listener);
    }
  });
});

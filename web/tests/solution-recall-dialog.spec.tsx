import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import SolutionRecallDialog from "@/components/homework/SolutionRecallDialog";
import {
  assignSolutionAttribution,
  lookupSolutionCard,
  type SolutionCardRecord,
} from "@/lib/homework-api";
import { apiFetch } from "@/shared/api/client";

vi.mock("@/lib/homework-api", () => ({
  lookupSolutionCard: vi.fn(),
  assignSolutionAttribution: vi.fn(),
}));

vi.mock("@/shared/api/client", () => ({
  apiFetch: vi.fn(),
  apiUrl: (path: string) => `http://test${path}`,
}));

vi.mock("@/components/common/RichMarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => (
    <div data-testid="solution-body">{content}</div>
  ),
}));

vi.mock("@/components/common/RichInlineMarkdown", () => ({
  default: ({ content }: { content: string }) => <span>{content}</span>,
}));

const CARD: SolutionCardRecord = {
  id: 1,
  child_id: "kid-a",
  canonical_hash: "abc",
  question_text: "先化简，再求值：(3x+2x²-1)-(x+3x²)，其中x=1。",
  answer: "0",
  solution_text: "原式=-x^2+2x-1，代入 x=1 得 0。",
  subject: "math",
  grade_band: "junior",
  source_session_id: "s1",
  source_message_id: "m1",
  source_turn_id: "t1",
  model: "test-model",
  created_at: 1_700_000_000,
  updated_at: 1_700_000_100,
  last_used_at: 0,
  hit_count: 2,
};

it("shows the previous solution and lets the learner re-explain", async () => {
  vi.mocked(lookupSolutionCard).mockResolvedValue({ ok: true, card: CARD });
  const onClose = vi.fn();
  const onRetry = vi.fn();

  render(
    <SolutionRecallDialog
      open
      questionText={CARD.question_text}
      onClose={onClose}
      onRetry={onRetry}
    />,
  );

  expect(screen.getByText("上次讲解")).toBeInTheDocument();
  await waitFor(() => {
    expect(lookupSolutionCard).toHaveBeenCalledWith(
      expect.objectContaining({ question_text: CARD.question_text }),
    );
  });
  expect(await screen.findByTestId("solution-body")).toHaveTextContent("x=1");
  expect(screen.getByText("0")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /重新讲一遍/ }));
  expect(onClose).toHaveBeenCalledOnce();
  expect(onRetry).toHaveBeenCalledOnce();
});

it("says so when there is no previous solution", async () => {
  vi.mocked(lookupSolutionCard).mockResolvedValue({ ok: true, card: null });
  render(
    <SolutionRecallDialog
      open
      questionText="一道没讲过的新题"
      onClose={() => undefined}
      onRetry={() => undefined}
    />,
  );
  expect(await screen.findByText(/没有找到这道题的上次讲解/)).toBeInTheDocument();
});

it("labels a same-structure template answer and shows its recomputed verification", async () => {
  vi.mocked(lookupSolutionCard).mockResolvedValue({
    ok: true,
    card: {
      ...CARD,
      match: "template",
      answer: "x = 3",
      solution_text: "1. 原方程：4x + 4 = 22 - 2x\n2. 整理得 6x = 18\n答案：x = 3",
      source: "cloud_template",
      verification_method: "local_sympy_linear_recompute+cloud_template",
      verification_evidence: "代入验算：左=右=16",
      template_reference: {
        id: "sol_old",
        question_text: "解方程：3x + 7 = 32 - 2x",
        kp_ids: ["math-009"],
      },
    },
  });
  render(
    <SolutionRecallDialog
      open
      questionText="解方程：4x + 4 = 22 - 2x"
      onClose={() => undefined}
      onRetry={() => undefined}
    />,
  );
  expect(await screen.findByText("同结构题型解答")).toBeInTheDocument();
  expect(screen.getByText(/来自云端已验证同结构模板/)).toBeInTheDocument();
  expect(screen.getByText(/结构参考例题：解方程：3x \+ 7 = 32 - 2x/)).toBeInTheDocument();
  expect(screen.getByText(/核验：代入验算：左=右=16/)).toBeInTheDocument();
});

it("lets the learner manually attribute an unmatched long-tail question", async () => {
  vi.mocked(lookupSolutionCard).mockResolvedValue({
    ok: true,
    card: { ...CARD, kp_ids: [] },
  });
  vi.mocked(apiFetch).mockResolvedValue({
    ok: true,
    json: async () => ({
      total: 1,
      cards: [{ id: "math-001", title: "正数和负数", subject: "math", grade: "七年级上" }],
    }),
  } as Response);
  vi.mocked(assignSolutionAttribution).mockResolvedValue({
    ok: true,
    attribution: {
      canonical_hash: "abc",
      question_text: CARD.question_text,
      kp_ids: ["math-001"],
      status: "assigned",
      updated_cards: 1,
    },
  });
  render(
    <SolutionRecallDialog
      open
      questionText={CARD.question_text}
      onClose={() => undefined}
      onRetry={() => undefined}
    />,
  );
  expect(await screen.findByText(/尚未关联知识点/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "人工归因" }));
  fireEvent.click(await screen.findByText("正数和负数"));
  await waitFor(() => {
    expect(assignSolutionAttribution).toHaveBeenCalledWith(
      expect.objectContaining({ kp_ids: ["math-001"], question_text: CARD.question_text }),
    );
  });
  expect(await screen.findByRole("link", { name: "正数和负数" })).toBeInTheDocument();
});

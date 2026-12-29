import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import TutorHistoryPage from "@/app/tutor/history/page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

vi.mock("@/lib/session-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/session-api")>();
  return {
    ...actual,
    listSessions: vi.fn(async () => [
      {
        id: "s1",
        session_id: "s1",
        title: "一元二次方程",
        created_at: 1,
        updated_at: 1,
        message_count: 4,
        last_message: "这是助手的完整讲解，不应该出现在列表里。",
        first_message: "帮我看一下这道题：x² - 5x + 6 = 0，\n我的解法是 (x-2)(x-3)=0。",
      },
      {
        id: "s2",
        session_id: "s2",
        title: "计算",
        created_at: 2,
        updated_at: 2,
        message_count: 2,
        last_message: "",
        first_message: "请一步一步讲这道题：" + String.fromCharCode(10) + "读图要求：若题中有图，先用一句话说明。" + String.fromCharCode(10) + "题目：计算：3 + 5 × 2" + String.fromCharCode(10) + "我当时的作答：16",
      },
    ]),
    searchSessions: vi.fn(async () => ({ sessions: [], total: 0, limit: 50, offset: 0 })),
  };
});

it("只完整显示学生发的第一条内容，不显示助手回复", async () => {
  render(<TutorHistoryPage />);

  const first = await screen.findByText(/帮我看一下这道题/);
  expect(first.textContent).toContain("我的解法是 (x-2)(x-3)=0。");
  expect(first).toHaveClass("whitespace-pre-wrap");
  expect(first).not.toHaveClass("line-clamp-2");

  expect(
    screen.queryByText(/助手的完整讲解/),
  ).not.toBeInTheDocument();
});

it("历史列表隐藏解题交接提示词，只显示干净题面", async () => {
  render(<TutorHistoryPage />);

  const cleaned = await screen.findByText(/计算：3 \+ 5 × 2/);
  expect(cleaned.textContent).toContain("我当时的作答：16");
  expect(cleaned.textContent).not.toContain("请一步一步讲这道题");
  expect(cleaned.textContent).not.toContain("读图要求");
});

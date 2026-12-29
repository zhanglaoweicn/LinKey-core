import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import LessonFeedback from "@/components/video-lesson/LessonFeedback";

const submitMock = vi.hoisted(() => vi.fn());

vi.mock("@/components/tutor/TutorProfileProvider", () => ({
  useTutorProfile: () => ({ activeProfile: { id: "kid-a" } }),
}));

vi.mock("@/lib/k12-study-api", () => ({
  submitContentFeedback: submitMock,
}));

beforeEach(() => {
  submitMock.mockReset();
  submitMock.mockResolvedValue({ ok: true, item: { id: "cfb_x" } });
});

it("submits a lesson feedback with target metadata", async () => {
  render(<LessonFeedback turnId="builtin_math-009" title="解一元一次方程" />);
  fireEvent.click(screen.getByRole("button", { name: "没听懂" }));
  fireEvent.change(screen.getByPlaceholderText(/哪一幕/), {
    target: { value: "第 2 幕移项想再看一遍" },
  });
  fireEvent.click(screen.getByRole("button", { name: "提交反馈" }));
  await waitFor(() => expect(submitMock).toHaveBeenCalledTimes(1));
  expect(submitMock).toHaveBeenCalledWith({
    target_type: "video_lesson",
    target_id: "builtin_math-009",
    card_id: "math-009",
    lesson_title: "解一元一次方程",
    category: "unclear",
    message: "第 2 幕移项想再看一遍",
    child_id: "kid-a",
  });
  expect(await screen.findByText(/已收到反馈/)).toBeTruthy();
});

it("shows the backend error when other feedback has no message", async () => {
  submitMock.mockRejectedValue(new Error("选择「其他」时请写一句具体问题"));
  render(<LessonFeedback turnId="builtin_math-009" />);
  fireEvent.click(screen.getByRole("button", { name: "其他" }));
  fireEvent.click(screen.getByRole("button", { name: "提交反馈" }));
  await waitFor(() => expect(submitMock).toHaveBeenCalledTimes(1));
  expect(await screen.findByText(/请写一句具体问题/)).toBeTruthy();
});

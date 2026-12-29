import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import RelatedLessonCard from "@/features/chat/messages/RelatedLessonCard";
import { apiFetch } from "@/shared/api/client";
import { setFeatureFlagsForTests } from "@/hooks/useFeatureFlags";

vi.mock("@/shared/api/client", () => ({
  apiFetch: vi.fn(),
  apiUrl: (path: string) => path,
}));

function response(payload: unknown) {
  return { ok: true, json: async () => payload } as Response;
}

function mockByUrl(handler: (url: string) => unknown) {
  vi.mocked(apiFetch).mockImplementation(async (input) => {
    const url = typeof input === "string" ? input : input.toString();
    return response(handler(url));
  });
}

beforeEach(() => {
  setFeatureFlagsForTests({
    knowledgeMicroLessons: true,
    problemVideoLessonUi: true,
    problemVideoLessonGeneration: true,
  });
});

afterEach(() => {
  setFeatureFlagsForTests(null);
  vi.clearAllMocks();
});

describe("RelatedLessonCard", () => {
  it("shows the exact problem video courseware at the end of an answer", async () => {
    mockByUrl((url) => {
      if (url.includes("/api/homework/video-lessons/question-bank/match")) {
        return {
          hit: true,
          turn_id: "cloud_problem_abc123",
          lesson_id: "problem:abc123",
          title: "解方程 7x + 5 = 40",
          duration_s: 118,
        };
      }
      throw new Error("knowledge endpoint should not be requested after a problem hit");
    });

    render(<RelatedLessonCard question="解方程：7x + 5 = 40，求 x 的值（场景一）。" />);
    const link = await screen.findByRole("link", { name: /视频解题：解方程 7x \+ 5 = 40/ });
    expect(link).toHaveAttribute(
      "href",
      "/tutor/courseware/player?turn=cloud_problem_abc123",
    );
    expect(screen.getByText("同题讲解 · 秒开")).toBeInTheDocument();
    expect(screen.getByText("约 2 分钟")).toBeInTheDocument();
  });

  it("falls back to the related knowledge lesson when no problem video matches", async () => {
    mockByUrl((url) => {
      if (url.includes("/api/homework/video-lessons/question-bank/match")) {
        return { hit: false };
      }
      if (url.includes("/api/knowledge-cards/builtin-lessons/match")) {
        return {
          hit: true,
          turn_id: "builtin_math-009",
          title: "一元一次方程",
          card_id: "math-009",
        };
      }
      return { hit: false };
    });

    render(<RelatedLessonCard question="解方程：4x + 9 = 31，求 x 的值（场景二）。" />);
    const link = await screen.findByRole("link", { name: /相关微课：一元一次方程/ });
    expect(link).toHaveAttribute("href", "/tutor/courseware/player?turn=builtin_math-009");
  });

  it("stays quiet when no existing courseware matches (generation stays on the action row)", async () => {
    mockByUrl((url) => {
      if (url.includes("/api/homework/video-lessons/question-bank/match")) {
        return { hit: false };
      }
      return { hit: false };
    });

    const { container } = render(
      <RelatedLessonCard question="有一道新题还没有任何视频课件（场景三）。" />,
    );
    await waitFor(() => {
      expect(apiFetch).toHaveBeenCalled();
    });
    expect(screen.queryByText("暂无同题视频")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /生成这道题的视频课件/ })).not.toBeInTheDocument();
    expect(container).toBeEmptyDOMElement();
  });

  it("keeps quiet for non-solving turns with no match", async () => {
    mockByUrl(() => ({ hit: false }));
    const { container } = render(
      <RelatedLessonCard question="随便聊聊今天天气怎么样（场景四）。" />,
    );
    await waitFor(() => {
      expect(apiFetch).toHaveBeenCalled();
    });
    expect(container).toBeEmptyDOMElement();
  });
});

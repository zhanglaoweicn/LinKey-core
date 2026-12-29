import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import KbProcessingTimeline from "@/components/knowledge/KbProcessingTimeline";
import {
  cancelKnowledgeBaseIndexing,
  getKnowledgeBaseProcessingTimeline,
} from "@/features/knowledge/api/files";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) => {
      if (key === "processingFile.embedding") return "Indexing";
      if (key === "Unknown") return "Unknown";
      return key.replace(/\{\{(\w+)\}\}/g, (_m, k) => String(options?.[k] ?? ""));
    },
  }),
}));
vi.mock("@/features/knowledge/api/files", () => ({
  getKnowledgeBaseProcessingTimeline: vi.fn(),
  cancelKnowledgeBaseIndexing: vi.fn(),
}));

const getTimeline = vi.mocked(getKnowledgeBaseProcessingTimeline);
const cancelTimeline = vi.mocked(cancelKnowledgeBaseIndexing);

beforeEach(() => vi.clearAllMocks());

const running = {
  state: "running" as const,
  active: true,
  task_id: "task-1",
  progress_percent: 40,
  current_document: "book.pdf",
  message: "Embedding batches: 2/5",
  can_cancel: true,
  cancel_requested: false,
  stages: [
    { id: "save" as const, status: "done" as const, detail: "1 file(s)" },
    { id: "parse" as const, status: "done" as const, detail: "" },
    { id: "index" as const, status: "running" as const, detail: "2/5" },
    { id: "ready" as const, status: "pending" as const, detail: "" },
  ],
  files: [{ name: "book.pdf", status: "embedding" }],
};

describe("student processing timeline", () => {
  it("renders stages, progress, file details and requests cancellation", async () => {
    getTimeline.mockResolvedValue(running);
    cancelTimeline.mockResolvedValue();
    render(<KbProcessingTimeline kbName="kb" />);
    await screen.findByText("Processing materials…");
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "40");
    expect(screen.getByText("3. Build search index")).toBeInTheDocument();
    expect(screen.getAllByText(/book\.pdf/).length).toBeGreaterThan(0);
    expect(screen.getByText("Indexing")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Stop processing/ }));
    await waitFor(() => expect(cancelTimeline).toHaveBeenCalledWith("kb", "task-1"));
    await screen.findByText("Stopping after the current safe step…");
  });

  it("shows failure details and stalled warning honestly", async () => {
    getTimeline.mockResolvedValue({
      ...running,
      state: "failed",
      active: false,
      can_cancel: false,
      error: "bad parse",
      warning: "no_recent_progress",
      stages: [
        { id: "save", status: "done", detail: "" },
        { id: "parse", status: "failed", detail: "" },
        { id: "index", status: "pending", detail: "" },
        { id: "ready", status: "pending", detail: "" },
      ],
      files: [{ name: "book.pdf", status: "failed", reason: "invalid_output" }],
    });
    render(<KbProcessingTimeline kbName="kb" />);
    await screen.findByText("Processing needs attention");
    expect(screen.getByRole("alert")).toHaveTextContent("bad parse");
    expect(screen.getByText(/No progress has been reported/)).toBeInTheDocument();
    expect(screen.getByText(/book\.pdf · invalid_output/)).toBeInTheDocument();
  });

  it("hides itself when there is no work to explain", async () => {
    getTimeline.mockResolvedValue({ state: "idle", active: false, stages: [], files: [] });
    const { container } = render(<KbProcessingTimeline kbName="kb" />);
    await waitFor(() => expect(getTimeline).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});

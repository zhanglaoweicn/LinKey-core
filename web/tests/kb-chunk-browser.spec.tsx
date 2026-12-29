import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import KbChunkBrowser from "@/components/knowledge/KbChunkBrowser";
import { listKnowledgeBaseChunks } from "@/features/knowledge/api/files";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string, options?: Record<string, unknown>) => key.replace(/\{\{(\w+)\}\}/g, (_m, k) => String(options?.[k] ?? "")) }) }));
vi.mock("@/features/knowledge/api/files", () => ({ listKnowledgeBaseChunks: vi.fn() }));

const list = vi.mocked(listKnowledgeBaseChunks);
beforeEach(() => vi.clearAllMocks());

describe("read-only indexed chunk browser", () => {
  it("lists chunks, shows page and char metadata, and pages through results", async () => {
    list.mockResolvedValue({
      available: true,
      provider: "llamaindex",
      index_version: "version-2",
      total: 45,
      offset: 0,
      limit: 20,
      chunks: [{
        id: "node-1",
        sequence: 1,
        content: "光合作用发生在叶绿体。",
        char_count: 12,
        source_path: "notes.md",
        page: 3,
        metadata: { page: 3 },
      }],
    });
    render(<KbChunkBrowser kbName="kb" sourcePath="notes.md" revision={0} onBack={() => {}} />);
    await screen.findByText("光合作用发生在叶绿体。");
    expect(screen.getByText("Chunk 1")).toBeInTheDocument();
    expect(screen.getByText("Page 3")).toBeInTheDocument();
    expect(screen.getByText("12 chars")).toBeInTheDocument();
    expect(screen.getByText("1–1 / 45")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    await waitFor(() => expect(list).toHaveBeenLastCalledWith("kb", "notes.md", expect.objectContaining({ offset: 20 })));
  });

  it("submits a chunk search and resets pagination", async () => {
    list.mockResolvedValue({ available: true, total: 0, offset: 0, limit: 20, chunks: [] });
    render(<KbChunkBrowser kbName="kb" sourcePath="notes.md" revision={0} onBack={() => {}} />);
    await screen.findByText("No indexed chunks were found for this file.");
    fireEvent.change(screen.getByPlaceholderText("Search within this file's chunks"), { target: { value: "叶绿体" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() => expect(list).toHaveBeenLastCalledWith("kb", "notes.md", expect.objectContaining({ query: "叶绿体", offset: 0 })));
    await screen.findByText("No chunks match this search.");
  });

  it("shows honest unavailable and error states", async () => {
    list.mockResolvedValueOnce({ available: false, reason: "external_provider", total: 0, offset: 0, limit: 20, chunks: [] });
    const view = render(<KbChunkBrowser kbName="kb" sourcePath="notes.md" revision={0} onBack={() => {}} />);
    await screen.findByText("This knowledge base is managed by an external engine; its chunks cannot be inspected locally.");
    list.mockRejectedValueOnce(new Error("network down"));
    view.rerender(<KbChunkBrowser kbName="kb" sourcePath="notes.md" revision={1} onBack={() => {}} />);
    await screen.findByText("network down");
  });
});

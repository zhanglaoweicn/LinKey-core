import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { LlamaIndexForm } from "@/features/knowledge/components/engines/EngineDetail";

const fixture = vi.hoisted(() => {
  const baseConfig = {
    version: 1,
    retrieval_profile: "hybrid",
    top_k: 5,
    vector_top_k_multiplier: 4,
    bm25_top_k_multiplier: 4,
    reranker_model: "",
    rerank_top_k: 10,
    vector_index_type: "flat",
    hnsw_m: 16,
    hnsw_ef_construction: 64,
    hnsw_ef_search: 32,
    chunk_size: 512,
    chunk_overlap: 80,
    mmr_lambda: 0,
    expand_short_chunks: false,
    image_description_concurrency: 2,
    image_description_timeout_seconds: 60,
  };
  return {
    preview: vi.fn(),
    save: vi.fn(),
    baseConfig,
  };
});

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) =>
      key.replace(/\{\{(\w+)\}\}/g, (_m, name) =>
        String(options?.[name] ?? ""),
      ),
  }),
}));
vi.mock("@/hooks/useAuthStatus", () => ({
  useAuthStatus: () => ({
    statusAvailable: true,
    enabled: false,
    isAdmin: true,
    loading: false,
  }),
}));
vi.mock("@/hooks/useLLMOptions", () => ({
  useLLMOptions: () => ({
    loading: false,
    error: false,
    activeDefault: null,
    options: [],
  }),
}));
vi.mock("@/features/knowledge/api/engines", async (original) => ({
  ...(await original<typeof import("@/features/knowledge/api/engines")>()),
  getLlamaIndexConfig: async () => ({ ...fixture.baseConfig }),
  previewLlamaIndexChunks: fixture.preview,
  updateLlamaIndexConfig: async (payload: Record<string, unknown>) => {
    fixture.save(payload);
    return { ...fixture.baseConfig, ...payload };
  },
}));

beforeEach(() => vi.clearAllMocks());

it("previews chunks with the current chunk geometry without saving", async () => {
  fixture.preview.mockResolvedValue({
    chunk_size: 512,
    chunk_overlap: 80,
    stats: {
      count: 2,
      avg_chars: 6.5,
      min_chars: 5,
      max_chars: 8,
      truncated_to: 0,
    },
    chunks: [
      { index: 1, content: "第一段内容", char_count: 5 },
      { index: 2, content: "第二段内容", char_count: 8 },
    ],
  });
  render(<LlamaIndexForm onChanged={vi.fn()} onError={vi.fn()} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Preview chunking" }),
  );
  const sample = screen.getByLabelText("Sample text for chunk preview");
  fireEvent.change(sample, { target: { value: "第一段内容\n第二段内容" } });
  fireEvent.click(screen.getByRole("button", { name: "Preview" }));

  await waitFor(() =>
    expect(fixture.preview).toHaveBeenCalledWith({
      text: "第一段内容\n第二段内容",
      chunk_size: 512,
      chunk_overlap: 80,
    }),
  );
  await screen.findByText("第一段内容");
  expect(screen.getByText("2 chunks")).toBeInTheDocument();
  expect(screen.getByText("#2")).toBeInTheDocument();
});

it("reports preview errors without changing the saved form", async () => {
  fixture.preview.mockRejectedValue(new Error("splitter unavailable"));
  const onError = vi.fn();
  render(<LlamaIndexForm onChanged={vi.fn()} onError={onError} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Preview chunking" }),
  );
  fireEvent.change(screen.getByLabelText("Sample text for chunk preview"), {
    target: { value: "some text" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Preview" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "splitter unavailable",
  );
  expect(onError).not.toHaveBeenCalled();
});


it("saves the MMR diversity setting through the existing form flow", async () => {
  render(<LlamaIndexForm onChanged={vi.fn()} onError={vi.fn()} />);
  const slider = await screen.findByLabelText("MMR diversity");
  fireEvent.change(slider, { target: { value: "0.5" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(fixture.save).toHaveBeenCalledOnce());
  expect(fixture.save.mock.calls[0][0]).toMatchObject({ mmr_lambda: 0.5 });
});


it("saves the opt-in short-chunk neighbor expansion setting", async () => {
  render(<LlamaIndexForm onChanged={vi.fn()} onError={vi.fn()} />);
  const toggle = await screen.findByRole("checkbox", {
    name: /Expand short chunks/,
  });
  expect(toggle).not.toBeChecked();
  fireEvent.click(toggle);
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(fixture.save).toHaveBeenCalledOnce());
  expect(fixture.save.mock.calls[0][0]).toMatchObject({
    expand_short_chunks: true,
  });
});

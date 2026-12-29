import { citationPdf } from "@/lib/chat-citation-pdf";
import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import RagSourceStrip from "@/features/chat/messages/RagSourceStrip";
import type { StreamEvent } from "@/features/chat/model/protocol";

function sourcesEvent(sources: unknown[]): StreamEvent {
  return { timestamp: 1, content: "", type: "sources", source: "chat", stage: "", metadata: { sources } };
}

it("merges pages for one document and links PDF pages to the original file", () => {
  const base = {
    type: "rag",
    kb_name: "教材库",
    title: "book.pdf",
    source: "C:/data/raw/book.pdf",
    material_type: "textbook",
  };
  render(
    <RagSourceStrip
      events={[
        sourcesEvent([
          { ...base, page: "2", chunk_id: "a" },
          { ...base, page: 5, chunk_id: "b" },
        ]),
      ]}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: /本次参考了/ }));
  expect(screen.getByText("book.pdf")).toBeInTheDocument();
  expect(screen.getAllByText("第 2 页")).toHaveLength(1);
  expect(screen.getAllByText("第 5 页")).toHaveLength(1);
  const pageLink = screen.getByRole("link", { name: "第 2 页" });
  expect(pageLink.getAttribute("href")).toContain("/viewer?url=");
  const href = decodeURIComponent(pageLink.getAttribute("href") || "");
  expect(href).toContain("#page=2");
  expect(href).toContain("/files/book.pdf");
});

it("keeps page labels visible without a PDF link for other source types", () => {
  const base = {
    type: "rag",
    kb_name: "教材库",
    title: "notes.docx",
    source: "C:/data/raw/notes.docx",
    page: "7",
  };
  render(<RagSourceStrip events={[sourcesEvent([base])]} />);
  fireEvent.click(screen.getByRole("button", { name: /本次参考了/ }));
  expect(screen.getByText("第 7 页")).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "第 7 页" })).toBeNull();
  expect(screen.getByRole("link", { name: "notes.docx" }).getAttribute("href")).toContain(
    "file-preview-text",
  );
});

it("opens nested textbook and lesson references with validated page and digest", () => {
  const row = { type: "rag", kb_name: "教材", document_key: "数学/第一章.pdf", source_digest: "abc" };
  render(<RagSourceStrip events={[
    sourcesEvent([{ ...row, source_id: "K1", page_index: 3, page_label: "iv" }]),
    { ...sourcesEvent([]), type: "result", source: "video_lesson",
      metadata: { citations: [{ ...row, source_id: "M1", locator: "8" }] } },
  ]} />);
  fireEvent.click(screen.getByRole("button", { name: /本次参考了/ }));
  for (const [id, page] of [["K1", "4"], ["M1", "8"]]) {
    expect(screen.getByText("[" + id + "]")).toBeInTheDocument();
    const href = screen.getByText("第 " + page + " 页").getAttribute("href")!;
    const pdf = citationPdf(href, "https://local.test", "active")!;
    expect(pdf.filename).toBe("第一章.pdf");
    expect(decodeURIComponent(pdf.url)).toContain("/数学/第一章.pdf?citation_digest=abc&citation_child=active#page=" + page);
  }
});

it("only recognizes managed same-origin PDFs and preserves workspace and fragment", () => {
  const origin = "https://local.test";
  const path = "/api/knowledge-bases/books/files/book.pdf?dt_workspace=school#page=12";
  expect(citationPdf(origin + path, origin)?.url).toBe(path);
  expect(citationPdf(path, origin)?.url).toBe(path);
  for (const url of ["https://other.test" + path, "//other.test" + path,
    "/viewer?url=https://other.test" + path, path.replace("book.pdf", "bad.html"),
    path.replace("book.pdf", "%2Fsecret.pdf"), path.replace("book.pdf", "%ZZ.pdf")]) {
    expect(citationPdf(url, origin)).toBeUndefined();
  }
});

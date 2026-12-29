import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  listWritingDocuments: vi.fn(),
  getWritingDocument: vi.fn(),
  createWritingDocument: vi.fn(),
  saveWritingDocument: vi.fn(),
  deleteWritingDocument: vi.fn(),
  editWritingText: vi.fn(),
  importWritingDocument: vi.fn(),
}));
vi.mock("@/lib/tutor-study-api", () => api);

const voice = vi.hoisted(() => ({
  onTranscript: null as null | ((text: string) => void),
  callbacks: [] as Array<(text: string) => void>,
}));
vi.mock("@/hooks/useVoiceRecorder", () => ({
  useVoiceRecorder: (onTranscript: (text: string) => void) => {
    // The page and its compact input-assist buttons each own a recorder. Keep
    // every callback so a test can deliver a transcript as the real hook would.
    voice.callbacks.push(onTranscript);
    voice.onTranscript = (text: string) => {
      for (const callback of voice.callbacks) callback(text);
    };
    return {
      state: "idle",
      error: null,
      levelsRef: { current: [] },
      toggle: vi.fn(),
      start: vi.fn(),
      stop: vi.fn(),
      cancel: vi.fn(),
      browserSttAvailable: true,
      startBrowserFallback: vi.fn(),
    };
  },
}));
vi.mock("@/lib/stt-readiness", () => ({ useSttReadiness: () => true }));
vi.mock("@/components/tutor/TutorProfileProvider", () => ({
  useTutorProfile: () => ({ activeProfile: { id: "kid1", name: "小明" } }),
}));
vi.mock("@/components/tutor/TutorSpeakButton", () => ({ default: () => null }));
vi.mock("@/components/camera/WritingCameraDialog", () => ({
  default: ({
    open,
    onRecognized,
  }: {
    open: boolean;
    onRecognized: (text: string) => void;
  }) =>
    open ? (
      <button type="button" onClick={() => onRecognized("照片识别出的文字")}>
        stub-photo-recognize
      </button>
    ) : null,
}));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

import { setFeatureFlagsForTests } from "@/hooks/useFeatureFlags";
import TutorWritingPage from "@/app/tutor/writing/page";

const baseDoc = {
  id: "doc1",
  title: "我的作文",
  content: "原来的内容",
  created_at: 1,
  updated_at: 2,
  revision: 1,
};

beforeEach(() => {
  setFeatureFlagsForTests({ tutorWriting: true });
  voice.onTranscript = null;
  voice.callbacks = [];
  api.listWritingDocuments.mockResolvedValue({ ok: true, documents: [{ id: baseDoc.id, title: baseDoc.title, preview: "摘要" }] });
  api.getWritingDocument.mockResolvedValue({ ok: true, document: baseDoc });
  api.createWritingDocument.mockResolvedValue({
    ok: true,
    document: { ...baseDoc, id: "doc-new", title: "新文档", content: "", revision: 0 },
  });
  api.saveWritingDocument.mockImplementation(async (_id: string, payload: { title?: string; content?: string }) => ({
    ok: true,
    document: { ...baseDoc, ...payload, revision: 2 },
  }));
  api.deleteWritingDocument.mockResolvedValue({ ok: true });
  api.editWritingText.mockResolvedValue({ ok: true, action: "proofread", text: "批改后的文字" });
  api.importWritingDocument.mockResolvedValue({
    ok: true,
    document: { ...baseDoc, id: "doc-import", title: "导入作文", content: "导入的正文", revision: 0 },
  });
});

afterEach(() => {
  cleanup();
  setFeatureFlagsForTests(null);
});

describe("TutorWritingPage input methods", () => {
  it("renders typing editor plus voice, photo and import entries", async () => {
    render(<TutorWritingPage />);
    await waitFor(() => expect(screen.getByDisplayValue("原来的内容")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "语音输入" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "拍照输入" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "导入文档" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "拍摄标题" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "拍摄要求" })).toBeInTheDocument();
  });

  it("inserts voice transcript and photo-recognized text into the editor", async () => {
    render(<TutorWritingPage />);
    const textarea = await screen.findByDisplayValue("原来的内容");
    expect(voice.onTranscript).toBeTypeOf("function");

    act(() => {
      voice.onTranscript?.("语音转写内容");
    });
    await waitFor(() => expect((textarea as HTMLTextAreaElement).value).toContain("语音转写内容"));

    fireEvent.click(screen.getByRole("button", { name: "拍照输入" }));
    fireEvent.click(await screen.findByRole("button", { name: "stub-photo-recognize" }));
    await waitFor(() => expect((textarea as HTMLTextAreaElement).value).toContain("照片识别出的文字"));
  });

  it("imports a document and selects it; proofread result can be applied and saved", async () => {
    const { container } = render(<TutorWritingPage />);
    await screen.findByDisplayValue("原来的内容");
    const fileInput = container.querySelector('input[type="file"][multiple]') as HTMLInputElement;
    expect(fileInput).toBeTruthy();
    const file = new File(["导入的正文"], "导入作文.txt", { type: "text/plain" });
    fireEvent.change(fileInput, { target: { files: [file] } });

    const importedArea = await screen.findByDisplayValue("导入的正文");
    expect(api.importWritingDocument).toHaveBeenCalledTimes(1);
    expect(screen.getByDisplayValue("导入作文")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /批改作文/ }));
    expect(await screen.findByText("批改后的文字")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /应用到编辑器/ }));
    await waitFor(() => expect((importedArea as HTMLTextAreaElement).value).toBe("批改后的文字"));

    fireEvent.click(screen.getByRole("button", { name: /保存/ }));
    await waitFor(() =>
      expect(api.saveWritingDocument).toHaveBeenCalledWith(
        "doc-import",
        expect.objectContaining({ content: "批改后的文字" }),
      ),
    );
  });
});

it("never opens a list preview as an editable document when the body cannot load", async () => {
  api.getWritingDocument.mockRejectedValueOnce(new Error("offline"));
  render(<TutorWritingPage />);
  await screen.findByText("正文暂时打不开，请刷新重试。");
  expect(api.getWritingDocument).toHaveBeenCalledWith(baseDoc.id, "kid1");
  expect(screen.queryByText("保存")).toBeNull();
  expect(api.saveWritingDocument).not.toHaveBeenCalled();
});

it("locks the old editor until a newly requested document is ready", async () => {
  let release!: (value: unknown) => void;
  api.createWritingDocument.mockReturnValueOnce(new Promise(resolve => { release = resolve; }));
  render(<TutorWritingPage />);
  const editor = await screen.findByDisplayValue("原来的内容");
  fireEvent.click(screen.getByRole("button", {name:"新建文档"}));
  expect(editor).toBeDisabled();
  expect(screen.getByPlaceholderText("标题")).toBeDisabled();
  expect(screen.getByRole("button", {name:"保存"})).toBeDisabled();
  await act(async () => release({ok:true,document:{...baseDoc,id:"new",title:"第二篇",content:""}}));
  expect(await screen.findByDisplayValue("第二篇")).toBeEnabled();
  expect(editor).toHaveValue("");
});

import { createRef, type ComponentProps } from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { MessageSquare } from "lucide-react";

import ChatComposer from "@/components/chat/home/ChatComposer";
import { locateSolvedConversation, lookupSolutionCard } from "@/lib/homework-api";
import {
  consumePendingConversationTarget,
  consumeSkipSolutionLocate,
  markNextSendSkipsSolutionLocate,
  setPendingConversationTarget,
} from "@/lib/solution-locate";
import { scrollToChatMessage } from "@/lib/chat-outline";

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    back: vi.fn(),
    prefetch: vi.fn(),
  }),
  usePathname: () => "/tutor/chat",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

vi.mock("@/lib/workspace-drafts", () => ({
  currentWorkspaceDraftLocation: () => ({ workspaceId: "", pathname: "/tutor/chat" }),
  readWorkspaceDraft: async () => null,
  saveWorkspaceDraft: async () => undefined,
}));

vi.mock("@/lib/homework-api", () => ({
  locateSolvedConversation: vi.fn(),
  lookupSolutionCard: vi.fn(),
}));

const QUESTION = "解方程 2x + 3 = 7";

beforeEach(() => {
  window.localStorage.setItem("linkey.answer-mode", "fast");
  window.sessionStorage.clear();
  vi.clearAllMocks();
  vi.mocked(lookupSolutionCard).mockResolvedValue({ ok: true, card: null });
});

afterEach(cleanup);

function composer(overrides: Partial<ComponentProps<typeof ChatComposer>> = {}) {
  const onSend = vi.fn();
  const onLocateSolvedQuestion = vi.fn();
  const onRequestConfigConfirm = vi.fn();
  const noop = () => undefined;
  const props: ComponentProps<typeof ChatComposer> = {
    composerRef: createRef(),
    capMenuRef: createRef(),
    capBtnRef: createRef(),
    spaceMenuRef: createRef(),
    spaceBtnRef: createRef(),
    dragCounter: { current: 0 },
    dragging: false,
    capMenuOpen: false,
    spaceMenuOpen: false,
    hasMessages: true,
    attachments: [],
    attachmentError: null,
    activeCap: {
      value: "",
      label: "Chat",
      description: "Chat",
      icon: MessageSquare,
      allowedTools: [],
    },
    knowledgeBases: [],
    selectedNotebookRecords: [],
    selectedBookReferences: [],
    selectedHistorySessions: [],
    selectedAgentSessions: [],
    selectedQuestionEntries: [],
    notebookReferenceGroups: [],
    selectedPersona: null,
    selectedMemoryFiles: [],
    selectedKnowledgeBases: [],
    isStreaming: false,
    isVisualizeMode: false,
    capabilityNeedsConfirm: false,
    capabilityConfigConfirmed: false,
    onRequestConfigConfirm,
    capabilities: [],
    onSetCapMenuOpen: noop,
    onSetSpaceMenuOpen: noop,
    onToggleKB: noop,
    onSelectNotebookPicker: noop,
    onSelectBookPicker: noop,
    onSelectHistoryPicker: noop,
    onSelectAgentsPicker: noop,
    onSelectQuestionBankPicker: noop,
    onSelectPersonaPicker: noop,
    onSelectMemoryPicker: noop,
    onClearPersona: noop,
    onToggleMemoryFile: noop,
    onSend,
    onLocateSolvedQuestion,
    onRemoveAttachment: noop,
    onRemoveHistory: noop,
    onRemoveAgent: noop,
    onRemoveBookReference: noop,
    onRemoveNotebook: noop,
    onRemoveQuestion: noop,
    onDragEnter: noop,
    onDragLeave: noop,
    onDragOver: noop,
    onDrop: noop,
    onPaste: noop,
    onAddFiles: noop,
    onSelectCapability: noop,
    onCancelStreaming: noop,
    tutorMode: true,
    ...overrides,
  };
  render(<ChatComposer {...props} />);
  const input = screen.getByRole("textbox");
  fireEvent.change(input, { target: { value: QUESTION } });
  return { input, onSend, onLocateSolvedQuestion, onRequestConfigConfirm };
}

it("jumps to the previous conversation instead of solving the same question again", async () => {
  vi.mocked(locateSolvedConversation).mockResolvedValue({
    ok: true,
    found: true,
    session_id: "s-old",
    session_available: true,
    message_id: "42",
    match: "exact",
  });
  const { input, onSend, onLocateSolvedQuestion } = composer();

  fireEvent.keyDown(input, { key: "Enter" });

  await waitFor(() => {
    expect(onLocateSolvedQuestion).toHaveBeenCalledWith({ sessionId: "s-old", messageId: "42" });
  });
  expect(locateSolvedConversation).toHaveBeenCalledWith(
    expect.objectContaining({ question_text: QUESTION }),
  );
  expect(onSend).not.toHaveBeenCalled();
  expect(input).toHaveValue("");
});

it("keeps the normal solve flow when the question was not solved before", async () => {
  vi.mocked(locateSolvedConversation).mockResolvedValue({ ok: true, found: false });
  const { input, onSend, onLocateSolvedQuestion } = composer();

  fireEvent.keyDown(input, { key: "Enter" });

  await waitFor(() => expect(onSend).toHaveBeenCalledWith(QUESTION));
  expect(onLocateSolvedQuestion).not.toHaveBeenCalled();
  expect(input).toHaveValue("");
});

it("falls back to the recall dialog when the original conversation is gone", async () => {
  vi.mocked(locateSolvedConversation).mockResolvedValue({
    ok: true,
    found: true,
    session_id: "s-gone",
    session_available: false,
    message_id: "9",
    match: "exact",
  });
  const { input, onSend, onLocateSolvedQuestion } = composer();

  fireEvent.keyDown(input, { key: "Enter" });

  await waitFor(() => expect(screen.getByRole("dialog", { name: "上次讲解" })).toBeTruthy());
  expect(onSend).not.toHaveBeenCalled();
  expect(onLocateSolvedQuestion).not.toHaveBeenCalled();
});

it("still sends when the lookup call fails", async () => {
  vi.mocked(locateSolvedConversation).mockRejectedValue(new Error("offline"));
  const { input, onSend } = composer();

  fireEvent.keyDown(input, { key: "Enter" });

  await waitFor(() => expect(onSend).toHaveBeenCalledWith(QUESTION));
});

it("does not pre-check attached images or non-tutor composers", async () => {
  vi.mocked(locateSolvedConversation).mockResolvedValue({
    ok: true,
    found: true,
    session_id: "s-old",
    session_available: true,
    message_id: "42",
  });
  const { input, onSend } = composer({ tutorMode: false });

  fireEvent.keyDown(input, { key: "Enter" });
  expect(locateSolvedConversation).not.toHaveBeenCalled();
  expect(onSend).toHaveBeenCalledWith(QUESTION);
});

it("honors an explicit re-solve skip marker for the matching text", async () => {
  markNextSendSkipsSolutionLocate(QUESTION);
  expect(consumeSkipSolutionLocate("a different question")).toBe(false);
  expect(consumeSkipSolutionLocate(QUESTION)).toBe(true);
  expect(consumeSkipSolutionLocate(QUESTION)).toBe(false);
});

it("stores a pending conversation target for the named session only", () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-22T12:00:00Z"));
  try {
    setPendingConversationTarget({ sessionId: "s-2", messageId: 77 });
    expect(consumePendingConversationTarget("s-1")).toBeNull();
    const hit = consumePendingConversationTarget("s-2");
    expect(hit).toMatchObject({ sessionId: "s-2", messageId: 77 });
    expect(consumePendingConversationTarget("s-2")).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

it("scrolls to a message id and flashes the bubble", async () => {
  const container = document.createElement("div");
  const target = document.createElement("div");
  target.setAttribute("data-chat-message-id", "42");
  const bubble = document.createElement("div");
  bubble.setAttribute("data-turn-bubble", "true");
  target.appendChild(bubble);
  container.appendChild(target);
  container.scrollTo = vi.fn();
  container.getBoundingClientRect = () => ({ top: 0 }) as DOMRect;
  target.getBoundingClientRect = () => ({ top: 120 }) as DOMRect;
  Object.defineProperty(container, "scrollTop", { value: 10, writable: true });

  expect(scrollToChatMessage(container, "42", { flash: true })).toBe(true);
  expect(container.scrollTo).toHaveBeenCalledWith({ top: 74, behavior: "smooth" });
  expect(bubble.classList.contains("turn-flash")).toBe(true);
  expect(scrollToChatMessage(container, "missing")).toBe(false);
});

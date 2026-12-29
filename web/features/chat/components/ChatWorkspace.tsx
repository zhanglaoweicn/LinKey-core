"use client";

import {warmTeachingRenderer} from "@/lib/teaching-renderer";
import { COMMAND_CONFIRMATION_FAILED } from "@/features/chat/transport/command-delivery";

import { ResourceReuseContext, useResourceReusePolicy } from "@/components/chat/home/ResourceReuse";
import { retainedKnowledgeBases } from "@/lib/resource-reuse";
import {guardFollowups} from "@/lib/guard-followups";
import {useTeachingSession} from "./useTeachingSession";
import {buildVisiblePath} from "@/lib/message-branches";
import {useFeatureFlags} from "@/hooks/useFeatureFlags";
import { imageFollowup, questionRecord } from "@/lib/question-record";
import { visibleQuestionText, withoutGuidedPrompt } from "@/lib/visible-user-content";
import { knowledgeBaseRef } from "@/lib/knowledge-helpers";
import {readLessonImage} from "@/lib/lesson-attachment";
import { activeWorkspaceId, navigateTask, scopedUrl } from "@/lib/workspace-scope";
import { watchingRoute } from "@/lib/learning-routes";
import {matchesSolveOwner,mainSendButton} from "@/lib/solve-delivery";
import { takeNoteQuestion } from "@/lib/note-question";
import {takeLesson} from "@/lib/lesson-bridge";
import { citationPdf } from "@/lib/chat-citation-pdf";
import { getActiveChildId } from "@/lib/tutor-profile-api";

import { useChatWorkspaces } from "@/hooks/useChatWorkspaces";
import { useComposerResources } from "@/hooks/useComposerResources";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import dynamic from "next/dynamic";
import {
  type KeyboardEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useChatRouteSession } from "@/features/chat/controllers/useChatRouteSession";
import { waitForReplyLanguageSave } from "@/features/chat/controllers/reply-language-save";

import {
  AlertCircle,
  NotebookPen,
  PenLine,
  RotateCcw,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import type { SelectedRecord } from "@/lib/notebook-selection-types";
import type { SelectedHistorySession } from "@/components/chat/HistorySessionPicker";
import type { SelectedQuestionEntry } from "@/components/chat/QuestionBankPicker";
import ChatComposer from "@/components/chat/home/ChatComposer";
import { ChatMessageList } from "@/features/chat/messages";
import { TurnNavigator } from "@/components/chat/home/TurnNavigator";
import SessionLoadingView from "@/components/chat/home/SessionLoadingView";
import {
  SESSION_LOAD_TIMEOUT_MS,
  shouldSurfaceLoadFailure,
} from "@/lib/session-load";
import { PageCustomizeButton } from "@/components/customization/PageCustomizeButton";
import StarterSuggestions from "@/components/chat/home/StarterSuggestions";
import StudentDashboard from "@/components/chat/home/StudentDashboard";
// Imported eagerly so the drawer shell is always mounted off-screen —
// clicking a chip becomes a single CSS class flip, no chunk fetch + double
// render. The heavy renderers inside still load lazily.
import FilePreviewDrawer from "@/components/chat/preview/FilePreviewDrawer";
import { buildSessionActivity } from "@/lib/session-activity";
import Tooltip from "@/shared/ui/Tooltip";
import SessionViewerPanel, {
  type SessionViewerPanelHandle,
} from "@/components/chat/home/LazySessionViewerPanel";
import {
  QuizFollowupProvider,
  useQuizFollowupController,
} from "@/context/QuizFollowupContext";
import {
  GeogebraTabProvider,
  useGeogebraTabOpener,
} from "@/context/GeogebraTabContext";
import { Archive, PanelRight } from "lucide-react";
import ChatSessionMenu from "@/features/chat/components/ChatSessionMenu";
import HeaderActionButton from "@/features/chat/components/HeaderActionButton";
import { ChatLocation } from "@/features/chat/components/ChatLocation";
import { CrumbRename } from "@/components/layout/LocationCrumbs";
import { PageBarSlot, usePageBarOffers } from "@/components/layout/PageChrome";
import { useSessionOrganization } from "@/hooks/useSessionOrganization";
import { SHORTCUTS, matchesShortcut } from "@/lib/shortcuts";
import { sessionRoute } from "@/lib/mastery-session";
import {
  useChatStateAdapter,
  type MessageAttachment,
  type MessageRequestSnapshot,
} from "@/features/chat/ChatStateAdapter";
import { useAppShell } from "@/context/AppShellContext";

import type { FilePreviewSource } from "@/components/chat/preview/previewerFor";
import type { LLMSelection, StreamEvent } from "@/features/chat/model/protocol";
import { selectAttachmentProcessing } from "@/features/chat/selectors/attachment-processing";
import {
  extractBase64FromDataUrl,
  readFileAsDataUrl,
} from "@/lib/file-attachments";
import {
  fileToPendingAttachment,
  selectAttachmentFiles,
  toOutgoingAttachment,
  type PendingAttachment,
} from "@/features/chat/controllers/pending-attachments";
import { readChatLaunchIntent } from "@/lib/chat-launch-intent";
import { useAttachmentLimits } from "@/lib/attachment-limits";
import { classifyFile } from "@/lib/doc-attachments";
import { normalizeImageFile } from "@/lib/camera";
import PastedImageSolveDialog from "@/components/chat/home/PastedImageSolveDialog";
import {
  hasPendingAskUser,
  hasPendingUserCard,
  REPLY_SENT_AS_NEW_MESSAGE,
} from "@/lib/ask-user-state";
import { notify } from "@/lib/notifications";
import { buildSolvePrompt, consumeSolveNotice } from "@/lib/solve-modes";
import { copyText } from "@/lib/clipboard";
import { useChatAutoScroll } from "@/hooks/useChatAutoScroll";
import { useContextBudget } from "@/hooks/useContextBudget";
import { useMeasuredHeight } from "@/hooks/useMeasuredHeight";
import { useSessionThreads } from "@/hooks/useSessionThreads";
import { useSetupSync } from "@/hooks/useSetupSync";
import {
  clearPendingSolve,
  consumePendingPrompt,
  consumePendingPromptPayload,
  dataUrlToBlob,
  getActivePaper,
  peekPendingPromptCapability,
  peekPendingSolve,
  setPendingSolve,
} from "@/lib/pending-prompt";
import { markSessionProblemSolved, type HomeworkProblem } from "@/lib/homework-api";
import {
  consumePendingConversationTarget,
  markNextSendSkipsSolutionLocate,
  setPendingConversationTarget,
} from "@/lib/solution-locate";
import { loadPasteRead } from "@/lib/paste-read-cache";
import { markPaperProblemSolved } from "@/lib/pending-prompt";
import {
  askQuestionPending,
  clearAskQuestionPending,
  ASK_QUESTION_EVENT,
  problemKey,
  startHintMode,
  stopHintMode,
} from "@/lib/ask-question";
import {
  deleteSession,
  fetchSessionAskHint,
  updateSessionOrganization,
  type SessionDetail,
  type SessionSummary,
} from "@/lib/session-api";
import {
  DEFAULT_QUIZ_CONFIG,
  buildQuizWSConfig,
  type DeepQuestionFormConfig,
} from "@/lib/quiz-types";
import {
  DEFAULT_VISUALIZE_CONFIG,
  buildVisualizeWSConfig,
  readVisualizePreference,
  writeVisualizePreference,
  type VisualizeFormConfig,
} from "@/lib/visualize-types";
import {
  buildResearchWSConfig,
  createEmptyResearchConfig,
  validateResearchConfig,
  type DeepResearchFormConfig,
  type OutlineItem,
} from "@/lib/research-types";
import { listKnowledgeBases } from "@/features/knowledge/api/catalog";
import { getSubagentSettings } from "@/lib/subagents-api";
import {
  getEnabledOptionalTools,
  invalidateEnabledOptionalToolsCache,
} from "@/lib/tools-settings";
import {
  ALL_TOOLS,
  getChatCapability,
  type ToolName,
} from "@/features/capabilities/presentation";
import { useCapabilityCatalog } from "@/features/capabilities/useCapabilityCatalog";
import { browserStorage } from "@/shared/storage";
import { downloadChatMarkdown } from "@/lib/chat-export";
import { buildChatOutline, scrollToChatMessage, scrollToChatTurn } from "@/lib/chat-outline";
import { buildConversationNotebookSave } from "@/lib/conversation-notebook-save";
import { isPlaceholderSessionTitle, mathToPlainTitle } from "@/lib/session-title";
import { sameLLMSelection, type LLMOption } from "@/lib/llm-options";
import type { SpaceMemoryFile } from "@/lib/space-items";
import {
  selectedBooksToPayload,
  type SelectedBookReference,
} from "@/lib/book-references";
import {
  selectedReadingsToPayload,
  type SelectedReadingReference,
} from "@/lib/reading-references";
import { normalizeSelectedText, textFromDomSelection } from "@/lib/selection-text";
import {
  isQuoteAttachment,
  quoteAttachment,
  quoteText,
  type QuotePendingAttachment,
} from "@/lib/quote-attachments";
import type { SideChatResponder } from "@/lib/side-chat";
import QueuedMessages from "@/features/chat/components/QueuedMessages";
import SelectionActions, {
  type SelectionAnchor,
} from "@/features/chat/components/SelectionActions";
import { shouldReturnToChatAfterResearch } from "@/lib/deep-research-report";

const NotebookRecordPicker = dynamic(
  () => import("@/components/notebook/NotebookRecordPicker"),
  {
    ssr: false,
  },
);
const HistorySessionPicker = dynamic(
  () => import("@/components/chat/HistorySessionPicker"),
  {
    ssr: false,
  },
);
const MyAgentsPicker = dynamic(
  () => import("@/components/chat/MyAgentsPicker"),
  {
    ssr: false,
  },
);
const QuestionBankPicker = dynamic(
  () => import("@/components/chat/QuestionBankPicker"),
  {
    ssr: false,
  },
);
const MemoryPicker = dynamic(() => import("@/components/chat/MemoryPicker"), {
  ssr: false,
});
const BookReferencePicker = dynamic(
  () => import("@/components/chat/BookReferencePicker"),
  {
    ssr: false,
  },
);
const ReadingReferencePicker = dynamic(
  () => import("@/components/chat/ReadingReferencePicker"),
  {
    ssr: false,
  },
);
const SaveToNotebookModal = dynamic(
  () => import("@/components/notebook/SaveToNotebookModal"),
  {
    ssr: false,
  },
);
// Activity-panel config card hosts the capability-specific form (Quiz /
// Animator / Visualize / Research). Lazy-loaded so capabilities that
// don't need a form (Chat / Solve) don't ship the form JS.
const CapabilityConfigCard = dynamic(
  () => import("@/components/chat/home/CapabilityConfigCard"),
  {
    ssr: false,
  },
);
const QuizConfigPanel = dynamic(
  () => import("@/components/quiz/QuizConfigPanel"),
  { ssr: false },
);
const VisualizeConfigPanel = dynamic(
  () => import("@/components/visualize/VisualizeConfigPanel"),
  {
    ssr: false,
  },
);
const ResearchConfigPanel = dynamic(
  () => import("@/components/research/ResearchConfigPanel"),
  {
    ssr: false,
  },
);

/* ------------------------------------------------------------------ */
/*  Type & data definitions                                           */
/* ------------------------------------------------------------------ */

interface KnowledgeBase {
  name: string;
  is_default?: boolean;
  metadata?: {
    /** Connected-source kind, e.g. "obsidian" | "subagent". */
    type?: string;
    /** Backend of a connected subagent: "claude_code" | "codex" | "partner". */
    agent_kind?: string;
    rag_provider?: string;
  };
  statistics?: {
    rag_provider?: string;
  };
}

/* ------------------------------------------------------------------ */
/*  Helpers                                                           */
/* ------------------------------------------------------------------ */


/* ------------------------------------------------------------------ */
/*  Chat page                                                         */
/* ------------------------------------------------------------------ */

function problemImages(attachments: MessageAttachment[]) {
  return attachments
    .filter((a) => a.type === "image" && Boolean(a.base64 || a.url))
    .map(({ type, filename, base64, url, mime_type }) => ({
      type, filename, base64, url, mime_type,
    }));
}

export default function ChatWorkspace({ basePath = "/chat" }: { basePath?: string } = {}) {
  const isTutor = basePath.startsWith("/tutor");
  const { router, sessionId: sessionIdParam } = useChatRouteSession();
  const requestedWorkspaceId = useActiveWorkspaceId() || null;
  const { t } = useTranslation();
  const {
    capabilities,
    visibleCapabilities,
    isLoading: isCapabilityCatalogLoading,
    error: capabilityCatalogError,
  } = useCapabilityCatalog();
  const { setActiveSessionId, language: appLanguage } = useAppShell();

  const {
    state,
    setTools,
    setCapability,
    setKBs,
    setLLMSelection,
    setPersonaSelection,
    setAnswerBy,
    setResourceSelection,
    setCreateTarget,
    setReplyLanguageOverride,
    sendMessage,
    queueMessage,
    withdrawQueuedMessage,
    cancelStreamingTurn,
    submitUserReply,
    regenerateLastMessage,
    resendLastMessage,
    deleteTurn,
    discardFailedSubmission,
    retryFailedSubmission,
    editMessage,
    switchBranch,
    newSession,
    loadSession,
    showCachedSession,
    loadMessageTrace,
    releaseMessageTrace,
    renameSessionTitle,
    configureSession,
  } = useChatStateAdapter();

  const entrySessionId = useRef(state.sessionId);
  const [replyLanguageSavingKey, setReplyLanguageSavingKey] = useState<string | null>(null);
  const replyLanguageSaveRef = useRef<{ key: string; pending: Promise<void> } | null>(null);
  // 讲解语言固定中文（面向国内 K12）：设置页的切换卡与输入框的 /language
  // 命令都已撤掉，这里传空选项 + disabled 让命令与下拉都不出现。回调保留，
  // 只有内部/测试面（其它 surface）仍在用；老会话里存过的 override 不再显示。
  const handleReplyLanguageChange = useCallback((value: string) => {
    const language = value || null;
    const key = state.sessionKey;
    const pending = setReplyLanguageOverride(language);
    replyLanguageSaveRef.current = { key, pending };
    setReplyLanguageSavingKey(key);
    void pending
      .catch((error: unknown) => {
        notify(error instanceof Error ? error.message : t("Action failed"));
      })
      .finally(() => {
        if (replyLanguageSaveRef.current?.pending === pending) {
          replyLanguageSaveRef.current = null;
          setReplyLanguageSavingKey(null);
        }
      });
  }, [setReplyLanguageOverride, state.sessionKey, t]);

  const resourceReuse = useResourceReusePolicy(state.sessionKey || "draft", state.messages[0]?.id);
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBase[]>([]);
  const [knowledgeBasesLoaded, setKnowledgeBasesLoaded] = useState(false);
  const availableKbNames = useMemo(
    () => new Set(knowledgeBases.map(knowledgeBaseRef)),
    [knowledgeBases],
  );
  // Sent-message reference chips show the readable KB name; the snapshot
  // stores the qualified ref, so the label is resolved through this map.
  const kbDisplayNames = useMemo(
    () => Object.fromEntries(knowledgeBases.map((kb) => [knowledgeBaseRef(kb), kb.name])),
    [knowledgeBases],
  );
  // A connected agent to preselect once it loads, from `?agent=<name>` on the
  // URL (the partner list page links here to drop straight into a chat with a
  // partner). Captured once at first client render — the URL is rewritten to
  // `/chat/<sessionId>` as soon as the new session is created, dropping the
  // query — so we can't read it later from the live search params.
  const pendingAgentRef = useRef<string | null | undefined>(undefined);
  if (pendingAgentRef.current === undefined) {
    pendingAgentRef.current =
      typeof window === "undefined"
        ? null
        : new URLSearchParams(window.location.search).get("agent");
  }
  // Which workspace's files this conversation shares. The list is shared with
  // the sidebar groups and the settings page through one hook, so a workspace
  // created or renamed elsewhere shows up here without a reload.
  const { workspaces } = useChatWorkspaces();
  // What the composer's skill / MCP pickers may offer, clipped to what this
  // conversation's workspace already allows.
  const resourceCatalog = useComposerResources(state.workspaceId, workspaces);
  const [draftTaskSelections, setDraftTaskSelections] = useState<Record<string, string[]>>({});
  const draftTaskIds = useMemo(
    () => draftTaskSelections[state.sessionKey] ?? [],
    [draftTaskSelections, state.sessionKey],
  );
  const launchIntentAppliedRef = useRef(false);
  const agentPreselectDoneRef = useRef(false);
  // No catalog request on mount: this build ships one server-side plan and
  // routes every turn through it. Listing profiles here cost a round-trip on
  // every workspace load and gave the learner a choice they cannot evaluate.
  const llmOptions: LLMOption[] = [];
  const activeLLMDefault = null;
  const llmOptionsLoading = false;
  const llmOptionsError = false;
  // Signature kept so the existing refresh paths stay untouched; nothing to fetch.
  const refreshLLMOptions = (_options?: { force?: boolean; background?: boolean }) =>
    undefined;
  // User-toggleable tools the user has enabled in /settings#tools. This is
  // the single source of truth for which optional tools the chat agent may
  // use; the chat composer no longer exposes a picker.
  const [userEnabledTools, setUserEnabledTools] = useState<string[] | null>(
    null,
  );
  const [attachments, setAttachments] = useState<PendingAttachment[]>([]);
  const attachmentLimits = useAttachmentLimits();
  const [dragging, setDragging] = useState(false);
  // 粘贴图片 → 单图读题弹窗（选哪道题 + 选解题方式，对齐拍摄/导入流程）。
  const [pastedImageSolve, setPastedImageSolve] = useState<string | null>(null);
  // 预解命中后要定位的原对话回答消息（当前会话内直接跳，跨会话由 pending 交接）。
  const [pendingLocateMessageId, setPendingLocateMessageId] = useState<
    string | number | null
  >(null);
  // 同一张图已读过：给一个“再选一题”入口，避免为下一题重新粘贴、重新读。
  const [recentPaste, setRecentPaste] = useState<{
    imageDataUrl: string;
    problems: HomeworkProblem[];
  } | null>(null);
  const [pastedInitialProblems, setPastedInitialProblems] = useState<HomeworkProblem[] | undefined>();
  useEffect(() => {
    const cached = loadPasteRead();
    if (cached) {
      setRecentPaste({ imageDataUrl: cached.imageDataUrl, problems: cached.problems });
    }
  }, []);
  // 动画/视频交接前写入的“预计 1-3 分钟”提示：整页重载后在这里补弹一次。
  // 不在 cleanup 里清 timer：StrictMode 的 mount→cleanup→mount 会把第一次
  // 已消费的提示连定时器一起丢掉，结果一条都不弹。
  useEffect(() => {
    window.setTimeout(() => {
      const message = consumeSolveNotice();
      if (message) notify(message, { durationMs: 7000 });
    }, 700);
  }, []);
  const [attachmentError, setAttachmentError] = useState<string | null>(null);
  const [previewSource, setPreviewSource] = useState<FilePreviewSource | null>(
    null,
  );
  // Right-side panels — Activity (floating cards) and Viewer (full sidebar
  // with tabs for file previews + web pages). Each independently togglable
  // and persisted across reloads.
  //
  // We initialise both to `false` so the SSR-rendered HTML matches the
  // first client render exactly (no hydration mismatch). The persisted
  // preference is then applied in a post-mount effect below.
  // Single right-side panel: the Activity/Viewer. Its home view is the
  // session activity; files and web pages open as tabs alongside it.
  const [viewerPanelOpen, setViewerPanelOpen] = useState(false);
  // 用户亲手关掉右侧面板（关闭按钮/ESC/工具栏开关）后，
  // openPaperTabReliably 的轮询不能再把面板拉回来——2026-11-23 真机：
  // 点问一道题，旧卷浮层出现，每关一次重试循环又开一次，要点好几次才停。
  const panelClosedByUserRef = useRef(false);
  // A passage selected in a reply, and where its actions float. The message
  // it came from rides along: it is what files a Little Tutor thread under
  // the message that prompted it.
  const [selectedPassage, setSelectedPassage] = useState<{
    text: string;
    anchor: SelectionAnchor;
    messageId: number | string | null;
  } | null>(null);
  useEffect(() => {
    if (typeof window === "undefined") return;
    if (browserStorage.readRaw("local", "dt:chat:viewer-panel") === "1") {
      setViewerPanelOpen(true);
    }
  }, []);
  const setViewerOpen = useCallback((next: boolean) => {
    setViewerPanelOpen(next);
    if (typeof window !== "undefined") {
      browserStorage.writeRaw(
        "local",
        "dt:chat:viewer-panel",
        next ? "1" : "0",
      );
    }
  }, []);
  const toggleViewerPanel = useCallback(() => {
    setViewerPanelOpen((prev) => {
      const next = !prev;
      if (!next) panelClosedByUserRef.current = true;
      if (typeof window !== "undefined") {
        browserStorage.writeRaw(
          "local",
          "dt:chat:viewer-panel",
          next ? "1" : "0",
        );
      }
      return next;
    });
  }, []);
  /**
   * Force the panel open on its Activity home. Used by the send-gate when the
   * user tries to send while the active capability still needs its config
   * confirmed — the config card lives on the Activity home, so we open the
   * panel and switch to it. Also used by the capability-switch auto-open
   * effect below.
   */
  const viewerPanelRef = useRef<SessionViewerPanelHandle | null>(null);
  /** 自动出图（autoConfig）不需要用户改设置：跳过“切到可视化就弹侧栏”。 */
  const suppressConfigAutoOpenRef = useRef(false);
  /** 一次性出图/动画/视频期间，结果自动开 tab 也不要抢走聊天宽度。 */
  const suppressViewerAutoOpenRef = useRef(false);
  const VIEWER_AUTOOPEN_SUPPRESS_KEY = "linkey.suppress-viewer-autoopen";
  const ensureActivityPanelOpen = useCallback(() => {
    setViewerOpen(true);
    viewerPanelRef.current?.focusActivityHome();
  }, [setViewerOpen]);
  const attachmentErrorTimer = useRef<ReturnType<typeof setTimeout> | null>(
    null,
  );
  const [capMenuOpen, setCapMenuOpen] = useState(false);
  const [quizConfig, setQuizConfig] = useState<DeepQuestionFormConfig>({
    ...DEFAULT_QUIZ_CONFIG,
  });
  const [quizValidationErrors, setQuizValidationErrors] = useState<string[]>(
    [],
  );
  const [quizPdf, setQuizPdf] = useState<File | null>(null);
  const [visualizeConfig, setVisualizeConfig] = useState<VisualizeFormConfig>(() => ({
    ...DEFAULT_VISUALIZE_CONFIG,
    // 跨会话默认偏好：自动/固定渲染器 + 是否每次确认。
    ...readVisualizePreference(),
  }));
  const [researchConfig, setResearchConfig] = useState<DeepResearchFormConfig>(
    createEmptyResearchConfig(),
  );
  // Capability-config confirmation gate.
  //
  // For capabilities that need explicit configuration (Quiz, Visualize,
  // Research), the user must click *Confirm* in the right-side Activity
  // panel before sending. Any subsequent edit to the underlying config
  // invalidates the confirmation, so the user re-confirms once they've
  // adjusted settings. Capability switches also reset this flag.
  const [capabilityConfigConfirmed, setCapabilityConfigConfirmed] =
    useState(false);
  // Per-session persistence of the capability-config form. The form lives
  // in local React state, so anything that remounts the page (browser
  // back/forward to /chat/<id>, URL-driven session swap, etc.) would
  // otherwise wipe a confirmed-and-already-sent setup back to defaults.
  // Storing the form by sessionId in localStorage keeps the selections —
  // and the Confirmed badge — stable for the rest of the session.
  const capabilityConfigStorageKey = useMemo(() => {
    const sid = state.sessionId || sessionIdParam || "";
    return sid ? `dt:chat:capability-config:${sid}` : null;
  }, [state.sessionId, sessionIdParam]);
  const lastHydratedConfigKeyRef = useRef<string | null>(null);
  // Hydrate the form configs on first encounter of each session id, so
  // the user's prior selections come back when they return to a session.
  useEffect(() => {
    if (typeof window === "undefined") return;
    if (!capabilityConfigStorageKey) return;
    if (lastHydratedConfigKeyRef.current === capabilityConfigStorageKey) return;
    lastHydratedConfigKeyRef.current = capabilityConfigStorageKey;
    const raw = browserStorage.readRaw("local", capabilityConfigStorageKey);
    if (!raw) return;
    try {
      const parsed = JSON.parse(raw) as {
        quizConfig?: DeepQuestionFormConfig;
        visualizeConfig?: VisualizeFormConfig;
        researchConfig?: DeepResearchFormConfig;
        capabilityConfigConfirmed?: boolean;
      };
      if (parsed.quizConfig) setQuizConfig(parsed.quizConfig);
      if (parsed.visualizeConfig) {
        // 质量/风格沿用会话；渲染器与“是否每次确认”以跨会话偏好为准，
        // 避免会话里的一次临时选择被误当成长期默认。
        setVisualizeConfig({
          ...parsed.visualizeConfig,
          ...readVisualizePreference(),
        });
      }
      if (parsed.researchConfig) setResearchConfig(parsed.researchConfig);
      if (typeof parsed.capabilityConfigConfirmed === "boolean") {
        setCapabilityConfigConfirmed(parsed.capabilityConfigConfirmed);
      }
      if (
        parsed.visualizeConfig &&
        readVisualizePreference().confirm_before_generate
      ) {
        // “每次生成前先确认”不能靠上次会话的已确认状态蒙混过去。
        setCapabilityConfigConfirmed(false);
      }
    } catch {
      /* corrupted entry — ignore */
    }
  }, [capabilityConfigStorageKey]);
  // Persist on every change. Write is synchronous and small, and
  // localStorage already de-dupes identical writes at the browser level.
  useEffect(() => {
    if (typeof window === "undefined") return;
    if (!capabilityConfigStorageKey) return;
    browserStorage.writeRaw(
      "local",
      capabilityConfigStorageKey,
      JSON.stringify({
        quizConfig,
        visualizeConfig,
        researchConfig,
        capabilityConfigConfirmed,
      }),
    );
  }, [
    capabilityConfigStorageKey,
    quizConfig,
    visualizeConfig,
    researchConfig,
    capabilityConfigConfirmed,
  ]);
  // 可视化默认偏好跨会话保存：自动/固定渲染器 + 是否每次生成前确认。
  // “换一种讲法”只是一次性覆盖，不会写回这里。
  useEffect(() => {
    writeVisualizePreference({
      render_mode: visualizeConfig.render_mode,
      confirm_before_generate: Boolean(visualizeConfig.confirm_before_generate),
    });
  }, [visualizeConfig.render_mode, visualizeConfig.confirm_before_generate]);
  const [showSaveModal, setShowSaveModal] = useState(false);
  const [showNotebookPicker, setShowNotebookPicker] = useState(false);
  const [showBookPicker, setShowBookPicker] = useState(false);
  const [showReadingPicker, setShowReadingPicker] = useState(false);
  const [showHistoryPicker, setShowHistoryPicker] = useState(false);
  const [showAgentsPicker, setShowAgentsPicker] = useState(false);
  const [showQuestionBankPicker, setShowQuestionBankPicker] = useState(false);
  // Session persona selector (toolbar chip / `/persona` / @space entry all
  // open the same dropdown). The selection itself lives in the unified chat
  // context (state.personaSelection) so it follows the session.
  const [personaSelectorOpen, setPersonaSelectorOpen] = useState(false);
  const [showMemoryPicker, setShowMemoryPicker] = useState(false);
  const [spaceMenuOpen, setSpaceMenuOpen] = useState(false);
  const [selectedNotebookRecords, setSelectedNotebookRecords] = useState<
    SelectedRecord[]
  >([]);
  const [selectedBookReferences, setSelectedBookReferences] = useState<
    SelectedBookReference[]
  >([]);
  const [selectedReadingReferences, setSelectedReadingReferences] = useState<
    SelectedReadingReference[]
  >([]);
  const [selectedHistorySessions, setSelectedHistorySessions] = useState<
    SelectedHistorySession[]
  >([]);
  // Imported-agent conversation references. Same shape as history sessions —
  // they fold into the same history_references payload (see below), so the
  // backend treats them identically; the separate state only keeps the
  // composer's "My Agents" group distinct from "Chat History".
  const [selectedAgentSessions, setSelectedAgentSessions] = useState<
    SelectedHistorySession[]
  >([]);
  const [selectedQuestionEntries, setSelectedQuestionEntries] = useState<
    SelectedQuestionEntry[]
  >([]);
  const [selectedMemoryFiles, setSelectedMemoryFiles] = useState<
    SpaceMemoryFile[]
  >([]);
  const dragCounter = useRef(0);
  const capMenuRef = useRef<HTMLDivElement>(null);
  const capBtnRef = useRef<HTMLButtonElement>(null);
  const spaceMenuRef = useRef<HTMLDivElement>(null);
  const spaceBtnRef = useRef<HTMLButtonElement>(null);
  const initialLoadRef = useRef(false);
  // Session-loading overlay: shown while navigating from chat-history →
  // session detail. Holds an AbortController so the user can cancel.
  const [sessionLoading, setSessionLoading] = useState(false);
  // A load that ended without a session: terminal, and retryable. Kept
  // separate from `sessionLoading` so the overlay can tell "still
  // arriving" apart from "never arrived".
  const [sessionLoadFailed, setSessionLoadFailed] = useState(false);
  const loadAbortRef = useRef<AbortController | null>(null);
  // ④ KP 回写：本会话若链接整卷，轮次结束后把刚讲的题回写 solved + 知识点
  const pendingSolveRef = useRef<{ paperSessionId: string; problemText: string } | null>(null);
  // Bridge ref: ``ChatComposer`` writes a prefill function into this on
  // mount; ``ChatMessageList`` reads it via ``handlePrefillComposer`` so an
  // ``AskUserOptions`` chip click can drop text into the composer textarea.
  const prefillInputRef = useRef<((text: string) => void) | null>(null);
  const focusComposerRef = useRef<(() => void) | null>(null);
  // 交接方指定的单轮工具面（null = 不改）。只在发送那一刻生效：挂载时
  // setTools 写的会话状态可能被随后的"上次会话"恢复覆盖（2026-11-27）。
  const handoffToolsRef = useRef<string[] | null>(null);
  // 交接方已知的学科/学段（如有）：只作用于这一轮，供后端学科 × 学段策略使用。
  const handoffSubjectRef = useRef<string>("");
  const handoffGradeBandRef = useRef<string>("");
  const materialLessonRef = useRef<{source:string; point:string; micro:boolean; owner:string; text:string; at:number} | null>(null);
  // v4 原卷试题 tab 打开助手：Lazy 包装器的队列带 sessionId 快照，早期调用
  // 可能被守卫丢弃——轮询到 tab 真正出现为止。
  // 成功判据用 tab 自身稳定的 data-tab-id，不再查本地化文案（中文界面下
  // "Paper problems" 永远匹配不到，轮询会白跑满 12 秒，每关一次面板又
  // 被拉回来一次）。
  const openPaperTabReliably = useCallback((paperSessionId: string) => {
    panelClosedByUserRef.current = false;
    const tabId = `paper-${paperSessionId}`;
    let attempts = 0;
    const tick = () => {
      if (panelClosedByUserRef.current) return;
      if (document.querySelector(`[data-tab-id="${tabId}"]`)) return;
      viewerPanelRef.current?.openPaperTab(paperSessionId);
      if (attempts++ < 20) setTimeout(tick, 300);
    };
    tick();
  }, []);

  // ④ KP 回写：轮次结束（isStreaming 下降沿）→ 会话题 solved + 知识点沉淀。
  // 真机复盘（2026-11-15）：localStorage 的"已讲解"标记此前在**发起解题时**
  // 就被三处调用点提前写入（papers/拍题页/面板），turn 失败或未完成也显示
  // 已讲——改为下降沿统一写入（后端 mark-solved 与本地标记同点），并广播
  // 自定义事件让整卷面板即时刷新徽章。
  useEffect(() => {
    if (state.isStreaming) return;
    // 画布/列表交接会从 /tutor/chat 跳到 /tutor/chat/<sid>，ChatWorkspace
    // 随之重挂载；只靠 ref 会丢待回写记录（真机 2026-11-18：讲完仍显示
    // 未讲）。sessionStorage 是跨挂载的同一份记录。
    const rec = pendingSolveRef.current ?? peekPendingSolve();
    if (!rec) return;
    // 只有真的跑出答案才写"已讲"：失败/中断的回合保留记录，下次结束再试。
    const lastAssistant = [...state.messages].reverse().find((m) => m.role === "assistant");
    if (
      !lastAssistant ||
      !String(lastAssistant.content || "").trim() ||
      lastAssistant.failedSubmission ||
      lastAssistant.orphanedFailedTurn
    ) {
      return;
    }
    pendingSolveRef.current = null;
    clearPendingSolve();
    markPaperProblemSolved(rec.paperSessionId, rec.problemText);
    window.dispatchEvent(new CustomEvent("linkey-paper-solved", {
      detail: { paperSessionId: rec.paperSessionId, problemText: rec.problemText },
    }));
    void markSessionProblemSolved(rec.paperSessionId, rec.problemText).catch(() => undefined);
  }, [state.isStreaming, state.messages]);

  const handlePrefillComposer = useCallback((text: string) => {
    prefillInputRef.current?.(text);
  }, []);

  // 讲解里的「没懂第 N 步」：同一会话内把步骤上下文塞进输入框（2026-11-26）
  useEffect(() => {
    const onPrefill = (event: Event) => {
      const text = String((event as CustomEvent<string>).detail || "").trim();
      if (text) handlePrefillComposer(text);
    };
    window.addEventListener("linkey:composer-prefill", onPrefill as EventListener);
    return () => window.removeEventListener("linkey:composer-prefill", onPrefill as EventListener);
  }, [handlePrefillComposer]);

  // A message handed over by another page (Settings' "set up with DeepTutor"
  // button). Prefilled rather than sent: the user reads what will be asked and
  // presses enter themselves. Consumed once, so a refresh does not retype it.
  //
  // Retried on a short bounded schedule rather than fired once: the composer
  // installs its prefill bridge from its own effect, and it is not mounted at
  // all while a session is still loading. A single attempt would land on a null
  // ref and drop the message silently — the user arrives from Settings at an
  // empty box with no idea the button did anything.
  const [noteBack, setNoteBack] = useState<{owner: string; href: string; failed: boolean} | null>(null);
  const [lessonBack,backToLesson]=useState<{owner:string;href:string;step:number}|null>(null);
  useEffect(() => {
    const token=isTutor?new URLSearchParams(window.location.search).get("lessonBridge"):null;
    const noteToken = isTutor ? new URLSearchParams(window.location.search).get("noteBridge") : null;
    const pending = token || noteToken ? "" : consumePendingPrompt();
    if (!pending && !token && !noteToken) return;
    let attempts = 0;
    let timer: ReturnType<typeof setTimeout>;
    const attempt = () => {
      if (prefillInputRef.current) {
        if (noteToken) {
          const owner = getActiveChildId();
          const note = takeNoteQuestion(owner, noteToken);
          setNoteBack({ owner, href: note?.href || "/tutor/notebook", failed: !note });
          if (note) handlePrefillComposer(note.text);
        } else if(token){
          const lesson=takeLesson(getActiveChildId(),token);
          if(!lesson)return;
          const {owner,href,step,text}=lesson;
          backToLesson({owner,href,step});
          handlePrefillComposer(text);
        }else handlePrefillComposer(pending);
        return;
      }
      if (attempts++ >= (noteToken ? 100 : 20)) {
        if (noteToken) setNoteBack({ owner: getActiveChildId(), href: "/tutor/notebook", failed: true });
        return;
      }
      timer = setTimeout(attempt, 100);
    };
    timer = setTimeout(attempt, 0);
    return () => clearTimeout(timer);
  }, [handlePrefillComposer]);

  // v4 整卷队列换卷清理：挂载时若没有拍题交接载荷在途，说明这次进入
  // 不属于"读整页→去对话讲解"链路（打开旧会话/直接进聊天），上一份
  // 试卷的队列不再有意义；载荷在途则保留，交给下方消费者写入。
  // v4：localStorage 里的当前整卷 → 恢复右侧"原卷试题"tab（重进对话不丢入口）
  // visualize 交接（画图解题确认门）例外：openPaperTabReliably 的重试循环
  // 会反复抢焦点把右侧面板按回"原卷试题"tab，配置卡永远出不来（2026-11-13
  // 真机实测复现）——peek 到 visualize 就跳过恢复，聚焦交给交接 effect。
  useEffect(() => {
    // “问一道题”是开新题：收起上一份卷子的右侧浮层，也不恢复它的 tab。
    // 标记只读不消费——点击后可能紧跟一次路由跳转（会话页 → 新会话页），
    // 首条消息把草稿绑定成 /tutor/chat/<id> 时还会再挂载一次；两次都
    // 不该把旧卷恢复出来。绑定成会话后的那次挂载才清掉标记。
    if (askQuestionPending()) {
      panelClosedByUserRef.current = true;
      setViewerOpen(false);
      if (sessionIdParam) clearAskQuestionPending();
      return;
    }
    if (peekPendingPromptCapability() === "visualize") return;
    const active = getActivePaper();
    if (active) {
      openPaperTabReliably(active);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 已经在聊天页时再点“问一道题”不会重挂载：同一个事件里把旧卷面板收掉。
  // 这里**不消费**挂载标记——点击后往往紧跟路由跳转，抢先消费会让新页面
  // 又去恢复旧卷。相机不再由这个事件触发。
  useEffect(() => {
    const onAskQuestion = () => {
      panelClosedByUserRef.current = true;
      setViewerOpen(false);
    };
    window.addEventListener(ASK_QUESTION_EVENT, onAskQuestion);
    return () => window.removeEventListener(ASK_QUESTION_EVENT, onAskQuestion);
  }, [setViewerOpen]);

  // 拍题讲解交接（/homework 页）：题面 prefill + 裁出的题图直接进附件管线。
  // 数据 URL 转 File 走 onAddFiles，与手动上传同一处理（类型过滤/预览/上传）。
  useEffect(() => {
    if (state.isStreaming && state.activeCapability) {
      void warmTeachingRenderer(state.activeCapability);
    }
  }, [state.isStreaming, state.activeCapability]);

  const solveLive=useRef({attachments,capability:state.activeCapability});
  solveLive.current={attachments,capability:state.activeCapability};
  useEffect(() => {
    let disposed=false;
    let interacted=false;
    const cancelSend=()=>{interacted=true};
    let attempts = 0;
    let timer: ReturnType<typeof setTimeout>;
    const attempt = async () => {
      // 先等输入框挂载，再消费 payload。之前是先 consume 再等 ref：
      // 冷启动/开发编译超过 2 秒时 ref 还没挂上，payload 已经被吃掉，
      // 用户看到的就是“选完题什么也没发生”（真机 2026-12-06）。
      if (!prefillInputRef.current && attempts++ < 100) {
        timer = setTimeout(() => void attempt(), attempts < 5 ? 24 : 100);
        return;
      }
      const payload = consumePendingPromptPayload();
      if (!payload) return;
      const valid=()=>!disposed&&matchesSolveOwner(payload,getActiveChildId());
      if(!valid()){showAttachmentError("学生已切换或题目已过期，请重新选择题目。");return}
      if(!prefillInputRef.current){showAttachmentError("输入框尚未就绪，请返回重新选题。");return}
      let expected="";
      let imageReady = !payload.imageDataUrl;
      if (payload.imageDataUrl) {
        try {
          const blob = dataUrlToBlob(payload.imageDataUrl);
          if (blob) {
            // 用 RegExp 构造而非字面量：Tailwind v4 的源码扫描器会把这条正则
            // 当成一个 utility 类名，往 globals.css 里写出非法的 `-: T;`，
            // 整个样式表编译失败（全站 500）。正则字符类里本可不转义，
            // 但最终产物必须是字符串形态的字符类，不能以字面量出现在源码里。
            const stamp = new Date()
              .toISOString()
              .replace(/\D/g, "")
              .slice(0, 14);
            const ext = blob.type === "image/png" ? ".png" : ".jpg";
            const file = new File([blob], "homework-" + stamp + ext, { type: blob.type || "image/jpeg" });
            if (filterAndReportFiles([file]).length) {
              const attachment = await fileToAttachment(file);
              if(!valid())return;
              expected=attachment.filename;
              setAttachments((prev) => [...prev, attachment]);
              imageReady = true;
            }
          }
        } catch {
          // 裁图失败不阻塞题面 prefill
        }
      }
      if(!valid())return;
      if (payload.text) handlePrefillComposer(payload.text);
      if (!imageReady || payload.checkImage) {
        showAttachmentError(imageReady && payload.imageDataUrl
          ? "请确认只包含本题，遮盖姓名等信息后再发送。"
          : "题图未能带入，已暂停发送。请补充题图或核对文字。");
      }
      // “先讲思路”在跳转前写的 pending 标记可能被新会话的恢复/自动发送竞态
      // 吃掉；到这里再落一次，保证“过程模式”操作条一定出现。
      if (payload.hintTopic) {
        const topic = payload.hintTopic;
        window.setTimeout(() => {if(valid())startHintMode(problemKey(topic))}, 300);
      }
      // v4 整卷队列：本页题目（带置信度）写入会话级存储，右侧面板据此排队；
      // 交接的首题已由下方自动发送讲解，标记为已讲
      // v4 右侧活动窗口：交接后自动打开"原卷试题"tab（图片 + 全部题目 + 已解标注）
      if (payload.paperSessionId) {
        // 指纹口径 = 题面本身（去掉交接前缀行），与右侧面板/试题集一致。
        // 多行提示词（读图要求/题目：）不能只 slice(1)，否则回写已讲时
        // 无法与试题集的原题面精确匹配。
        const bare = payload.imageDataUrl ? questionRecord(payload.text,[payload.imageDataUrl]).text : visibleQuestionText(payload.text).trim();
        if (bare) {
          pendingSolveRef.current = { paperSessionId: payload.paperSessionId, problemText: bare };
          setPendingSolve({ paperSessionId: payload.paperSessionId, problemText: bare });
        }
      }
      // 可视化默认自动选择、直接发送；只有用户主动开了“每次生成前先确认”
      // 才保留确认门。交接声明 autoConfig 也只在这时不自动确认/发送。
      const visualizeNeedsConfirm =
        payload.capability === "visualize" &&
        Boolean(readVisualizePreference().confirm_before_generate);
      const autoVisualize =
        payload.capability === "visualize" &&
        payload.autoConfig === true &&
        !visualizeNeedsConfirm;
      if (payload.capability === "visualize" && !autoVisualize) {
        // 需要确认/手动调整：右侧聚焦可视化设置
        let cfgAttempts = 0;
        const focusCfg = () => {
          if(!valid())return;
          if (viewerPanelRef.current) {
            viewerPanelRef.current.focusActivityHome();
            return;
          }
          if (cfgAttempts++ < 40) setTimeout(focusCfg, 300);
        };
        focusCfg();
      } else if (payload.paperSessionId) {
        openPaperTabReliably(payload.paperSessionId);
      }
      // 自动切目标能力：交接方可用 payload.capability 指定模式
      // （拍题/错题讲解默认 deep_solve；课件页交接 video_lesson）。
      // 自动出图 / 一次性动画 / 视频交接都不需要用户先改设置：不要弹侧栏。
      // 这些交接已经带着完整题目和提示词，弹一个只有附件的“活动”面板只会
      // 把讲解区挤窄（2026-12-07 真机）。
      if (
        autoVisualize ||
        payload.capability === "math_animator" ||
        payload.capability === "video_lesson"
      ) {
        suppressConfigAutoOpenRef.current = true;
        suppressViewerAutoOpenRef.current = true;
        browserStorage.writeRaw(
          "session",
          VIEWER_AUTOOPEN_SUPPRESS_KEY,
          String(Date.now() + 600000),
        );
        window.setTimeout(() => {
          suppressViewerAutoOpenRef.current = false;
        }, 600000);
        // 上一次可能留着活动面板；一次性解题时收起，保证结果占满聊天宽度。
        // 挂载后的“恢复上次面板” effect 可能晚于这里执行，再补一次延迟关闭。
        setViewerOpen(false);
        window.setTimeout(() => setViewerOpen(false), 900);
      }
      setCapability(payload.capability || "deep_solve");
      // 交接只切能力，不改用户的跨会话可视化偏好；想换组件用结果卡上的
      // “换一种”，那是一次性覆盖。
      // 交接方可以管住这一轮的工具面：拍题讲题带着原题裁图，题目已在手上，
      // 联网搜解析/跑代码只会拖慢并说出"我先查一下"的过程话（2026-11-27）。
      if (Array.isArray(payload.tools)) {
        handoffToolsRef.current = payload.tools;
        setTools(payload.tools);
      }
      materialLessonRef.current = payload.materialLesson && payload.solveOwner
        ? {...payload.materialLesson, owner: payload.solveOwner, text: payload.text.trim(), at: Date.now()} : null;
      if (payload.subject) handoffSubjectRef.current = String(payload.subject);
      if (payload.gradeBand) handoffGradeBandRef.current = String(payload.gradeBand);
      // 可视化交接：带 autoConfig 且用户没开“每次确认”时直接发送；否则
      // 聚焦可视化设置，用户确认后自己发。
      if (autoVisualize) setCapabilityConfigConfirmed(true);
      // “问一道题”交接时题目照片还没拍，不能自动把预填的那句话发出去；
      // 其余交接默认仍自动发送（保持原有拍题/错题讲解行为）。
      if (
        (payload.capability !== "visualize" || autoVisualize) &&
        imageReady && !payload.checkImage && payload.autoSend !== false
      ) {
        // 交接后输入区可能因能力切换重挂载：只查一次按钮会漏（真机：提示词
        // 停在输入框、用户以为没反应）。这里短轮询最多 8 秒，按钮一就绪就发。
        let attempts = 0;
        document.addEventListener("pointerdown",cancelSend,true);
        document.addEventListener("keydown",cancelSend,true);
        document.addEventListener("paste",cancelSend,true);
        const trySend = () => {
          if(!valid()||interacted)return;
          const live=solveLive.current;
          const sendBtn=mainSendButton(payload,getActiveChildId(),live.capability||"",live.attachments,expected);
          if (sendBtn) {
            // 交接自动发送已有自己的“上次讲解”判断；这里重讲不再被预检拦回。
            markNextSendSkipsSolutionLocate();
            sendBtn.click();
            return;
          }
          attempts += 1;
          if (attempts < 36) timer=setTimeout(trySend, attempts < 5 ? 48 : 250);
          else showAttachmentError("自动发送已暂停，请核对题图和讲解方式后手动发送。");
        };
        timer=setTimeout(trySend, 32);
      }
    };
    timer = setTimeout(() => void attempt(), 0);
    return () => {
      disposed=true;
      clearTimeout(timer);
      document.removeEventListener("pointerdown",cancelSend,true);
      document.removeEventListener("keydown",cancelSend,true);
      document.removeEventListener("paste",cancelSend,true);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // A clickable node inside an inlined visualization SVG (data-prompt) — and the
  // html widget's sendPrompt bridge — dispatch this window event; mirror it into
  // the composer as a prefilled follow-up (user confirms before sending).
  useEffect(() => {
    const onVizPrompt = (e: Event) => {
      const text = (e as CustomEvent<string>).detail;
      if (typeof text === "string" && text) handlePrefillComposer(text);
    };
    window.addEventListener("dt:visualize-prompt", onVizPrompt);
    return () => window.removeEventListener("dt:visualize-prompt", onVizPrompt);
  }, [handlePrefillComposer]);

  const activeCap = useMemo(
    () =>
      capabilities.find(
        (capability) => capability.value === (state.activeCapability || ""),
      ) ?? getChatCapability(state.activeCapability),
    [capabilities, state.activeCapability],
  );
  // Saved conversations can outlive the capability that created them. Once
  // the catalog is available, resume those conversations with ordinary chat.
  useEffect(() => {
    if (
      !sessionIdParam ||
      state.sessionId !== sessionIdParam ||
      state.isStreaming ||
      isCapabilityCatalogLoading ||
      capabilityCatalogError ||
      !state.activeCapability
    ) return;
    if (!capabilities.some((capability) => capability.value === state.activeCapability)) {
      setCapability(null);
    }
  }, [
    capabilities,
    capabilityCatalogError,
    isCapabilityCatalogLoading,
    sessionIdParam,
    setCapability,
    state.activeCapability,
    state.isStreaming,
    state.sessionId,
  ]);
  const isQuizMode = activeCap.value === "deep_question";
  const isVisualizeMode = activeCap.value === "visualize";
  const isResearchMode = activeCap.value === "deep_research";
  useEffect(() => {
    if (sessionIdParam && state.sessionId === sessionIdParam && state.activeCapability === "immersive_watching") {
      router.replace(watchingRoute(sessionIdParam, state.workspaceId || ""), { scroll: false });
    }
  }, [state.activeCapability, state.sessionId, state.workspaceId, sessionIdParam, router]);
  const capabilityNeedsConfig = isQuizMode || isVisualizeMode || isResearchMode;
  // 只有 quiz/research 有必填参数；visualize 默认自动选择、直接发送。
  // 用户主动打开“每次生成前先确认”时，才恢复确认门。
  const capabilityNeedsConfirm =
    isQuizMode ||
    isResearchMode ||
    (isVisualizeMode && Boolean(visualizeConfig.confirm_before_generate));
  const returnedResearchTurnRef = useRef<string | null>(null);

  // Deep Research is a one-shot workflow: once its confirmed-outline turn
  // reaches a terminal event, ordinary composer messages should discuss the
  // report in chat context. Keeping the mode selected caused follow-ups such
  // as "why did this stop?" to become brand-new research outlines. The Retry
  // button still submits the preserved outline explicitly as deep_research.
  useEffect(() => {
    if (state.isStreaming || state.activeCapability !== "deep_research") return;
    const latestAssistant = [...state.messages]
      .reverse()
      .find((message) => message.role === "assistant");
    if (
      !latestAssistant ||
      !shouldReturnToChatAfterResearch(latestAssistant.events)
    ) {
      return;
    }
    const terminal = [...(latestAssistant.events ?? [])]
      .reverse()
      .find((event) => event.type === "done");
    const turnKey = String(terminal?.turn_id || latestAssistant.id || "");
    if (!turnKey || returnedResearchTurnRef.current === turnKey) return;
    returnedResearchTurnRef.current = turnKey;
    setCapability(null);
    setCapabilityConfigConfirmed(false);
  }, [
    setCapability,
    state.activeCapability,
    state.isStreaming,
    state.messages,
  ]);

  // Edit-invalidates-confirm wrappers — flipping any field after the user
  // hit *Confirm* should restore the gate so they re-confirm intentionally.
  // `useCallback` keeps identities stable so the memoized ChatComposer /
  // CapabilityConfigCard don't churn on every keystroke.
  const handleChangeQuizConfig = useCallback((next: DeepQuestionFormConfig) => {
    setQuizConfig(next);
    setQuizValidationErrors([]);
    setCapabilityConfigConfirmed(false);
  }, []);
  const handleUploadQuizPdf = useCallback((file: File | null) => {
    setQuizPdf(file);
    setCapabilityConfigConfirmed(false);
  }, []);
  const handleChangeVisualizeConfig = useCallback(
    (next: VisualizeFormConfig) => {
      setVisualizeConfig(next);
      setCapabilityConfigConfirmed(false);
    },
    [],
  );
  const handleChangeResearchConfig = useCallback(
    (next: DeepResearchFormConfig) => {
      setResearchConfig(next);
      setCapabilityConfigConfirmed(false);
    },
    [],
  );
  const handleConfirmCapabilityConfig = useCallback(() => {
    setCapabilityConfigConfirmed(true);
  }, []);

  /**
   * Auto-open the right-side Activity panel when the user switches into a
   * capability that requires manual configuration (Quiz / Animator /
   * Visualize / Research). We only fire on the transition from "doesn't
   * need config" → "needs config" so we don't fight the user if they
   * close the panel themselves while still in a config-needing mode.
   *
   * Tracking via a ref (instead of deps) avoids re-firing whenever the
   * panel toggles — the open-state flip should be one-shot per cap
   * transition.
   */
  const lastCapabilityNeedsConfigRef = useRef(capabilityNeedsConfig);
  useEffect(() => {
    const prev = lastCapabilityNeedsConfigRef.current;
    lastCapabilityNeedsConfigRef.current = capabilityNeedsConfig;
    if (!capabilityNeedsConfig) suppressConfigAutoOpenRef.current = false;
    if (!prev && capabilityNeedsConfig) {
      const until = Number(
        browserStorage.readRaw("session", VIEWER_AUTOOPEN_SUPPRESS_KEY) || 0,
      );
      if (suppressConfigAutoOpenRef.current || Date.now() < until) {
        suppressConfigAutoOpenRef.current = false;
      } else {
        ensureActivityPanelOpen();
      }
    }
  }, [capabilityNeedsConfig, ensureActivityPanelOpen]);
  // Adopt UI preferences the assistant changed mid-conversation: the browser
  // otherwise keeps serving its own cached language/theme and the user is told
  // "done" while nothing visibly changes.
  useSetupSync(state.messages);
  // An unsent draft can survive a reload without the original WebSocket
  // error. Check configuration only when the tutor has a failed draft.
  const [blockedDraft, setBlockedDraft] = useState(false);
  useEffect(() => setBlockedDraft(false), [state.sessionKey]);
  const [needsTutorModel, setNeedsTutorModel] = useState(false);
  useEffect(() => {
    setNeedsTutorModel(false);
    if (!isTutor || !state.submissionFailed) return;
    const controller = new AbortController();
    void fetch("/api/settings", { signal: controller.signal, cache: "no-store" })
      .then(async response => response.ok ? response.json() : null)
      .then(settings => {
        const services = settings?.catalog?.services;
        if (!controller.signal.aborted && services) {
          setNeedsTutorModel(!services.llm?.active_profile_id);
        }
      })
      .catch(() => { /* Keep the connection error if settings cannot load. */ });
    return () => controller.abort();
  }, [isTutor, state.submissionFailed, state.sessionKey]);

  const hasMessages = state.messages.length > 0;
  const attachmentProcessing = useMemo(
    () => selectAttachmentProcessing(state.messages, state.isStreaming),
    [state.isStreaming, state.messages],
  );
  // A line the user might type next, written by the task model against the
  // conversation's own tail — general prediction, not a question to ask,
  // unlike the mastery/reading composers' hint. Empty conversations already
  // get their own richer suggestions from StarterSuggestions below, so this
  // only ever runs once there is something to continue. Cleared on session
  // switch so a prior chat's guess never lingers as this one's placeholder.
  const teachingMessages = useMemo(()=> isTutor ? buildVisiblePath(state.messages,state.selectedBranches).messages : [],
    [isTutor,state.messages,state.selectedBranches]);
  const lastLessonMessage = teachingMessages[teachingMessages.length - 1];
  const answerReady = !isTutor || (lastLessonMessage?.role === "assistant" &&
    Boolean(lastLessonMessage.content?.trim()) &&
    !lastLessonMessage.failedSubmission && !lastLessonMessage.orphanedFailedTurn &&
    !lastLessonMessage.events?.some(e => (e.type === "error" && e.metadata?.turn_terminal) ||
      (e.type === "done" && e.metadata?.status === "cancelled")));
  const [askHint, setAskHint] = useState("");
  useEffect(() => {
    setAskHint("");
  }, [state.sessionId]);
  useEffect(() => {
    if (!answerReady || state.isStreaming || !hasMessages || !state.sessionId) { setAskHint(""); return; }
    let cancelled = false;
    void fetchSessionAskHint(state.sessionId).then((hint) => {
      if (!cancelled) setAskHint(hint);
    });
    return () => {
      cancelled = true;
    };
  }, [answerReady, state.isStreaming, hasMessages, state.sessionId, state.messages.length]);
  // Time-of-day greeting: seeded once on mount from the user's local clock so
  // the heading stays stable while they're on the page. State (not useMemo)
  // because the random pick would otherwise mismatch SSR ↔ client hydration.
  const [welcomeGreeting, setWelcomeGreeting] = useState<string>(
    "What would you like to learn?",
  );
  useEffect(() => {
    const hour = new Date().getHours();
    let bucket: string[];
    if (hour >= 5 && hour < 12) {
      bucket = [
        "Good morning.",
        "Morning — let's learn something.",
        "What would you like to learn?",
      ];
    } else if (hour >= 12 && hour < 17) {
      bucket = [
        "Good afternoon.",
        "Afternoon — what's on your mind?",
        "What would you like to learn?",
      ];
    } else if (hour >= 17 && hour < 22) {
      bucket = [
        "Good evening.",
        "Evening — what shall we explore?",
        "What would you like to learn?",
      ];
    } else {
      bucket = [
        "It's late today.",
        "Burning the midnight oil?",
        "What would you like to learn?",
      ];
    }
    setWelcomeGreeting(bucket[Math.floor(Math.random() * bucket.length)]);
  }, []);
  const firstUserTitle = useMemo(() => {
    const firstUser = state.messages.find((msg) => msg.role === "user");
    if (!firstUser) return "";
    let content = withoutGuidedPrompt(firstUser.content);
    // 解题交接的 content 前半段是模型格式要求；会话标题只取真题面。
    if (
      firstUser.capability === "deep_solve" ||
      firstUser.capability === "visualize" ||
      firstUser.capability === "math_animator" ||
      firstUser.capability === "video_lesson"
    ) {
      content = visibleQuestionText(content);
    }
    return content.trim().replace(/\s+/g, " ").slice(0, 80);
  }, [state.messages]);
  const persistedSessionTitle = state.sessionTitle.trim();
  // 旧会话标题直接取了首条用户消息，解题交接时就是“先讲思路，不给答案…”
  // 这类内部提示词。标题栏改为显示真题面，找不到再退回原标题。
  const promptLikeTitle =
    /^(【学习模式：你来讲】|请用图示|先讲思路|请一步一步|请把这道题|请复盘|请用动画)/.test(
      persistedSessionTitle,
    );
  const cleanFirstTitle = mathToPlainTitle(firstUserTitle);
  const displaySessionTitle =
    (isPlaceholderSessionTitle(persistedSessionTitle) || promptLikeTitle) &&
    cleanFirstTitle
      ? cleanFirstTitle
      : mathToPlainTitle(persistedSessionTitle);
  const canRenameSession = Boolean(state.sessionId);
  const titleInputRef = useRef<HTMLInputElement | null>(null);
  const skipTitleCommitRef = useRef(false);
  const [sessionTitleDraft, setSessionTitleDraft] =
    useState(displaySessionTitle);
  const [sessionTitleEditing, setSessionTitleEditing] = useState(false);
  // In the page bar the title is the conversation crumb (it switches); in
  // place it is the old click-to-rename heading.
  const titleInBar = usePageBarOffers("instance");
  const [sessionTitleSaving, setSessionTitleSaving] = useState(false);
  const [sessionTitleError, setSessionTitleError] = useState<string | null>(
    null,
  );
  useEffect(() => {
    if (sessionTitleEditing) return;
    setSessionTitleDraft(displaySessionTitle);
  }, [displaySessionTitle, sessionTitleEditing]);
  useEffect(() => {
    if (!sessionTitleEditing) return;
    window.requestAnimationFrame(() => {
      titleInputRef.current?.focus();
      titleInputRef.current?.select();
    });
  }, [sessionTitleEditing]);
  const startSessionTitleEdit = useCallback(() => {
    if (!canRenameSession) return;
    skipTitleCommitRef.current = false;
    setSessionTitleError(null);
    setSessionTitleDraft(displaySessionTitle);
    setSessionTitleEditing(true);
  }, [canRenameSession, displaySessionTitle]);

  // The header's "⋯" acts on the open conversation the way its sidebar row
  // does; both read and write the same organization and hear each other
  // through the session-change event.
  const sessionStoreId = state.workspaceId ?? "";
  const { row: sessionOrganization, apply: applySessionOrganization } =
    useSessionOrganization(state.sessionId, sessionStoreId);
  const sessionArchived = Boolean(sessionOrganization?.preferences?.archived);
  const restoreArchivedSession = useCallback(() => {
    const sid = state.sessionId;
    if (!sid) return;
    void updateSessionOrganization(sid, { archived: false }, sessionStoreId)
      .then(applySessionOrganization)
      .catch(() => notify(t("Couldn't update this chat"), { tone: "error" }));
  }, [applySessionOrganization, sessionStoreId, state.sessionId, t]);
  const handleSessionMoved = useCallback(
    (row: SessionDetail) => {
      const destination = row.preferences?.workspace_id || null;
      applySessionOrganization({ ...row, content_workspace_id: destination || "" });
      configureSession({ workspaceId: destination }, state.sessionKey);
      const target = sessionRoute({
        ...row,
        message_count: row.messages?.length ?? 0,
        last_message: "",
        content_workspace_id: destination || "",
      });
      navigateTask(
        basePath !== "/chat" && target.startsWith("/chat")
          ? basePath + target.slice("/chat".length)
          : target,
        router.push,
      );
    },
    [applySessionOrganization, configureSession, router, state.sessionKey],
  );
  const startNewChat = useCallback(() => {
    newSession({ workspaceId: state.workspaceId });
    navigateTask(basePath, router.push);
  }, [newSession, router, state.workspaceId]);
  const handleSessionDeleted = useCallback(() => {
    cancelStreamingTurn();
    newSession({ workspaceId: state.workspaceId });
    navigateTask(basePath, router.push);
  }, [cancelStreamingTurn, newSession, router, state.workspaceId]);

  // What a side chat opened from the viewer is about: this
  // conversation up to the tip of the branch on screen. Optimistic rows have
  // negative ids and are not on the server yet, so the tip is the last
  // persisted one; none yet means nothing to talk about.
  const viewerConversation = useMemo(() => {
    if (!state.sessionId) return null;
    for (let index = state.messages.length - 1; index >= 0; index -= 1) {
      const id = state.messages[index]?.id;
      if (typeof id === "number" && id > 0) {
        return { title: displaySessionTitle, leafMessageId: id, language: state.language };
      }
    }
    return null;
  }, [displaySessionTitle, state.language, state.messages, state.sessionId]);

  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (!matchesShortcut(event, SHORTCUTS.sideChat)) return;
      event.preventDefault();
      viewerPanelRef.current?.openSideChatTab();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Little Tutor threads filed under this conversation's messages. The hook
  // refreshes on session-list changes, so a thread's first turn shows up under
  // its message without a reload.
  const { threads, byMessageId: threadsByMessageId } = useSessionThreads(
    state.sessionId,
    state.workspaceId,
  );

  const openMessageThread = useCallback((thread: SessionSummary) => {
    viewerPanelRef.current?.openSideChatThread(thread);
  }, []);

  const deleteMessageThread = useCallback(
    async (thread: SessionSummary) => {
      try {
        await deleteSession(thread.session_id, state.workspaceId || undefined);
        viewerPanelRef.current?.closeSideChatThread(thread.session_id);
      } catch (error) {
        notify(
          error instanceof Error
            ? error.message
            : t("The tutor thread could not be deleted."),
          { tone: "error" },
        );
        throw error;
      }
    },
    [state.workspaceId, t],
  );

  /** Remove a thread from this message without deleting the conversation. */
  const detachMessageThread = useCallback(
    async (thread: SessionSummary) => {
      try {
        await updateSessionOrganization(
          thread.session_id,
          { tutor_source_message_id: null },
          state.workspaceId || undefined,
        );
        // The tab showing this thread may still hold the old anchor; left
        // alone, its next send would file the thread back under the message
        // the learner just detached. A tab already moved by a newer selection
        // keeps that anchor.
        viewerPanelRef.current?.clearSideChatSource(
          thread.session_id,
          thread.preferences?.tutor_source_message_id ?? null,
        );
      } catch (error) {
        notify(
          error instanceof Error
            ? error.message
            : t("The tutor thread could not be detached."),
          { tone: "error" },
        );
        throw error;
      }
    },
    [state.workspaceId, t],
  );
  /** Delete a turn and release any side-chat tab the server detached from it. */
  const handleDeleteTurn = useCallback(
    async (messageId: number) => {
      const { detachedThreadIds, deletedMessageIds } = await deleteTurn(messageId);
      for (const threadSessionId of detachedThreadIds) {
        // A turn delete removes a user row and its assistant row. Only forget
        // a tab still filed under one of those rows: a learner may already
        // have selected a newer passage, and that pending anchor must survive.
        for (const deletedMessageId of deletedMessageIds) {
          viewerPanelRef.current?.clearSideChatSource(
            threadSessionId,
            deletedMessageId,
          );
        }
      }
    },
    [deleteTurn],
  );

  const cancelSessionTitleEdit = useCallback(() => {
    skipTitleCommitRef.current = true;
    setSessionTitleDraft(displaySessionTitle);
    setSessionTitleError(null);
    setSessionTitleEditing(false);
  }, [displaySessionTitle]);
  const commitSessionTitleEdit = useCallback(async () => {
    if (skipTitleCommitRef.current) {
      skipTitleCommitRef.current = false;
      return;
    }
    const next = sessionTitleDraft.trim();
    if (!next) {
      setSessionTitleDraft(displaySessionTitle);
      setSessionTitleEditing(false);
      return;
    }
    if (!canRenameSession || next === persistedSessionTitle) {
      setSessionTitleDraft(next || displaySessionTitle);
      setSessionTitleEditing(false);
      return;
    }
    setSessionTitleSaving(true);
    setSessionTitleError(null);
    try {
      await renameSessionTitle(next);
      setSessionTitleEditing(false);
    } catch (error) {
      console.error("Failed to rename session:", error);
      setSessionTitleError(t("Rename failed"));
      titleInputRef.current?.focus();
    } finally {
      setSessionTitleSaving(false);
    }
  }, [
    canRenameSession,
    displaySessionTitle,
    persistedSessionTitle,
    renameSessionTitle,
    sessionTitleDraft,
    t,
  ]);
  const handleSessionTitleKeyDown = useCallback(
    (event: KeyboardEvent<HTMLInputElement>) => {
      if (event.key === "Enter") {
        event.preventDefault();
        void commitSessionTitleEdit();
      } else if (event.key === "Escape") {
        event.preventDefault();
        cancelSessionTitleEdit();
      }
    },
    [cancelSessionTitleEdit, commitSessionTitleEdit],
  );
  const { ref: composerRef, height: composerHeight } =
    useMeasuredHeight<HTMLDivElement>();
  const researchValidation = useMemo(
    () => validateResearchConfig(researchConfig),
    [researchConfig],
  );
  const notebookReferenceGroups = useMemo(() => {
    const groups = new Map<string, { notebookName: string; count: number }>();
    selectedNotebookRecords.forEach((record) => {
      const existing = groups.get(record.notebookId);
      if (existing) {
        existing.count += 1;
      } else {
        groups.set(record.notebookId, {
          notebookName: record.notebookName,
          count: 1,
        });
      }
    });
    return Array.from(groups.entries()).map(([notebookId, value]) => ({
      notebookId,
      ...value,
    }));
  }, [selectedNotebookRecords]);
  const notebookReferencesPayload = useMemo(() => {
    const grouped = new Map<string, string[]>();
    selectedNotebookRecords.forEach((record) => {
      const current = grouped.get(record.notebookId) || [];
      current.push(record.id);
      grouped.set(record.notebookId, current);
    });
    return Array.from(grouped.entries()).map(([notebook_id, record_ids]) => ({
      notebook_id,
      record_ids,
    }));
  }, [selectedNotebookRecords]);
  const bookReferencesPayload = useMemo(
    () => selectedBooksToPayload(selectedBookReferences),
    [selectedBookReferences],
  );
  const readingReferencesPayload = useMemo(
    () => selectedReadingsToPayload(selectedReadingReferences),
    [selectedReadingReferences],
  );
  // Chat-history and imported-agent references are both just session ids and
  // share one backend field. Merge + de-dupe them here.
  const historyReferencesPayload = useMemo(
    () =>
      Array.from(
        new Set([
          ...selectedHistorySessions.map((session) => session.sessionId),
          ...selectedAgentSessions.map((session) => session.sessionId),
        ]),
      ),
    [selectedHistorySessions, selectedAgentSessions],
  );
  const questionNotebookReferencesPayload = useMemo(
    () => selectedQuestionEntries.map((entry) => entry.id),
    [selectedQuestionEntries],
  );
  const memoryReferencesPayload = useMemo(
    () => [...selectedMemoryFiles],
    [selectedMemoryFiles],
  );
  const { modalMessages: chatSaveMessages, payload: chatSavePayload } =
    useMemo(
      () =>
        buildConversationNotebookSave(state.messages, {
          source: "chat",
          fallbackTitle: "Chat Session",
          activeCapability: state.activeCapability,
          language: state.language,
          sessionId: state.sessionId,
        }),
      [
        state.activeCapability,
        state.language,
        state.messages,
        state.sessionId,
      ],
    );
  const lastMessage = state.messages[state.messages.length - 1];
  const {
    containerRef: messagesContainerRef,
    endRef: messagesEndRef,
    shouldAutoScrollRef,
    scrollToBottom,
    handleScroll: handleMessagesScroll,
  } = useChatAutoScroll({
    hasMessages,
    isStreaming: state.isStreaming,
    composerHeight,
    messageCount: state.messages.length,
    lastMessageContent: lastMessage?.content,
    lastEventCount: lastMessage?.events?.length,
  });

  // ─── Turn navigator ───
  // One tick per question the user asked, rendered in the transcript's
  // left gutter (see ``TurnNavigator``). The outline is derived from the
  // same visible-path walk the message list uses, so switching an edit
  // branch reshapes both together.
  const chatOutline = useMemo(
    () => buildChatOutline(state.messages, state.selectedBranches),
    [state.messages, state.selectedBranches],
  );
  /** Bring a question back on screen and mark where the user landed. */
  const jumpToTurn = useCallback(
    (key: string) => {
      const container = messagesContainerRef.current;
      // 56 px clears the scrollport's top fade so the bubble lands fully
      // opaque rather than half-dissolved under the mask.
      if (scrollToChatTurn(container, key, { topOffset: 56, flash: true })) {
        // Release the streaming pin: otherwise the next content delta snaps
        // the reader straight back to the bottom they just left.
        shouldAutoScrollRef.current = false;
      }
    },
    [messagesContainerRef, shouldAutoScrollRef],
  );

  const HANDLE_LOCATE_NOTICE = "This question has been solved before. Returned to the previous explanation.";

  const handleLocateSolvedQuestion = useCallback(
    (target: { sessionId: string; messageId?: string | number | null }) => {
      const sid = String(target.sessionId || "").trim();
      if (!sid) return;
      notify(t(HANDLE_LOCATE_NOTICE));
      if (state.sessionId === sid) {
        if (target.messageId !== null && target.messageId !== undefined && String(target.messageId).trim()) {
          shouldAutoScrollRef.current = false;
          setPendingLocateMessageId(target.messageId);
        }
        return;
      }
      setPendingConversationTarget({
        sessionId: sid,
        messageId: target.messageId ?? null,
      });
      shouldAutoScrollRef.current = false;
      router.push(scopedUrl(`${basePath}/${encodeURIComponent(sid)}`, state.workspaceId || ""));
    },
    [basePath, router, shouldAutoScrollRef, state.sessionId, state.workspaceId, t],
  );

  // 跨会话定位：目标会话加载完成后取回待定位消息 id（只消费一次）。
  useEffect(() => {
    if (!sessionIdParam || sessionLoading || !state.sessionId) return;
    if (state.sessionId !== sessionIdParam) return;
    const target = consumePendingConversationTarget(state.sessionId);
    if (
      target?.messageId !== null &&
      target?.messageId !== undefined &&
      String(target.messageId).trim()
    ) {
      shouldAutoScrollRef.current = false;
      setPendingLocateMessageId(target.messageId);
    }
  }, [sessionIdParam, sessionLoading, shouldAutoScrollRef, state.sessionId]);

  // 等消息 DOM 落地后滚动到回答并闪烁提示；懒加载内容让高度变化时再试。
  useEffect(() => {
    if (pendingLocateMessageId === null || pendingLocateMessageId === undefined) return;
    if (sessionLoading || state.isStreaming) return;
    const container = messagesContainerRef.current;
    if (!container) return;
    let attempts = 0;
    let timer: ReturnType<typeof setTimeout>;
    const attempt = () => {
      if (scrollToChatMessage(container, pendingLocateMessageId, { topOffset: 56, flash: true })) {
        setPendingLocateMessageId(null);
        return;
      }
      attempts += 1;
      if (attempts < 30) {
        timer = setTimeout(attempt, 150);
      } else {
        setPendingLocateMessageId(null);
      }
    };
    timer = setTimeout(attempt, 80);
    return () => clearTimeout(timer);
  }, [
    messagesContainerRef,
    pendingLocateMessageId,
    sessionLoading,
    state.isStreaming,
    state.messages.length,
  ]);
  /** Leave history and start following the live end of the turn again. */
  const resumeFollowingLatest = useCallback(() => {
    shouldAutoScrollRef.current = true;
    scrollToBottom("instant");
  }, [scrollToBottom, shouldAutoScrollRef]);

  /* A card waiting on the user is the one thing that MUST be on screen: the
     turn cannot continue until they act on it. Reading the question that
     precedes it normally scrolls up, which releases the streaming pin — so a
     quiz card would appear below the fold, under the composer, and the
     conversation looked stalled. Re-arm the pin and land on the card. */
  /* Two questions, and a mastery card answers them differently. It must be on
     screen — it is the learner's move — but it did not pause its turn, so
     their next message is a new turn, not a reply into a finished one. Hence
     the wider predicate for the pin and the pause-only one for routing. */
  const awaitingUserCard = hasPendingUserCard(lastMessage?.events);
  const awaitingUserReply = hasPendingAskUser(lastMessage?.events);
  // Read inside ``handleSend`` without adding a dependency that would rebuild
  // the callback (and so the composer) on every streamed event.
  const awaitingUserReplyRef = useRef(awaitingUserReply);
  awaitingUserReplyRef.current = awaitingUserReply;
  useEffect(() => {
    if (!awaitingUserCard) return;
    shouldAutoScrollRef.current = true;
    // One frame later: the card has to be laid out before the bottom it
    // defines exists.
    const frame = requestAnimationFrame(() => scrollToBottom("instant"));
    return () => cancelAnimationFrame(frame);
  }, [awaitingUserCard, scrollToBottom, shouldAutoScrollRef]);

  /* 含 3D 图/动画卡片的回答，滚到底会把卡片顶部顶出视口（用户实测：
     立方体上半个被裁掉）。回合结束后若最后一条消息里有可视化卡片，
     就把这条消息的顶部对到视口上方 12px，让整张卡从标题开始完整可见。 */
  useEffect(() => {
    if (state.isStreaming) return;
    const container = messagesContainerRef.current;
    if (!container) return;
    // 卡片是异步挂载 + canvas 首帧后才定高，单次对位会扑空：
    // 在 3 秒内多次尝试，第一次成功对位就停。
    let settled = false;
    const timers = [300, 800, 1500, 2400].map((delay) =>
      window.setTimeout(() => {
        if (settled) return;
        const cards = container.querySelectorAll<HTMLElement>(
          "[data-visualization-card], [data-diagram]",
        );
        const card = cards[cards.length - 1];
        if (!card) return;
        const cardRect = card.getBoundingClientRect();
        const scrollerRect = container.getBoundingClientRect();
        const top = cardRect.top - scrollerRect.top;
        const fullyVisible =
          top >= 8 && cardRect.bottom <= scrollerRect.bottom - 4;
        if (fullyVisible) {
          settled = true;
          return;
        }
        // 顶部被顶出、或卡片比视口还高：把卡片顶对齐到视口上方 12px。
        container.scrollTo({
          top: Math.max(0, container.scrollTop + top - 12),
          behavior: "instant" as ScrollBehavior,
        });
        shouldAutoScrollRef.current = false;
      }, delay),
    );
    return () => timers.forEach((t) => window.clearTimeout(t));
  }, [
    state.isStreaming,
    state.messages.length,
    messagesContainerRef,
    shouldAutoScrollRef,
  ]);

  // Deliberately does not catch. `CopyActionButton` renders 已复制 off this
  // promise resolving, so swallowing the failure here is what made the button
  // announce a success that never happened — to screen readers included.
  const copyAssistantMessage = useCallback(
    (content: string) => copyText(content),
    [],
  );
  /* ---- URL-driven session loading ---- */

  const navigateToHome = useCallback(() => {
    // basePath 即本域 chat 首页（workspace=/chat，tutor=/tutor/chat）；
    // 硬编码 "/chat" 会让 tutor 域跳回 workspace 再被 302 重定向，多一跳且丢 scope。
    router.replace(scopedUrl(basePath), { scroll: false });
  }, [router, basePath]);

  /** Abort in-flight load + navigate home. */
  const cancelSessionLoad = useCallback(() => {
    loadAbortRef.current?.abort();
    loadAbortRef.current = null;
    setSessionLoading(false);
    setSessionLoadFailed(false);
    navigateToHome();
  }, [navigateToHome]);

  /**
   * Shared helper: kick off a load. The user can cancel via the ✕ button.
   *
   * A session we already hold in memory is painted right away and refreshed
   * in the background — switching back to a conversation read earlier in this
   * visit costs nothing, and the overlay is reserved for the case where we
   * genuinely have nothing to show.
   *
   * The wait is bounded. A fetch that never settles used to leave the overlay
   * spinning forever with no way out but abandoning the conversation, and a
   * fetch that *failed* used to replace the URL with /chat — dropping the
   * session id, so a transient error read as "my history is gone". Both now
   * end in the same terminal, retryable state with the id still in the URL.
   */
  const startSessionLoad = useCallback(
    (sid: string) => {
      loadAbortRef.current?.abort();
      const ctrl = new AbortController();
      loadAbortRef.current = ctrl;
      const cached = showCachedSession(sid);
      setSessionLoading(!cached);
      setSessionLoadFailed(false);

      // Aborting is how the timeout stops waiting, so it has to be
      // distinguishable from the user's ✕ and from a newer load taking over:
      // those two own the resulting state, a timeout does not.
      let timedOut = false;
      const timeout = setTimeout(() => {
        timedOut = true;
        ctrl.abort();
      }, SESSION_LOAD_TIMEOUT_MS);

      void loadSession(sid, { signal: ctrl.signal, revalidate: cached })
        .then(() => {
          clearTimeout(timeout);
          if (!ctrl.signal.aborted) {
            loadAbortRef.current = null;
            setSessionLoading(false);
            // Settle at the bottom once the transcript is really laid out.
            // The layout-effect pin runs as the messages first render, when
            // lazily-loaded images (ChatMessages `loading="lazy"`) and the
            // `next/dynamic` capability viewers have not contributed their
            // heights yet, so its `scrollHeight` is short and the viewport
            // stops above the true bottom. One frame later those are in.
            //
            // Only on a cold open. A cached session is already painted at
            // the bottom and this resolves after a background revalidate —
            // re-arming there would yank a reader who had scrolled up.
            if (!cached) {
              shouldAutoScrollRef.current = true;
              requestAnimationFrame(() => {
                requestAnimationFrame(() => {
                  // A newer session may have superseded this one while the
                  // two frames elapsed; that load owns the viewport now.
                  if (!ctrl.signal.aborted) scrollToBottom("instant");
                });
              });
            }
          }
        })
        .catch(() => {
          clearTimeout(timeout);
          const surface = shouldSurfaceLoadFailure({
            aborted: ctrl.signal.aborted,
            timedOut,
            cached,
          });
          // A newer load (or the user's ✕) owns the state from here, and a
          // failed background refresh leaves the cached copy on screen.
          if (!surface) return;
          loadAbortRef.current = null;
          setSessionLoading(false);
          setSessionLoadFailed(true);
        });
    },
    [loadSession, showCachedSession, scrollToBottom, shouldAutoScrollRef],
  );

  const retrySessionLoad = useCallback(() => {
    if (sessionIdParam) startSessionLoad(sessionIdParam);
  }, [sessionIdParam, startSessionLoad]);

  // Initial mount — load the session from the URL.
  // Uses a ref-based flag so Strict Mode double-mount doesn't break the flow:
  // when React tears down + re-mounts in dev, we reset initialLoadRef in
  // cleanup so the second mount restarts the load cleanly. The abort is
  // deliberately OMITTED from cleanup — cancelSessionLoad handles
  // user-initiated cancellation.
  useEffect(() => {
    if (initialLoadRef.current) return;
    initialLoadRef.current = true;
    if (sessionIdParam) {
      startSessionLoad(sessionIdParam);
    } else {
      newSession({ workspaceId: requestedWorkspaceId });
    }
    return () => {
      initialLoadRef.current = false;
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // When URL param changes (sidebar navigation), load the corresponding session
  const prevWorkspaceParam = useRef(requestedWorkspaceId);
  useEffect(() => {
    if (prevWorkspaceParam.current === requestedWorkspaceId) return;
    prevWorkspaceParam.current = requestedWorkspaceId;
    if (!sessionIdParam && state.workspaceId !== requestedWorkspaceId) {
      newSession({ workspaceId: requestedWorkspaceId });
    }
  }, [requestedWorkspaceId, sessionIdParam, newSession, state.workspaceId]);

  const prevSessionIdParam = useRef(sessionIdParam);
  useEffect(() => {
    if (sessionIdParam === prevSessionIdParam.current) return;
    prevSessionIdParam.current = sessionIdParam;
    // Abort any in-flight session load from the previous param
    loadAbortRef.current?.abort();
    loadAbortRef.current = null;
    if (sessionIdParam) {
      if (sessionIdParam === state.sessionId) {
        setSessionLoading(false);
        setSessionLoadFailed(false);
        return;
      }
      startSessionLoad(sessionIdParam);
    } else {
      newSession({ workspaceId: requestedWorkspaceId });
      setSessionLoading(false);
      setSessionLoadFailed(false);
    }
  }, [sessionIdParam, startSessionLoad, newSession, state.sessionId, requestedWorkspaceId]);

  // When a new session_id is assigned by the server, update the URL
  useEffect(() => {
    if (
      state.sessionId &&
      !sessionIdParam &&
      state.sessionId !== entrySessionId.current
    ) {
      router.replace(scopedUrl(`${basePath}/${encodeURIComponent(state.sessionId)}`, state.workspaceId || ""), {
        scroll: false,
      });
    }
  }, [state.sessionId, state.workspaceId, sessionIdParam, router]);

  useEffect(() => {
    setActiveSessionId(state.sessionId || sessionIdParam || null);
  }, [state.sessionId, sessionIdParam, setActiveSessionId]);

  const refreshKnowledgeBases = useCallback(
    async (options?: { force?: boolean }) => {
      try {
        const list = await listKnowledgeBases({ force: options?.force });
        // 学生产品唯一形态:伙伴/智能体(subagent 类知识源,含 partner)一律
        // 不进知识源列表——看不到、用不到(2026-11-12 产品决定)。
        setKnowledgeBases(
          list.filter((kb) => kb.metadata?.type !== "subagent"),
        );
        setKnowledgeBasesLoaded(true);
      } catch {
        setKnowledgeBasesLoaded(false);
        setKnowledgeBases([]);
      }
    },
    [],
  );

  /* Load KBs.
   *
   * Switching sessions remounts this page (the session id is a route
   * segment), so these mount-time loads run again on every switch. They read
   * through the shared client cache rather than forcing a refetch: forcing
   * would put a handful of session-independent requests on the wire in
   * parallel with the session fetch itself, and they'd compete for the same
   * six connections — that, not the conversation's length, is what used to
   * make opening a chat feel slow. The focus/visibility listener below is
   * what keeps these values fresh. */
  useEffect(() => {
    void refreshKnowledgeBases();
  }, [refreshKnowledgeBases]);

  // A physical KB delete does not cascade into persisted session preferences.
  // Reconcile only after a successful fetch: an empty result then means every
  // KB was deleted, while a failed request must keep the existing selection.
  useEffect(() => {
    if (!knowledgeBasesLoaded) return;
    const selected = state.knowledgeBases;
    const pruned = selected.filter((name) => availableKbNames.has(name));
    if (pruned.length !== selected.length) setKBs(pruned);
  }, [availableKbNames, knowledgeBasesLoaded, state.knowledgeBases, setKBs]);

  const refreshUserEnabledTools = useCallback(
    async (options?: { force?: boolean }) => {
      try {
        const list = await getEnabledOptionalTools({ force: options?.force });
        setUserEnabledTools(list);
      } catch {
        setUserEnabledTools([]);
      }
    },
    [],
  );

  /* Load user tool prefs */
  useEffect(() => {
    void refreshUserEnabledTools();
  }, [refreshUserEnabledTools]);

  useEffect(() => {
    if (state.llmSelection || !activeLLMDefault) return;
    setLLMSelection(activeLLMDefault);
  }, [activeLLMDefault, setLLMSelection, state.llmSelection]);

  // 动画解题 / 可视化进入时自动切到快模型；想要更高质量可手动换回强推理模型。
  // math_animator 是独立 Manim 能力，子进程重、不需要强推理，同样要走快模型，
  // 否则重推理模型会先长时间思考拖慢画布出图（与 visualize 同源的问题）。
  // 切回普通讲题再进动画解题时会重新应用一次。用户之后仍可在模型菜单里改。
  useEffect(() => {
    if (typeof window === "undefined") return;
    const refresh = () => {
      void refreshKnowledgeBases({ force: true });
      void refreshLLMOptions({ force: true, background: true });
      // Picks up toggles the user changed in another tab (/settings#tools).
      invalidateEnabledOptionalToolsCache();
      void refreshUserEnabledTools({ force: true });
    };
    const refreshWhenVisible = () => {
      if (document.visibilityState === "visible") refresh();
    };
    window.addEventListener("focus", refresh);
    window.addEventListener("pageshow", refresh);
    document.addEventListener("visibilitychange", refreshWhenVisible);
    return () => {
      window.removeEventListener("focus", refresh);
      window.removeEventListener("pageshow", refresh);
      document.removeEventListener("visibilitychange", refreshWhenVisible);
    };
  }, [refreshKnowledgeBases, refreshLLMOptions, refreshUserEnabledTools]);

  /* Composer setup requested by the URL that opened this page. Runs once:
     from here on the composer is the user's to change. */
  useEffect(() => {
    if (typeof window === "undefined" || launchIntentAppliedRef.current) return;
    const intent = readChatLaunchIntent(window.location.search);
    // Capability identity is backend-owned. Do not resolve a deep link against
    // the temporary chat-only fallback while the catalog request is in flight.
    if (intent.capability !== null && isCapabilityCatalogLoading) return;
    launchIntentAppliedRef.current = true;
    if (intent.capability !== null) handleSelectCapability(intent.capability);
    else if (intent.tools.length) {
      const valid = intent.tools.filter((t): t is ToolName =>
        ALL_TOOLS.some((d) => d.name === t),
      );
      if (valid.length) setTools(Array.from(new Set(valid)));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isCapabilityCatalogLoading]);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      const t = e.target as Node;
      if (
        capMenuRef.current &&
        !capMenuRef.current.contains(t) &&
        capBtnRef.current &&
        !capBtnRef.current.contains(t)
      )
        setCapMenuOpen(false);
      if (
        spaceMenuRef.current &&
        !spaceMenuRef.current.contains(t) &&
        spaceBtnRef.current &&
        !spaceBtnRef.current.contains(t)
      )
        setSpaceMenuOpen(false);
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  // Keep state.enabledTools = (user's toggleable set) ∩ (capability's allowed
  // set). Re-runs when the user flips a toggle in /settings#tools or when
  // the active capability changes. The composer no longer owns this — the
  // /settings#tools page is the single switchboard.
  useEffect(() => {
    if (userEnabledTools === null) return;
    const allowed = new Set(activeCap.allowedTools);
    const next = userEnabledTools.filter((tool) =>
      allowed.has(tool as ToolName),
    );
    const current = state.enabledTools;
    const same =
      current.length === next.length &&
      current.every((tool, idx) => tool === next[idx]);
    if (!same) setTools(next);
  }, [activeCap.allowedTools, setTools, state.enabledTools, userEnabledTools]);

  /* ---- handlers ---- */

  const handleSelectCapability = useCallback(
    (value: string) => {
      const cap =
        capabilities.find((capability) => capability.value === value) ??
        capabilities[0] ??
        getChatCapability("");
      setCapability(cap.value || null);
      // Per-capability tool selection now derives from the user's saved
      // settings (/settings#tools) intersected with the capability's
      // allow-list.
      const baseline =
        userEnabledTools === null ? cap.allowedTools : userEnabledTools;
      const enabledToolsForCap = baseline.filter((tool) =>
        cap.allowedTools.includes(tool as ToolName),
      );
      setTools(enabledToolsForCap);
      // Switching capability invalidates any prior config confirmation —
      // the new capability has its own form that needs explicit confirm.
      setCapabilityConfigConfirmed(false);
      setCapMenuOpen(false);
      // Create mode only makes sense on the plain chat loop (`cap.value`
      // empty); any other mode drops it. Picking Create itself goes through
      // `setCreateTarget` → the tray's `onChange`, which calls back here
      // with `""` — a no-op for this guard.
      if (cap.value) setCreateTarget(null);
    },
    [capabilities, setCapability, setTools, setCreateTarget, userEnabledTools],
  );

  const fileToAttachment = fileToPendingAttachment;

  const showAttachmentError = useCallback((message: string) => {
    setAttachmentError(message);
    if (attachmentErrorTimer.current) {
      clearTimeout(attachmentErrorTimer.current);
    }
    attachmentErrorTimer.current = setTimeout(() => {
      setAttachmentError(null);
      attachmentErrorTimer.current = null;
    }, 4000);
  }, []);

  const filterAndReportFiles = useCallback(
    (files: File[]): File[] => {
      const { accepted, rejected } = selectAttachmentFiles(
        files,
        attachments.reduce((total, item) => total + (item.size ?? 0), 0),
        attachmentLimits,
      );
      if (rejected.length) {
        const first = rejected[0];
        let msg: string;
        if (first.reason === "too_large") {
          msg = t("File too large: {{name}}", { name: first.name });
        } else if (first.reason === "quota") {
          msg = t("Too many files, skipped some");
        } else {
          msg = t("Unsupported file type: {{name}}", { name: first.name });
        }
        showAttachmentError(msg);
      }
      return accepted;
    },
    [attachments, attachmentLimits, showAttachmentError, t],
  );

  const handlePaste = useCallback(
    async (event: React.ClipboardEvent) => {
      const items = Array.from(event.clipboardData.items);
      const files = items
        .filter((item) => item.kind === "file")
        .map((item) => item.getAsFile())
        .filter((f): f is File => f !== null);
      const images = files.filter((f) => classifyFile(f) === "image");
      // 复制图片粘贴：像拍摄/导入一样走「读题圈题 → 选哪道题 → 选解题方式」。
      // 只对「纯图片、无伴随文字」的情况接管；有文字说明时仍按普通图片附件处理，
      // 不打断用户已有的「贴图 + 一句话提问」习惯。
      if (files.length === 1 && images.length === 1 && !event.clipboardData.getData("text")) {
        event.preventDefault();
        try {
          const dataUrl = await normalizeImageFile(images[0]);
          setPastedImageSolve(dataUrl);
        } catch {
          // 解码失败（HEIC 等）回退为普通图片附件，仍能发出去。
          const accepted = filterAndReportFiles(files);
          if (!accepted.length) return;
          const next = await Promise.all(accepted.map(fileToAttachment));
          setAttachments((prev) => [...prev, ...next]);
        }
        return;
      }
      const accepted = filterAndReportFiles(files);
      if (!accepted.length) return;
      event.preventDefault();
      const next = await Promise.all(accepted.map(fileToAttachment));
      setAttachments((prev) => [...prev, ...next]);
    },
    [fileToAttachment, filterAndReportFiles],
  );

  const removeAttachment = useCallback((index: number) => {
    setAttachments((prev) => prev.filter((_, i) => i !== index));
  }, []);

  const handlePreviewPendingAttachment = useCallback(
    (index: number) => {
      const a = attachments[index];
      if (!a) return;
      setPreviewSource({
        filename: a.filename,
        mimeType: a.mimeType,
        type: a.type,
        base64: a.base64,
        size: a.size,
      });
    },
    [attachments],
  );

  // Fold all messages once per state.messages change to power the
  // SessionActivityPanel on the right (tools, KBs, space refs, attachments).
  const sessionActivity = useMemo(
    () =>
      buildSessionActivity(state.messages, {
        availableKbNames: knowledgeBasesLoaded ? availableKbNames : undefined,
      }),
    [state.messages, availableKbNames, knowledgeBasesLoaded],
  );

  // Context-window readout for the composer chip: the newest turn that was
  // actually measured. Walking newest-first is what keeps the number steady
  // while a new turn streams — the in-flight assistant message has no result
  // event yet, so the walk falls through to the last completed turn and the
  // chip flips exactly once, when the new measurement lands.
  const contextBudget = useContextBudget(state.messages);

  /**
   * Capability-config card rendered at the bottom of the Activity panel.
   *
   * Returns null for capabilities that don't need explicit configuration
   * (Chat / Solve) — the Activity panel falls back to its standard
   * sections (tools, KBs, space, attachments) plus the empty-state card.
   *
   * For Quiz / Animator / Visualize / Research, we wrap the matching bare
   * ConfigPanel in a `CapabilityConfigCard` that provides the header,
   * Confirm button, and validation-error display. The Confirm gate is
   * wired through `capabilityConfigConfirmed` / `handleConfirmCapabilityConfig`.
   */
  const capabilityConfigSection = useMemo(() => {
    if (!capabilityNeedsConfig) return null;
    if (isQuizMode) {
      return (
        <CapabilityConfigCard
          capability="deep_question"
          confirmed={capabilityConfigConfirmed}
          canConfirm={quizValidationErrors.length === 0}
          validationErrors={quizValidationErrors}
          onConfirm={handleConfirmCapabilityConfig}
        >
          <QuizConfigPanel
            value={quizConfig}
            onChange={handleChangeQuizConfig}
            uploadedPdf={quizPdf}
            onUploadPdf={handleUploadQuizPdf}
          />
        </CapabilityConfigCard>
      );
    }
    if (isVisualizeMode) {
      return (
        <CapabilityConfigCard
          capability="visualize"
          confirmed={capabilityConfigConfirmed}
          canConfirm
          showConfirm={Boolean(visualizeConfig.confirm_before_generate)}
          onConfirm={handleConfirmCapabilityConfig}
        >
          <VisualizeConfigPanel
            value={visualizeConfig}
            onChange={handleChangeVisualizeConfig}
          />
        </CapabilityConfigCard>
      );
    }
    // Research: forward validation errors so the user sees what's missing
    // before they hit Confirm. `canConfirm` only flips false when there's
    // an actual error (e.g. mode/depth not selected).
    const researchErrorMessages = Object.values(researchValidation.errors);
    return (
      <CapabilityConfigCard
        capability="deep_research"
        confirmed={capabilityConfigConfirmed}
        canConfirm={researchErrorMessages.length === 0}
        validationErrors={researchErrorMessages}
        onConfirm={handleConfirmCapabilityConfig}
      >
        <ResearchConfigPanel
          value={researchConfig}
          errors={researchValidation.errors}
          onChange={handleChangeResearchConfig}
        />
      </CapabilityConfigCard>
    );
  }, [
    capabilityNeedsConfig,
    isQuizMode,
    isVisualizeMode,
    capabilityConfigConfirmed,
    handleConfirmCapabilityConfig,
    quizConfig,
    quizValidationErrors,
    quizPdf,
    handleChangeQuizConfig,
    handleUploadQuizPdf,
    visualizeConfig,
    handleChangeVisualizeConfig,
    researchConfig,
    researchValidation.errors,
    handleChangeResearchConfig,
  ]);

  // Clicking an attachment (from the Activity home or from a chat message)
  // routes into the panel as a new file tab. It auto-opens and the
  // preference is persisted so a follow-up click feels instant.
  const handlePreviewMessageAttachment = useCallback((a: MessageAttachment) => {
    viewerPanelRef.current?.openFileTab(a);
  }, []);

  // Event-delegated link interception inside the messages container. When
  // the user clicks an http(s) link in an assistant message, we open it as
  // a Viewer tab instead of letting the browser navigate / open a new tab.
  // Cmd/ctrl/shift + click keep their standard meaning (open in browser).
  const handleMessagesClick = useCallback((event: React.MouseEvent) => {
    if (event.defaultPrevented) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
      return;
    if (event.button !== 0) return;
    const target = event.target as HTMLElement | null;
    if (!target) return;
    const anchor = target.closest<HTMLAnchorElement>("a[href]");
    if (!anchor) return;
    const href = anchor.getAttribute("href");
    if (!href) return;
    const pdf = citationPdf(href, window.location.origin, isTutor ? getActiveChildId() : undefined);
    if (pdf && viewerPanelRef.current) {
      event.preventDefault();
      viewerPanelRef.current.openFileTab(pdf);
      return;
    }
    if (!/^https?:\/\//i.test(href)) return;
    event.preventDefault();
    viewerPanelRef.current?.openWebTab(href);
  }, [isTutor]);

  const handleMessagesSelection = useCallback(() => {
    const container = messagesContainerRef.current;
    const selection = window.getSelection();
    if (
      !container ||
      !selection ||
      selection.isCollapsed ||
      !selection.rangeCount
    ) {
      setSelectedPassage(null);
      return;
    }
    const range = selection.getRangeAt(0);
    if (!container.contains(range.commonAncestorContainer)) {
      setSelectedPassage(null);
      return;
    }
    const text = textFromDomSelection(selection);
    // Only text inside a message: not the trace chrome around it.
    const inMessage = (node: Node | null) =>
      Boolean(
        (node instanceof HTMLElement ? node : node?.parentElement)?.closest(
          "[data-chat-message-id]",
        ),
      );
    if (text.length < 2 || !inMessage(selection.anchorNode) || !inMessage(selection.focusNode)) {
      setSelectedPassage(null);
      return;
    }
    const rects = range.getClientRects();
    const rect =
      rects.length > 0
        ? rects[rects.length - 1]
        : range.getBoundingClientRect();
    // The selection may span messages; the anchor is where the learner
    // started, so that is the message the follow-up is filed under.
    const anchorElement =
      selection.anchorNode instanceof HTMLElement
        ? selection.anchorNode
        : selection.anchorNode?.parentElement;
    const rawMessageId =
      anchorElement
        ?.closest("[data-chat-message-id]")
        ?.getAttribute("data-chat-message-id") ?? "";
    const messageId = /^-?\d+$/.test(rawMessageId)
      ? Number(rawMessageId) > 0
        ? Number(rawMessageId)
        : null
      : rawMessageId || null;
    setSelectedPassage({
      text,
      anchor: { left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom },
      messageId,
    });
  }, [messagesContainerRef]);

  const dismissSelectedPassage = useCallback(() => {
    setSelectedPassage(null);
    window.getSelection()?.removeAllRanges();
  }, []);

  // The actions follow the selection: they go when it is cleared from
  // anywhere (a click outside the transcript never reaches the handler
  // above), and move with it when the transcript scrolls.
  const passageShown = selectedPassage !== null;
  useEffect(() => {
    if (!passageShown) return;
    const onSelectionChange = () => {
      if (window.getSelection()?.isCollapsed ?? true) setSelectedPassage(null);
    };
    document.addEventListener("selectionchange", onSelectionChange);
    window.addEventListener("scroll", handleMessagesSelection, true);
    return () => {
      document.removeEventListener("selectionchange", onSelectionChange);
      window.removeEventListener("scroll", handleMessagesSelection, true);
    };
  }, [passageShown, handleMessagesSelection]);

  // "Add to chat": the passage rides the next message as a quote.
  const addSelectedPassageToChat = useCallback(() => {
    const quote = selectedPassage ? quoteAttachment(selectedPassage.text) : null;
    if (quote) {
      setAttachments((prev) =>
        prev.some((item) => isQuoteAttachment(item) && item.text === quote.text)
          ? prev
          : [...prev, quote],
      );
      focusComposerRef.current?.();
    }
    dismissSelectedPassage();
  }, [dismissSelectedPassage, selectedPassage]);

  const askAboutSelectedPassage = useCallback(
    (responder: SideChatResponder) => {
      if (selectedPassage) {
        viewerPanelRef.current?.openSideChatTab({
          responder,
          quote: selectedPassage.text,
          sourceMessageId: selectedPassage.messageId,
        });
      }
      dismissSelectedPassage();
    },
    [dismissSelectedPassage, selectedPassage],
  );

  const handleMessagesCopy = useCallback(
    (event: React.ClipboardEvent<HTMLDivElement>) => {
      const selection = window.getSelection();
      const container = messagesContainerRef.current;
      if (!selection || !container || selection.isCollapsed) return;
      if (
        !selection.rangeCount ||
        !container.contains(selection.getRangeAt(0).commonAncestorContainer)
      ) {
        return;
      }
      const remapped = textFromDomSelection(selection);
      const raw = normalizeSelectedText(selection.toString());
      if (!remapped || remapped === raw) return;
      event.clipboardData.setData("text/plain", remapped);
      event.preventDefault();
    },
    [messagesContainerRef],
  );

  const handleClosePreview = useCallback(() => {
    setPreviewSource(null);
  }, []);

  const handleDragEnter = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    dragCounter.current += 1;
    if (e.dataTransfer.types.includes("Files")) setDragging(true);
  }, []);

  const handleDragLeave = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    dragCounter.current -= 1;
    if (dragCounter.current === 0) setDragging(false);
  }, []);

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
  }, []);

  const handleDrop = useCallback(
    async (e: React.DragEvent) => {
      e.preventDefault();
      e.stopPropagation();
      setDragging(false);
      dragCounter.current = 0;
      const accepted = filterAndReportFiles(Array.from(e.dataTransfer.files));
      if (!accepted.length) return;
      const next = await Promise.all(accepted.map(fileToAttachment));
      setAttachments((prev) => [...prev, ...next]);
    },
    [fileToAttachment, filterAndReportFiles],
  );

  const handleAddFiles = useCallback(
    async (files: File[]) => {
      const accepted = filterAndReportFiles(files);
      if (!accepted.length) return;
      const next = await Promise.all(accepted.map(fileToAttachment));
      setAttachments((prev) => [...prev, ...next]);
    },
    [fileToAttachment, filterAndReportFiles],
  );

  // Connected subagents are stored as ``type: subagent`` KBs. Derive the
  // selected one before the send callback so the callback can depend on the
  // current selection instead of capturing an undeclared-later value.
  const agentNameSet = useMemo(
    () =>
      new Set(
        knowledgeBases
          .filter((kb) => kb.metadata?.type === "subagent" && kb.metadata?.agent_kind !== "partner")
          .map((kb) => kb.name),
      ),
    [knowledgeBases],
  );
  const selectedAgent = useMemo(
    () => state.knowledgeBases.find((name) => agentNameSet.has(name)) ?? null,
    [state.knowledgeBases, agentNameSet],
  );
  // How many times DeepTutor may consult the selected agent this turn. Seeded
  // from the configured default; the composer's stepper overrides it per turn.
  const [subagentBudget, setSubagentBudget] = useState<number | null>(null);
  const [selectedPartner, setSelectedPartner] = useState<string | null>(null);
  const [selectedPartnerGroup, setSelectedPartnerGroup] = useState<string | null>(null);
  // Who answers instead of DeepTutor. The conversation holds it, so a
  // hand-over lasts until the learner takes it back, survives the draft
  // becoming a session, and never follows them to another chat.
  const answerBy = state.answerBy;

  useEffect(() => {
    void getSubagentSettings()
      .then((settings) => setSubagentBudget(settings.consult_budget))
      .catch(() => undefined);
  }, []);

  // A finished turn taken back into the composer. What is sent next is a new
  // attempt at that turn — a sibling under the same parent, so the earlier
  // attempt stays as a version to switch back to — sent with whatever the
  // composer holds now, edits and all.
  const [retryingTurn, setRetryingTurn] = useState<{
    sessionKey: string;
    parentMessageId: number | null;
  } | null>(null);
  const retrying =
    retryingTurn?.sessionKey === state.sessionKey ? retryingTurn : null;
  const handleRetryTurn = useCallback(
    (user: {
      content: string;
      parentMessageId?: number | null;
      attachments?: { type?: string; base64?: string; extracted_text?: string }[];
    }) => {
      setRetryingTurn({
        sessionKey: state.sessionKey,
        parentMessageId: user.parentMessageId ?? null,
      });
      // Quotes are text and come back with it; files have to be added again.
      const quotes = (user.attachments ?? [])
        .filter(isQuoteAttachment)
        .map((item) => quoteAttachment(quoteText(item)))
        .filter((item): item is QuotePendingAttachment => item !== null);
      setAttachments((prev) => [
        ...prev.filter((item) => !isQuoteAttachment(item)),
        ...quotes,
      ]);
      prefillInputRef.current?.(user.content);
      focusComposerRef.current?.();
    },
    [state.sessionKey],
  );

  const latestSubmitScope=useRef("");
  latestSubmitScope.current=JSON.stringify([getActiveChildId(),state.sessionKey,state.sessionId,draftTaskIds]);
  const handleSend = useCallback(
    async (content: string) => {
      const capturedScope = latestSubmitScope.current;
      const capturedOwner = getActiveChildId();
      const current = () => capturedOwner === getActiveChildId() && capturedScope === latestSubmitScope.current;
      // An existing session saves its selector before the next turn starts.
      // The composer may be used immediately after changing the dropdown.
      if (!(await waitForReplyLanguageSave(
        replyLanguageSaveRef.current?.key === state.sessionKey
          ? replyLanguageSaveRef.current.pending
          : null,
        content,
        () => {},
      ))) return false;
      if (!current()) return false;
      // A turn paused on a question: what the user typed is their answer, not
      // a new message. Routing it here means the card is one way to answer,
      // not the only one — and a card that never rendered no longer strands
      // the learner with a turn they can only cancel.
      if (awaitingUserReplyRef.current) {
        if (!content.trim()) return false;
        try {
          if (await submitUserReply({ text: content })) return current();
        } catch {
          notify(t(COMMAND_CONFIRMATION_FAILED), { tone: "error" });
          return false;
        }
        notify(t(REPLY_SENT_AS_NEW_MESSAGE));
      }
      if (
        (!content &&
          !attachments.length &&
          !selectedBookReferences.length &&
          !selectedReadingReferences.length &&
          !selectedNotebookRecords.length &&
          !selectedHistorySessions.length &&
          !selectedQuestionEntries.length &&
          !selectedMemoryFiles.length)
      )
        return false;

      // Avoid creating an empty history entry when an offline learner sends a draft.
      if (isTutor && !state.isStreaming) {
        const settings = await fetch("/api/settings", { cache: "no-store", signal: AbortSignal.timeout(3000) })
          .then(response => response.ok ? response.json() : null)
          .catch(() => null);
        if (!current()) return false;
        const llm = settings?.catalog?.services?.llm;
        setBlockedDraft(Boolean(llm && !llm.active_profile_id));
        if (llm && !llm.active_profile_id) return false;
      }

      const quizPrompt = content.trim().toLowerCase();
      const isPlaceholderQuizPrompt = new Set([
        "开始",
        "开始生成",
        "生成",
        "生成题目",
        "start",
        "generate",
      ]).has(quizPrompt);
      const hasQuizSource = Boolean(content.trim()) && !isPlaceholderQuizPrompt;
      if (
        isQuizMode &&
        quizConfig.mode === "custom" &&
        !hasQuizSource &&
        !attachments.length &&
        !selectedBookReferences.length &&
        !selectedNotebookRecords.length &&
        !selectedHistorySessions.length &&
        !selectedQuestionEntries.length &&
        !selectedMemoryFiles.length
      ) {
        setQuizValidationErrors([
          t(
            "Please provide a topic, for example: generate questions about limits.",
          ),
        ]);
        ensureActivityPanelOpen();
        return false;
      }

      let extraAttachments = attachments.map(toOutgoingAttachment);
      let config: Record<string, unknown> | undefined;

      if (isQuizMode) {
        config = buildQuizWSConfig(quizConfig);
        if (quizConfig.mode === "mimic" && quizPdf) {
          const b64 = extractBase64FromDataUrl(
            await readFileAsDataUrl(quizPdf),
          );
          extraAttachments = [
            ...extraAttachments,
            {
              type: "pdf",
              filename: quizPdf.name,
              base64: b64,
              mime_type: "application/pdf",
            },
          ];
        }
      }
      if (isVisualizeMode) config = buildVisualizeWSConfig(visualizeConfig);
      if (isResearchMode) {
        if (!researchValidation.valid) return false;
        config = buildResearchWSConfig(researchConfig);
      }
      // When a connected agent is selected, carry the per-turn consult budget
      // (how many times DeepTutor may ask it) so the subagent capability uses it.
      if (selectedAgent && subagentBudget) {
        config = { ...(config ?? {}), subagent_consult_budget: subagentBudget };
      }
      // 学生专属产品:每轮对话都携带 K12 学生辅导纪律(config_overrides.k12_tutor
      // → capability 的学段语域 + 反抄答案红线 + 泄答检测台账)。
      // 2026-11-21 memory 接入:child_id 让系统块能按档案注入"这个孩子"的错题画像
      // （错因分布/常错知识点/最近错题），多档案家庭互不污染。
      config = { ...(config ?? {}), k12_tutor: true, child_id: getActiveChildId() };
      const lesson = materialLessonRef.current;
      if (lesson && lesson.owner === getActiveChildId() && lesson.text === content.trim() &&
          Date.now() - lesson.at < 120000) {
        config = { ...config, teaching_source: lesson.source, teaching_point: lesson.point,
          ...(lesson.micro && solveLive.current.capability === "video_lesson"
            ? {lesson_mode: "personal_micro_lesson", card_id: lesson.point} : {}) };
      }
      if (handoffSubjectRef.current) {
        config = { ...(config ?? {}), subject: handoffSubjectRef.current };
      }
      if (handoffGradeBandRef.current) {
        config = { ...(config ?? {}), grade_band: handoffGradeBandRef.current };
      }
      if (selectedPartner) config = { ...(config ?? {}), consult_partner_id: selectedPartner };
      if (selectedPartnerGroup) config = { ...(config ?? {}), partner_discussion_group_id: selectedPartnerGroup };
      config = { ...(config ?? {}),
        _resource_reuse: resourceReuse.policy,
        _persistent_knowledge_bases: retainedKnowledgeBases(state.knowledgeBases, agentNameSet, resourceReuse.policy),
      };

      if (!state.sessionId && draftTaskIds.length) {
        config = { ...(config ?? {}), linked_task_ids: draftTaskIds };
      }
      const memoryPayload = [...memoryReferencesPayload];
      const messageContent =
        content ||
        (selectedNotebookRecords.length ||
        selectedBookReferences.length ||
        selectedReadingReferences.length ||
        selectedHistorySessions.length ||
        selectedAgentSessions.length ||
        selectedQuestionEntries.length ||
        memoryPayload.length
          ? t("Please use the selected context to help with this request.")
          : "") ||
        (attachments.some((a) => a.type === "image")
          ? t("Please analyze the attached image(s).")
          : "");
      // Persona is NOT passed per-call here: it is a session-level
      // preference (state.personaSelection) that sendMessage resolves and
      // sends with every turn.
      const send: Parameters<typeof sendMessage> = [
        messageContent,
        extraAttachments,
        config,
        notebookReferencesPayload,
        historyReferencesPayload,
        {
          targetKey: state.sessionKey,
          bookReferences: bookReferencesPayload,
          readingReferences: readingReferencesPayload,
          ...(handoffToolsRef.current ? { enabledTools: handoffToolsRef.current } : {}),
          ...(retrying && !state.isStreaming
            ? { parentMessageId: retrying.parentMessageId }
            : {}),
        },
        questionNotebookReferencesPayload,
        undefined,
        memoryPayload,
      ];
      if (!current()) return false;
      if (state.isStreaming) {
        // Sent while a turn runs: it waits its turn. Plain words can steer
        // the running turn at its next step; anything carrying attachments,
        // references or another mode is a turn of its own.
        const plainWords =
          Boolean(content.trim()) &&
          extraAttachments.length === 0 &&
          !selectedBookReferences.length &&
          !selectedReadingReferences.length &&
          !selectedNotebookRecords.length &&
          !selectedHistorySessions.length &&
          !selectedAgentSessions.length &&
          !selectedQuestionEntries.length &&
          !selectedMemoryFiles.length &&
          !isQuizMode &&
          !isVisualizeMode &&
          !isResearchMode &&
          !selectedPartner &&
          !selectedPartnerGroup;
        if (queueMessage(messageContent, send, plainWords, state.sessionKey) === false) return false;
      } else {
        if (await sendMessage(...send) === false || !current()) return false;
        setRetryingTurn(null);
      }
      // 交接工具面只管这一轮：下一句提问要回到会话原本的工具设置。
      handoffToolsRef.current = null;
      handoffSubjectRef.current = "";
      handoffGradeBandRef.current = "";
      materialLessonRef.current = null;
      setKBs(retainedKnowledgeBases(state.knowledgeBases, agentNameSet, resourceReuse.policy));
      if (!resourceReuse.policy.persona) setPersonaSelection("");
      setResourceSelection({skills: resourceReuse.policy.skills ? state.resourceSelection.skills : [], mcp: resourceReuse.policy.mcp ? state.resourceSelection.mcp : []});
      shouldAutoScrollRef.current = true;
      if (!resourceReuse.policy.partner) setSelectedPartner(null);
      if (!resourceReuse.policy.partner_group) setSelectedPartnerGroup(null);
      // A quote belongs to the message it was sent with, whatever the policy.
      setAttachments((prev) =>
        prev.filter((a) => !attachments.includes(a) || (resourceReuse.policy.attachments && !isQuoteAttachment(a))),
      );
      if (!resourceReuse.policy.books) setSelectedBookReferences([]);
      if (!resourceReuse.policy.reading) setSelectedReadingReferences([]);
      if (!resourceReuse.policy.notebooks) setSelectedNotebookRecords([]);
      if (!resourceReuse.policy.chat_history) setSelectedHistorySessions([]);
      if (!resourceReuse.policy.my_agents) setSelectedAgentSessions([]);
      if (!resourceReuse.policy.question_bank) setSelectedQuestionEntries([]);
      if (!resourceReuse.policy.memory) setSelectedMemoryFiles([]);
    },
    [
      draftTaskIds, state.sessionId, resourceReuse, state.knowledgeBases, state.resourceSelection, agentNameSet, setKBs, setPersonaSelection, setResourceSelection,
      attachments,
      bookReferencesPayload,
      readingReferencesPayload,
      historyReferencesPayload,
      isQuizMode,
      isResearchMode,
      isVisualizeMode,
      memoryReferencesPayload,
      notebookReferencesPayload,
      questionNotebookReferencesPayload,
      quizConfig,
      quizPdf,
      researchConfig,
      researchValidation,
      ensureActivityPanelOpen,
      selectedAgent,
      selectedHistorySessions.length,
      selectedAgentSessions.length,
      selectedMemoryFiles.length,
      selectedBookReferences.length,
      selectedReadingReferences.length,
      selectedNotebookRecords.length,
      selectedQuestionEntries.length,
      isTutor,
      sendMessage,
      queueMessage,
      retrying,
      shouldAutoScrollRef,
      state.isStreaming,
      state.sessionKey,
      subagentBudget,
      selectedPartnerGroup,
      selectedPartner,
      submitUserReply,
      t,
      visualizeConfig,
    ],
  );

  /**
   * 对话讲完再用动画讲一遍：同一会话里发一条一次性的轮次。
   * 不切会话模式，下一句仍回到原来的讲题模式；题目原图一起带上，
   * 避免模型只能凭文字重画。
   *
   * 两条路径按是否传 renderMode 分流：
   * - 「动画再讲」按钮（不传 renderMode）→ 走独立 math_animator 能力
   *   （真正的 Manim 动画），享受同题缓存 + 渐进式秒出预览。auto 档
   *   visualize 不路由 Manim，若仍走 visualize 会退回静态图，与文案错配。
   * - 结果卡「换一种」下拉（传 renderMode）→ 走 visualize 指定渲染器，
   *   是一次性覆盖，不写回默认偏好。
   */
  const sendFollowup = useMemo(
    () => guardFollowups(sendMessage),
    [sendMessage, requestedWorkspaceId, state.sessionId, state.sessionKey, state.isStreaming],
  );
  const handleExplainAgainAnimated = useCallback(
    (
      question: string,
      attachments: MessageAttachment[],
      /** 结果卡“换一种”传具体渲染器；不传则“动画再讲”走 math_animator */
      renderMode?: string,
      /** GeoGebra 等渲染器运行时失败后回传的失败记录，重跑时交给模型修正 */
      feedback?: string,
    ) => {
      const images = problemImages(attachments);
      const text = images.length ? imageFollowup(question,images) : visibleQuestionText(question.trim());
      if (!text || state.isStreaming) return;
      const instruction = renderMode
        ? "请把这道题再讲一遍，重点把关键变化讲清楚。"
        : "请用动画把这道题再讲一遍，重点把关键变化动起来。";
      // 不传 renderMode → 真正的 Manim 动画（math_animator，有缓存+秒出预览）。
      if (!renderMode) {
        sendFollowup(
          `${instruction}\n题目：${text}`,
          images,
          {
            output_mode: "video",
            quality: visualizeConfig.quality,
            style_hint: visualizeConfig.style_hint.trim(),
            k12_tutor: true,
            child_id: getActiveChildId(),
          },
          undefined,
          undefined,
          {
            capability: "math_animator",
            enabledTools: [],
          },
        );
        shouldAutoScrollRef.current = true;
        return;
      }
      // 传 renderMode → visualize 指定渲染器（含 manim_video/manim_image）。
      sendFollowup(
        buildSolvePrompt("visualize", { text }),
        images,
        {
          ...buildVisualizeWSConfig({
            ...visualizeConfig,
            render_mode: renderMode,
          }),
          ...(feedback?.trim()
            ? { previous_errors: feedback.trim().slice(0, 2000) }
            : {}),
          k12_tutor: true,
          child_id: getActiveChildId(),
        },
        undefined,
        undefined,
        {
          capability: "visualize",
          enabledTools: [],
        },
      );
      shouldAutoScrollRef.current = true;
    },
    [sendFollowup, shouldAutoScrollRef, state.isStreaming, visualizeConfig],
  );

  // Video generation reads this turn's figure, not earlier attachments.
  const imageRequest=useRef<AbortController|null>(null);
  useEffect(()=>()=>{imageRequest.current?.abort();imageRequest.current=null},[state.sessionKey,state.sessionId,state.isStreaming]);
  const handleGenerateVideoLesson = useCallback(
    async (question: string, attachments: MessageAttachment[]) => {
      if (state.isStreaming || imageRequest.current) return;
      const images = problemImages(attachments);
      if (images.length > 1) {
        showAttachmentError("视频解题一次只读取一张题图，请裁出这道题的完整题面后重新发送。");
        return;
      }
      if (images.length && !images[0].base64 && !images[0].url?.startsWith("data:image/")) {
        const controller=new AbortController();
        imageRequest.current=controller;
        const owner=getActiveChildId(), workspace=activeWorkspaceId();
        const timer=window.setTimeout(()=>controller.abort(),15000);
        try {
          const data=await readLessonImage(images[0].url || "",state.sessionId || "",workspace,controller.signal);
          if(imageRequest.current!==controller || owner!==getActiveChildId() || workspace!==activeWorkspaceId())return;
          images[0]={...images[0],...data,url:undefined};
        } catch {
          if(imageRequest.current===controller)showAttachmentError("原题图片加载失败，请检查图片是否可打开，或重新上传后再试。");
          return;
        } finally {
          window.clearTimeout(timer);
          if(imageRequest.current===controller)imageRequest.current=null;
        }
      }
      const text = images.length ? imageFollowup(question,images) : visibleQuestionText(question.trim()) || question.trim();
      if (!text && !images.length) return;
      sendFollowup(
        buildSolvePrompt("video_lesson", { text: text || "请根据所附原题图片讲解" }),
        images.length ? images : undefined,
        { k12_tutor: true, child_id: getActiveChildId() },
        undefined,
        undefined,
        { capability: "video_lesson", enabledTools: [] },
      );
      shouldAutoScrollRef.current = true;
    },
    [sendFollowup, showAttachmentError, shouldAutoScrollRef, state.isStreaming, state.sessionId],
  );

  /**
   * 画图讲的结论是同一轮模型算的，复杂几何/角度题可能算错（2026-12-07
   * 初一角度题：图里写 70°，结论却改口 20°）。这里把同一道题交给
   * deep_solve 重新算，走已有的双模型验证卡，给学生一个可核对的答案。
   */
  const handleCheckVisualization = useCallback(
    (question: string, attachments: MessageAttachment[]) => {
      const raw = question.trim();
      if (!raw || state.isStreaming) return;
      // 画图讲的用户消息里带着整段读图提示；核对答案只需要真题面，
      // 避免把“请用图示/动画”再喂给讲题链路。
      const images = problemImages(attachments);
      const text = images.length ? imageFollowup(raw,images) : visibleQuestionText(raw);
      if (!text) return;
      sendFollowup(
        `请一步一步讲这道题，并核对答案：\n题目：${text}`,
        images,
        { k12_tutor: true, child_id: getActiveChildId() },
        undefined,
        undefined,
        { capability: "deep_solve", enabledTools: [] },
      );
      shouldAutoScrollRef.current = true;
    },
    [sendFollowup, shouldAutoScrollRef, state.isStreaming],
  );

  const teachingFlags = useFeatureFlags();
  const teaching = useTeachingSession({
    messages: teachingMessages, scope: JSON.stringify([state.sessionId || state.sessionKey,activeCap.value,draftTaskIds]),
    busy:state.isStreaming,
    enabled:isTutor && !sessionLoading && !awaitingUserReplyRef.current &&
      !isQuizMode && !isResearchMode && !attachments.length &&
      !selectedBookReferences.length && !selectedReadingReferences.length &&
      !selectedNotebookRecords.length && !selectedHistorySessions.length &&
      !selectedAgentSessions.length && !selectedQuestionEntries.length && !selectedMemoryFiles.length,
    video:teachingFlags.problemVideoLessonUi, cancel:cancelStreamingTurn,
    tool:(kind,q,images)=>{
      if(kind==="draw")return handleExplainAgainAnimated(q,images,"auto");
      if(kind==="video")return handleGenerateVideoLesson(q,images);
      sendMessage(q,problemImages(images),{k12_tutor:true,child_id:getActiveChildId()},
        undefined,undefined,{capability:"chat",enabledTools:[]});
      shouldAutoScrollRef.current=true;
    }
  });

  const handleConfirmOutline = useCallback(
    (
      outline: OutlineItem[],
      _topic: string,
      originalConfig?: Record<string, unknown> | null,
      originalSnapshot?: MessageRequestSnapshot | null,
    ) => {
      const config: Record<string, unknown> = {
        ...(originalConfig ?? {
          mode: researchConfig.mode,
          depth: researchConfig.depth,
        }),
        confirmed_outline: outline,
      };
      const requestSnapshotOverride: MessageRequestSnapshot | undefined =
        originalSnapshot
          ? {
              ...originalSnapshot,
              content: _topic,
              capability: "deep_research",
              config,
            }
          : undefined;
      sendMessage(
        _topic,
        originalSnapshot?.attachments ?? [],
        config,
        originalSnapshot?.notebookReferences,
        originalSnapshot?.historyReferences,
        {
          displayUserMessage: false,
          persistUserMessage: false,
          requestSnapshotOverride,
          bookReferences: originalSnapshot?.bookReferences,
          readingReferences: originalSnapshot?.readingReferences,
        },
        originalSnapshot?.questionNotebookReferences,
        originalSnapshot?.persona,
        originalSnapshot?.memoryReferences,
      );
      shouldAutoScrollRef.current = true;
    },
    [researchConfig, sendMessage, shouldAutoScrollRef],
  );

  // Answering a mastery card starts the next turn rather than resuming a
  // paused one: posing the question ended its turn. The learner's pick is the
  // message (a bare "C" reads fine directly under the card that offered it),
  // and ``masteryAnswer`` tells the backend which question it settles so the
  // engine has the answer committed before the tutor reads anything.
  const answerMasteryQuestion = useCallback(
    (answer: { questionId: string; text: string; answers?: Array<{ questionId: string; text: string }> }) => {
      const text = answer.text.trim();
      // One live turn per path: submitting into a running one is refused, and
      // ``false`` reopens the card rather than surfacing that refusal.
      if (!text || state.isStreaming) return false;
      sendMessage(
        text,
        undefined,
        undefined,
        undefined,
        undefined,
        {
          masteryAnswer: {
            question_id: answer.questionId,
            text,
            ...(answer.answers ? { answers: Object.fromEntries(answer.answers.map((item) => [item.questionId, item.text])) } : {}),
          },
        },
      );
      shouldAutoScrollRef.current = true;
      return true;
    },
    [sendMessage, shouldAutoScrollRef, state.isStreaming],
  );

  // Declining one is the same kind of move, and has to be a turn for the same
  // reason: the engine holds one open question per path, so a question left
  // open is the one the tutor's next ``mastery_quiz`` re-presents. The message
  // says out loud what the learner did, so the transcript still reads.
  const skipMasteryQuestion = useCallback(
    (questionId: string) => {
      if (!questionId || state.isStreaming) return false;
      sendMessage(
        t("Let's skip this question."),
        undefined,
        undefined,
        undefined,
        undefined,
        { masterySkip: { question_id: questionId } },
      );
      shouldAutoScrollRef.current = true;
      return true;
    },
    [sendMessage, shouldAutoScrollRef, state.isStreaming, t],
  );

  const handleRegenerateMessage = useCallback(() => {
    regenerateLastMessage();
  }, [regenerateLastMessage]);

  const handleResendMessage = useCallback(() => {
    resendLastMessage();
  }, [resendLastMessage]);

  const handleToggleKB = useCallback(
    (name: string) => {
      const current = state.knowledgeBases;
      const providerOf = (kbName: string) => {
        const kb = knowledgeBases.find((item) => knowledgeBaseRef(item) === kbName);
        return kb?.metadata?.rag_provider || kb?.statistics?.rag_provider || "";
      };
      const selectingOss = providerOf(name) === "pageindex-oss";
      setKBs(
        current.includes(name)
          ? current.filter((kb) => kb !== name)
          : [
              ...(selectingOss
                ? current.filter((kb) => providerOf(kb) !== "pageindex-oss")
                : current),
              name,
            ],
      );
    },
    [knowledgeBases, setKBs, state.knowledgeBases],
  );

  // Real knowledge bases and connected subagents render as separate composer
  // controls even though both travel through the knowledge_bases request path.
  const kbOptions = useMemo(
    () => knowledgeBases.filter((kb) => kb.metadata?.type !== "subagent"),
    [knowledgeBases],
  );
  const agentOptions = useMemo(
    () =>
      knowledgeBases
        .filter((kb) => kb.metadata?.type === "subagent" && kb.metadata?.agent_kind !== "partner")
        .map((kb) => ({ name: kb.name, kind: kb.metadata?.agent_kind })),
    [knowledgeBases],
  );
  const selectedKbOnly = useMemo(
    () => state.knowledgeBases.filter((n) => !agentNameSet.has(n)),
    [state.knowledgeBases, agentNameSet],
  );
  const handleSelectAgent = useCallback(
    (name: string | null) => {
      // Single-select: clear any selected agent, then set the new one (if any).
      const withoutAgents = state.knowledgeBases.filter(
        (n) => !agentNameSet.has(n),
      );
      setKBs(name ? [...withoutAgents, name] : withoutAgents);
    },
    [setKBs, state.knowledgeBases, agentNameSet],
  );
  // Asking someone and handing the turn to someone exclude each other, and
  // so do the three ways of asking: one helper per turn.
  const handleSelectPartnerGroup = useCallback((id: string | null) => {
    setSelectedPartnerGroup(id);
    if (id) { setSelectedPartner(null); handleSelectAgent(null); setAnswerBy(null); }
  }, [handleSelectAgent, setAnswerBy]);
  const handleSelectPartner = useCallback((id: string | null) => {
    setSelectedPartner(id);
    if (id) { setSelectedPartnerGroup(null); handleSelectAgent(null); setAnswerBy(null); }
  }, [handleSelectAgent, setAnswerBy]);
  const handleAnswerBy = useCallback((value: string | null) => {
    setAnswerBy(value);
    if (value) { setSelectedPartner(null); setSelectedPartnerGroup(null); handleSelectAgent(null); }
  }, [handleSelectAgent, setAnswerBy]);

  // Honor `?agent=<name>` once its connection KB has loaded: preselect it so a
  // partner opened from the partner list starts the chat already targeting it.
  useEffect(() => {
    if (agentPreselectDoneRef.current) return;
    const name = pendingAgentRef.current;
    if (!name || !agentNameSet.has(name)) return;
    agentPreselectDoneRef.current = true;
    handleSelectAgent(name);
  }, [agentNameSet, handleSelectAgent]);
  const handleSelectNotebookPicker = useCallback(() => {
    setShowNotebookPicker(true);
  }, []);
  const handleSelectBookPicker = useCallback(() => {
    setShowBookPicker(true);
  }, []);
  const handleSelectReadingPicker = useCallback(() => {
    setShowReadingPicker(true);
  }, []);
  const handleSelectHistoryPicker = useCallback(() => {
    setShowHistoryPicker(true);
  }, []);
  const handleSelectAgentsPicker = useCallback(() => {
    setShowAgentsPicker(true);
  }, []);
  const handleSelectQuestionBankPicker = useCallback(() => {
    setShowQuestionBankPicker(true);
  }, []);
  const handleSelectPersonaPicker = useCallback(() => {
    // The @space "Persona" entry now opens the session persona selector.
    setPersonaSelectorOpen(true);
  }, []);
  const handleSelectMemoryPicker = useCallback(() => {
    setShowMemoryPicker(true);
  }, []);
  const handleRemoveHistory = useCallback((sessionId: string) => {
    setSelectedHistorySessions((prev) =>
      prev.filter((item) => item.sessionId !== sessionId),
    );
  }, []);
  const handleRemoveAgent = useCallback((sessionId: string) => {
    setSelectedAgentSessions((prev) =>
      prev.filter((item) => item.sessionId !== sessionId),
    );
  }, []);
  const handleRemoveNotebook = useCallback((notebookId: string) => {
    setSelectedNotebookRecords((prev) =>
      prev.filter((record) => record.notebookId !== notebookId),
    );
  }, []);
  const handleRemoveBookReference = useCallback((bookId: string) => {
    setSelectedBookReferences((prev) =>
      prev.filter((record) => record.bookId !== bookId),
    );
  }, []);
  const handleRemoveReadingReference = useCallback((materialId: string) => {
    setSelectedReadingReferences((previous) =>
      previous.filter((record) => record.materialId !== materialId),
    );
  }, []);
  const handleRemoveQuestion = useCallback((entryId: number) => {
    setSelectedQuestionEntries((prev) =>
      prev.filter((entry) => entry.id !== entryId),
    );
  }, []);
  const handleClearPersona = useCallback(() => {
    setPersonaSelection("");
  }, [setPersonaSelection]);

  const handleToggleMemoryFile = useCallback((file: SpaceMemoryFile) => {
    setSelectedMemoryFiles((prev) =>
      prev.includes(file)
        ? prev.filter((item) => item !== file)
        : [...prev, file],
    );
  }, []);

  const handleCloseNotebookPicker = useCallback(() => {
    setShowNotebookPicker(false);
    setSpaceMenuOpen(true);
  }, []);
  const handleCloseBookPicker = useCallback(() => {
    setShowBookPicker(false);
    setSpaceMenuOpen(true);
  }, []);
  const handleCloseReadingPicker = useCallback(() => {
    setShowReadingPicker(false);
    setSpaceMenuOpen(true);
  }, []);
  const handleApplyBookReferences = useCallback(
    (references: SelectedBookReference[]) => {
      setSelectedBookReferences(references);
    },
    [],
  );
  const handleApplyReadingReferences = useCallback(
    (references: SelectedReadingReference[]) => {
      setSelectedReadingReferences(references);
    },
    [],
  );
  const handleApplyNotebookRecords = useCallback(
    (records: SelectedRecord[]) => {
      setSelectedNotebookRecords(records);
    },
    [],
  );
  const handleCloseHistoryPicker = useCallback(() => {
    setShowHistoryPicker(false);
    setSpaceMenuOpen(true);
  }, []);
  const handleApplyHistorySessions = useCallback(
    (sessions: SelectedHistorySession[]) => {
      setSelectedHistorySessions(sessions);
    },
    [],
  );
  const handleCloseAgentsPicker = useCallback(() => {
    setShowAgentsPicker(false);
    setSpaceMenuOpen(true);
  }, []);
  const handleApplyAgentSessions = useCallback(
    (sessions: SelectedHistorySession[]) => {
      setSelectedAgentSessions(sessions);
    },
    [],
  );
  const handleCloseQuestionBankPicker = useCallback(() => {
    setShowQuestionBankPicker(false);
    setSpaceMenuOpen(true);
  }, []);
  const handleApplyQuestionEntries = useCallback(
    (entries: SelectedQuestionEntry[]) => {
      setSelectedQuestionEntries(entries);
    },
    [],
  );
  const handleCloseMemoryPicker = useCallback(() => {
    setShowMemoryPicker(false);
    setSpaceMenuOpen(true);
  }, []);
  const handleApplyMemoryFiles = useCallback((files: SpaceMemoryFile[]) => {
    setSelectedMemoryFiles(files);
  }, []);
  const handleCloseSaveModal = useCallback(() => {
    setShowSaveModal(false);
  }, []);

  const handleDownloadMarkdown = useCallback(() => {
    if (!state.messages.length) return;
    const title =
      state.messages
        .find((msg) => msg.role === "user")
        ?.content.trim()
        .slice(0, 80) || "Chat Session";
    downloadChatMarkdown(state.messages, { title });
  }, [state.messages]);

  return (
    <ResourceReuseContext.Provider value={resourceReuse}>
    <QuizFollowupProvider>
      <GeogebraTabProvider>
        <QuizFollowupBridge viewerPanelRef={viewerPanelRef} />
        <GeogebraTabBridge viewerPanelRef={viewerPanelRef} />
        <SubagentTabWatcher
          messages={state.messages}
          viewerPanelRef={viewerPanelRef}
        />
        <div className="relative h-full overflow-hidden">
          <div
            // When the preview drawer is open AND the viewport is wide enough,
            // push the chat content to the left by the drawer's width so the two
            // panels live side-by-side (matches Claude desktop). On smaller
            // screens the drawer overlays — squeezing a phone-width chat into
            // the remaining ~30 px would be useless. The actual padding +
            // transition lives in `chat-preview-shell` (globals.css) so we can
            // hand-tune it without fighting Tailwind's arbitrary-value parser.
            data-preview-open={previewSource ? "true" : "false"}
            data-viewer-open={viewerPanelOpen ? "true" : "false"}
            className="chat-preview-shell flex h-full flex-col overflow-hidden bg-[var(--background)]"
          >
            {/* 「聊天 / this conversation」 and the conversation's actions go
                up into the page bar; without one (phones, the classic layout)
                they stay in this row, which is then all that is left of it. */}
            <div className="dt-chat-head mx-auto flex w-full max-w-[960px] flex-wrap items-center justify-between gap-x-3 gap-y-1.5 px-6 pt-3 pb-0">
              <PageBarSlot name="instance" className="group/title min-w-0 flex flex-1 items-center gap-2">
                {titleInBar ? (
                  sessionTitleEditing ? (
                    <CrumbRename
                      value={sessionTitleDraft}
                      onChange={setSessionTitleDraft}
                      onCommit={() => void commitSessionTitleEdit()}
                      onCancel={cancelSessionTitleEdit}
                      disabled={sessionTitleSaving}
                      label={t("Session title")}
                    />
                  ) : (
                    <ChatLocation
                      sessionId={state.sessionId}
                      title={displaySessionTitle}
                      placeholder={!canRenameSession}
                      onRename={canRenameSession ? startSessionTitleEdit : undefined}
                      onNewChat={startNewChat}
                    />
                  )
                ) : (
                  <>
                    {sessionTitleEditing ? (
                      <input
                        ref={titleInputRef}
                        value={sessionTitleDraft}
                        onChange={(event) =>
                          setSessionTitleDraft(event.target.value)
                        }
                        onBlur={() => void commitSessionTitleEdit()}
                        onKeyDown={handleSessionTitleKeyDown}
                        disabled={sessionTitleSaving}
                        aria-label={t("Session title")}
                        className="dt-chat-title min-w-0 flex-1 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 font-serif text-[17px] font-semibold tracking-[-0.01em] text-[var(--foreground)] shadow-sm outline-none transition focus:border-[var(--ring)] focus:ring-2 focus:ring-[var(--ring)]/20 disabled:opacity-60"
                        maxLength={100}
                      />
                    ) : (
                      <Tooltip
                        className="min-w-0 max-w-full"
                        label={canRenameSession
                          ? t("Click to rename session")
                          : t("Start a conversation to rename")}
                        side="bottom"
                      >
                        <button
                          type="button"
                          onClick={startSessionTitleEdit}
                          disabled={!canRenameSession}
                          className="dt-chat-title inline-flex min-w-0 max-w-full items-center gap-2 rounded-xl px-2 py-1 text-left font-serif text-[17px] font-semibold tracking-[-0.01em] text-[var(--foreground)] transition hover:bg-[var(--muted)]/55 disabled:cursor-default disabled:hover:bg-transparent"
                        >
                          <span className="truncate">{displaySessionTitle || t("New chat")}</span>
                          {canRenameSession ? (
                            <PenLine className="h-3.5 w-3.5 shrink-0 text-[var(--muted-foreground)] opacity-0 transition-opacity group-hover/title:opacity-100" />
                          ) : null}
                        </button>
                      </Tooltip>
                    )}
                  </>
                )}
                {sessionTitleSaving ? (
                  <span className="shrink-0 text-xs text-[var(--muted-foreground)]">
                    {t("Saving...")}
                  </span>
                ) : null}
                {sessionTitleError ? (
                  <span className="shrink-0 text-xs text-[var(--destructive)]">
                    {sessionTitleError}
                  </span>
                ) : null}
                {sessionArchived ? (
                  // Archiving from the header leaves the conversation open;
                  // this is where it says so, and the way back.
                  <span className="inline-flex shrink-0 items-center gap-1.5 text-[12px] text-[var(--muted-foreground)]">
                    <Archive size={12} strokeWidth={1.8} aria-hidden="true" />
                    {t("Archived")}
                    <span aria-hidden="true">·</span>
                    <button
                      type="button"
                      onClick={restoreArchivedSession}
                      className="rounded font-medium text-[var(--foreground)] underline-offset-2 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                    >
                      {t("Restore")}
                    </button>
                  </span>
                ) : null}
              </PageBarSlot>
              <PageBarSlot name="actions" className="flex shrink-0 items-center gap-0.5">
                {!isTutor ? <PageCustomizeButton page="chat" capabilities={visibleCapabilities} compact /> : null}
                <HeaderActionButton
                  onClick={() => viewerPanelRef.current?.openMarkdownNoteTab()}
                  icon={NotebookPen}
                  label={t("Markdown note")}
                  title={t("Write Markdown in chat")}
                />
                <HeaderActionButton
                  onClick={toggleViewerPanel}
                  active={viewerPanelOpen}
                  icon={PanelRight}
                  label={t("Activity")}
                  title={t("Session activity, attachments & previews")}
                />
                <ChatSessionMenu
                  sessionId={state.sessionId}
                  workspaceId={sessionStoreId}
                  row={sessionOrganization}
                  title={displaySessionTitle}
                  workspaces={workspaces}
                  live={state.isStreaming}
                  canSave={Boolean(chatSavePayload)}
                  onSave={() => setShowSaveModal(true)}
                  canExport={state.messages.length > 0}
                  onExport={handleDownloadMarkdown}
                  onRename={startSessionTitleEdit}
                  onOrganized={applySessionOrganization}
                  onMoved={handleSessionMoved}
                  onDeleted={handleSessionDeleted}
                />
              </PageBarSlot>
            </div>
            <div className="flex w-full flex-1 min-h-0 flex-col">
              {sessionLoading || sessionLoadFailed ? (
                <div className="flex w-full flex-1 min-h-0 justify-center px-6">
                  <div className="h-full w-full max-w-[960px]">
                    <SessionLoadingView
                      onCancel={cancelSessionLoad}
                      failed={sessionLoadFailed}
                      onRetry={retrySessionLoad}
                    />
                  </div>
                </div>
              ) : !hasMessages ? (
                // 学生模式主页：仪表盘三卡（拍题/错题本/训练）+ 小问候，
                // 对话输入栏与 starters 保持在下方不变。
                <div className="lk-chat-intro flex w-full flex-1 min-h-0 flex-col items-center justify-end overflow-hidden pb-10 animate-fade-in px-6">
                  <div className="flex w-full max-w-[768px] flex-col items-center gap-2 pb-5">
                    <div className="flex items-center justify-center gap-3">
                      <span className="lt-chat-welcome-avatar">
                        <img
                          src={isTutor ? "/logo.png" : "/brand/black-logo.png"}
                          alt="LinKey"
                          width={32}
                          height={32}
                          className="h-8 w-8 select-none dark:invert"
                          draggable={false}
                        />
                      </span>
                      <h1 className="font-serif text-[28px] font-medium leading-[1.1] tracking-[-0.015em] text-[var(--foreground)]">
                        {isTutor ? "哪一步没看懂？" : t(welcomeGreeting)}
                      </h1>
                    </div>
                    <p className="text-center text-[13px] leading-relaxed text-[var(--muted-foreground)]">
                      {isTutor ? "拍题或输入文字。想先自己试试，选提示模式；想看步骤，选完整讲解。" : t("Snap a question and I'll explain it step by step. No typing needed.")}
                    </p>
                  </div>
                  {/* 学生讲题页只留问候 + 输入栏：不再放“问一道题/错题本/训练”
                      三张卡，避免一进来先看到一堆入口（2026-12-06）。 */}
                  {!basePath.startsWith("/tutor") ? (
                    <StudentDashboard variant="workspace" />
                  ) : null}
                </div>
              ) : !hasMessages ? (
                // Clipped rather than pushed under the header when a short
                // window leaves the greeting no room.
                <div className="flex w-full flex-1 min-h-0 items-end justify-center overflow-hidden pb-14 animate-fade-in px-6">
                  <div className="w-full max-w-[960px] flex items-center justify-center gap-4">
                    <img
                      src="/brand/black-logo.png"
                      alt="LinKey"
                      width={40}
                      height={40}
                      className="h-10 w-10 select-none dark:invert"
                      draggable={false}
                    />
                    <h1 className="font-serif text-[40px] font-medium leading-[1.1] tracking-[-0.015em] text-[var(--foreground)]">
                      {t(welcomeGreeting)}
                    </h1>
                  </div>
                </div>
              ) : (
                // Positioned wrapper spanning exactly the scrollport, so the
                // turn navigator can overlay the left gutter without living
                // inside the masked scroll container (its top/bottom fade
                // would clip the rail's ends).
                <div className="relative flex w-full flex-1 min-h-0 flex-col">
                  <div
                    ref={messagesContainerRef}
                    data-chat-scroll-root="true"
                    onScroll={handleMessagesScroll}
                    onClick={handleMessagesClick}
                    onCopy={handleMessagesCopy}
                    onMouseUp={handleMessagesSelection}
                    onKeyUp={handleMessagesSelection}
                    // `both-edges` reserves the scrollbar gutter on both sides so
                    // the inner mx-auto column centers on the same axis as the
                    // header and composer (siblings outside this scrollport) on
                    // classic-scrollbar platforms; plain `stable` would shift it
                    // ~half a scrollbar-width left of them.
                    className={`w-full flex-1 min-h-0 overflow-y-auto [scrollbar-gutter:stable_both-edges] ${hasMessages ? "pt-6" : "pt-2 pb-6"}`}
                    style={
                      hasMessages
                        ? (() => {
                            const maskImage =
                              "linear-gradient(to bottom, transparent 0px, #000 32px, #000 calc(100% - 12px), transparent 100%)";
                            return {
                              paddingBottom: "18px",
                              WebkitMaskImage: maskImage,
                              maskImage,
                            };
                          })()
                        : undefined
                    }
                  >
                    <div
                      data-chat-column="true"
                      className="mx-auto w-full max-w-[960px] space-y-9 px-6"
                    >
                      <ChatMessageList
                        messages={state.messages}
                        isStreaming={state.isStreaming}
                        tutorMode={isTutor}
                        sessionId={state.sessionId}
                        language={state.language}
                        showAnswerFeedback={basePath.startsWith("/tutor")}
                        onCopyAssistantMessage={copyAssistantMessage}
                        onRegenerateMessage={handleRegenerateMessage}
                        canResendLastTurn={state.lastTurnFailed}
                        onResendLastTurn={handleResendMessage}
                        onRetryTurn={handleRetryTurn}
                        onExplainAgainAnimated={
                          isTutor ? handleExplainAgainAnimated : undefined
                        }
                        onGenerateVideoLesson={
                          isTutor ? handleGenerateVideoLesson : undefined
                        }
                        onCheckVisualization={
                          isTutor ? handleCheckVisualization : undefined
                        }
                        onConfirmOutline={handleConfirmOutline}
                        onPreviewAttachment={handlePreviewMessageAttachment}
                        onOpenConsultation={(events) => {
                          const meta = events[0]?.metadata ?? {};
                          const key = String(meta.turn_id || meta.call_id || meta.trace_id || "");
                          if (key) viewerPanelRef.current?.openSubagentTab(
                            key, String(meta.subagent_name || t("Subagent")), events, true,
                          );
                        }}
                        onDeleteTurn={handleDeleteTurn}
                        onDiscardFailedSubmission={discardFailedSubmission}
                        onRetryFailedSubmission={retryFailedSubmission}
                        selectedBranches={state.selectedBranches}
                        onEditMessage={editMessage}
                        onSwitchBranch={switchBranch}
                        onSubmitUserReply={submitUserReply}
                        onAnswerMasteryQuestion={answerMasteryQuestion}
                        onSkipMasteryQuestion={skipMasteryQuestion}
                        onChallengeMasteryQuestion={(questionId) => handleSend(t('Please review assessment {{questionId}} against its original source evidence. If it is unsupported, invalidate it and recompute learning state. Do not grant mastery merely because I challenged it.', { questionId }))}
                        onLoadMessageTrace={(messageId) =>
                          state.sessionId
                            ? loadMessageTrace(state.sessionId, messageId)
                            : Promise.resolve()
                        }
                        onReleaseMessageTrace={(messageId) => {
                          if (state.sessionId) {
                            releaseMessageTrace(state.sessionId, messageId);
                          }
                        }}
                        availableKbNames={
                          knowledgeBasesLoaded ? availableKbNames : undefined
                        }
                        kbDisplayNames={
                          knowledgeBasesLoaded ? kbDisplayNames : undefined
                        }
                        threadsByMessageId={threadsByMessageId}
                        onOpenThread={openMessageThread}
                        onDeleteThread={deleteMessageThread}
                        onDetachThread={detachMessageThread}
                      />
                      <div
                        ref={messagesEndRef}
                        className="h-px w-full shrink-0"
                      />
                    </div>
                  </div>
                  {selectedPassage ? (
                    <SelectionActions
                      text={selectedPassage.text}
                      anchor={selectedPassage.anchor}
                      agents={agentOptions}
                      onAddToChat={addSelectedPassageToChat}
                      onAsk={askAboutSelectedPassage}
                      onDismiss={dismissSelectedPassage}
                      tutorMode={basePath.startsWith("/tutor")}
                    />
                  ) : null}
                  <TurnNavigator
                    entries={chatOutline}
                    scrollRootRef={messagesContainerRef}
                    onJump={jumpToTurn}
                    onJumpToBottom={resumeFollowingLatest}
                  />
                </div>
              )}

              {/* Submission failure banner (#1594): the server never received
                 the message, so the error belongs next to the composer — not
                 rendered as an assistant reply — with the message's text kept
                 above, marked unsent, and retryable. */}
              {blockedDraft && !state.submissionFailed && (
                <div role="alert" className="mx-auto w-full max-w-[960px] px-6 pb-2 text-sm">
                  还没配置在线讲解，题目未发送。请先复制题目，再请家长到设置里完成快速配置。
                </div>
              )}
              {state.submissionFailed ? (
                <div
                  role="alert"
                  data-submission-error="true"
                  className="mx-auto w-full max-w-[960px] px-6 pb-1"
                >
                  <div className="flex w-full items-center gap-2 rounded-xl border border-[var(--destructive)]/30 bg-[var(--destructive)]/5 px-3 py-2">
                    <AlertCircle
                      className="h-4 w-4 shrink-0 text-[var(--destructive)]"
                      aria-hidden="true"
                    />
                    <span className="min-w-0 flex-1 text-[12px] leading-[1.5] text-[var(--foreground)]">
                      {state.submissionNotSaved
                        ? t("This unsent message could not be saved in your browser. Copy it before leaving this page.")
                        : state.submissionNeedsReview
                        ? t("Message text was saved, but its attachments or settings could not be restored. Copy it and send again.")
                        : isTutor && needsTutorModel
                        ? "还没配置在线讲解。请先复制题目，再请家长到设置里完成快速配置。"
                        : t("Couldn't reach the server. Please check your connection and retry.")}
                    </span>
                    {!state.submissionNeedsReview ? (
                      <button
                        type="button"
                        onClick={handleResendMessage}
                        className="shrink-0 rounded-md px-2 py-1 text-[11.5px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                      >
                        {t("Resend")}
                      </button>
                    ) : null}
                  </div>
                </div>
              ) : null}
              {((teaching.controls && (answerReady || state.isStreaming)) || recentPaste) && <div className="mx-auto flex w-full max-w-[960px] flex-wrap items-center gap-x-4 gap-y-1 px-6 pb-1">
              {(answerReady || state.isStreaming) && teaching.controls}
              {recentPaste ? (
                <div className="ml-auto shrink-0">
                  <button
                    type="button"
                    onClick={() => {
                      const current=loadPasteRead();
                      if(!current){setRecentPaste(null);return;}
                      setPastedInitialProblems(current.problems);
                      setPastedImageSolve(current.imageDataUrl);
                    }}
                    className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-3 py-1 text-[11.5px] font-medium text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)]/40 hover:text-[var(--primary)]"
                  >
                    同一张图再选一题
                  </button>
                </div>
              ) : null}
              </div>}
              {isTutor && noteBack && noteBack.owner === getActiveChildId() && (
                <div className="flex items-center justify-center gap-3 text-sm">
                  {noteBack.failed ? "笔记未填入，请返回重试。" : !hasMessages && "已填入笔记，检查后再发送。"}
                  <a className="lt-link" href={scopedUrl(noteBack.href)}>返回笔记</a>
                </div>
              )}
              {isTutor && lessonBack && lessonBack.owner===getActiveChildId() && <div className="flex items-center justify-center gap-3 text-xs">
                <button type="button" className="lt-btn lt-btn-sm" onClick={()=>{
                  if(lessonBack.owner===getActiveChildId())window.location.assign(scopedUrl(lessonBack.href));
                }}>返回课件第 {lessonBack.step} 步</button>
                <button type="button" onClick={()=>backToLesson(null)}>收起入口</button>
              </div>}
              <ChatComposer
                submissionKey={state.sessionKey}
                teachingScope={isTutor ? teaching.scope : undefined}
                teachingCommand={isTutor ? teaching.act : undefined}
                customizable
                composerRef={composerRef}
                capMenuRef={capMenuRef}
                capBtnRef={capBtnRef}
                spaceMenuRef={spaceMenuRef}
                spaceBtnRef={spaceBtnRef}
                dragCounter={dragCounter}
                dragging={dragging}
                capMenuOpen={capMenuOpen}
                workspaceId={state.workspaceId || ""}
                tutorMode={basePath.startsWith("/tutor")}
                spaceMenuOpen={spaceMenuOpen}
                hasMessages={hasMessages}
                attachments={attachments}
                attachmentError={attachmentError}
                attachmentProcessing={attachmentProcessing}
                activeCap={activeCap}
                knowledgeBases={kbOptions}
                connectedAgents={agentOptions}
                selectedAgent={selectedPartnerGroup || selectedPartner ? null : selectedAgent}
                onSelectAgent={(name) => { if (name) { setSelectedPartnerGroup(null); setSelectedPartner(null); setAnswerBy(null); } handleSelectAgent(name); }}
        selectedPartnerGroup={selectedPartnerGroup}
        onSelectPartnerGroup={handleSelectPartnerGroup}
        answerBy={answerBy}
        onAnswerByChange={handleAnswerBy}
        selectedPartner={selectedPartner}
        onSelectPartner={handleSelectPartner}
                subagentBudget={subagentBudget}
                onSubagentBudgetChange={setSubagentBudget}
                llmOptions={llmOptions}
                activeLLMDefault={activeLLMDefault}
                llmSelection={state.llmSelection}
                llmOptionsLoading={llmOptionsLoading}
                llmOptionsError={llmOptionsError}
                onRefreshLLMOptions={() =>
                  void refreshLLMOptions({ force: true })
                }
                contextBudget={contextBudget}
                selectedBookReferences={selectedBookReferences}
                selectedReadingReferences={selectedReadingReferences}
                selectedNotebookRecords={selectedNotebookRecords}
                selectedHistorySessions={selectedHistorySessions}
                selectedAgentSessions={selectedAgentSessions}
                selectedQuestionEntries={selectedQuestionEntries}
                notebookReferenceGroups={notebookReferenceGroups}
                selectedPersona={null}
                selectedMemoryFiles={selectedMemoryFiles}
                selectedKnowledgeBases={selectedKbOnly}
                isStreaming={state.isStreaming}
                isVisualizeMode={isVisualizeMode}
                capabilityNeedsConfirm={capabilityNeedsConfirm}
                capabilityConfigConfirmed={capabilityConfigConfirmed}
                onRequestConfigConfirm={ensureActivityPanelOpen}
                onAfterSend={() => {
                  // “每次生成前先确认”：发送成功后重新上锁，下一轮还要确认。
                  if (isVisualizeMode && visualizeConfig.confirm_before_generate) {
                    setCapabilityConfigConfirmed(false);
                  }
                }}
                capabilities={visibleCapabilities}
                onSetCapMenuOpen={setCapMenuOpen}
                onSetSpaceMenuOpen={setSpaceMenuOpen}
                onToggleKB={handleToggleKB}
                onSelectLLM={setLLMSelection}
                taskSessionId={state.sessionId}
                draftTaskIds={draftTaskIds}
                onDraftTaskIdsChange={ids => setDraftTaskSelections(value => ({ ...value, [state.sessionKey]: ids }))}
                onTasksLinked={ensureActivityPanelOpen}
                onSelectNotebookPicker={handleSelectNotebookPicker}
                onSelectBookPicker={handleSelectBookPicker}
                onSelectReadingPicker={handleSelectReadingPicker}
                onSelectHistoryPicker={handleSelectHistoryPicker}
                onSelectAgentsPicker={handleSelectAgentsPicker}
                onSelectQuestionBankPicker={handleSelectQuestionBankPicker}
                onSelectPersonaPicker={handleSelectPersonaPicker}
                onSelectMemoryPicker={handleSelectMemoryPicker}
                onClearPersona={handleClearPersona}
                personaSelection={state.personaSelection}
                onPersonaSelectionChange={setPersonaSelection}
                personaSelectorOpen={personaSelectorOpen}
                onPersonaSelectorOpenChange={setPersonaSelectorOpen}
                replyLanguageOverride={null}
                replyLanguageOptions={[]}
                replyLanguageDefaultLabel="中文"
                replyLanguageDisabled
                onReplyLanguageChange={handleReplyLanguageChange}
                resourceCatalog={resourceCatalog}
                resourceSelection={state.resourceSelection}
                onResourceSelectionChange={setResourceSelection}
                createTarget={state.createTarget}
                onCreateTargetChange={setCreateTarget}
                onToggleMemoryFile={handleToggleMemoryFile}
                onSend={handleSend}
                onLocateSolvedQuestion={isTutor ? handleLocateSolvedQuestion : undefined}
                awaitingUserReply={awaitingUserReply}
                onRemoveAttachment={removeAttachment}
                onPreviewAttachment={handlePreviewPendingAttachment}
                onRemoveHistory={handleRemoveHistory}
                onRemoveAgent={handleRemoveAgent}
                onRemoveBookReference={handleRemoveBookReference}
                onRemoveReadingReference={handleRemoveReadingReference}
                onRemoveNotebook={handleRemoveNotebook}
                onRemoveQuestion={handleRemoveQuestion}
                onDragEnter={handleDragEnter}
                onDragLeave={handleDragLeave}
                onDragOver={handleDragOver}
                onDrop={handleDrop}
                onPaste={handlePaste}
                onAddFiles={handleAddFiles}
                onSelectCapability={handleSelectCapability}
                onCancelStreaming={cancelStreamingTurn}
                prefillInputRef={prefillInputRef}
                focusInputRef={focusComposerRef}
                queueWhileStreaming
                inputHeader={
                  retrying ? (
                    <div className="flex items-center gap-2 px-4 pt-3 text-[12.5px]">
                      <RotateCcw
                        size={13}
                        strokeWidth={1.8}
                        aria-hidden="true"
                        className="shrink-0 text-[var(--muted-foreground)]"
                      />
                      <span className="shrink-0 font-medium text-[var(--foreground)]">
                        {t("Retrying this turn")}
                      </span>
                      <span className="min-w-0 flex-1 truncate text-[var(--muted-foreground)]">
                        {t("The earlier attempt stays as a version you can switch back to.")}
                      </span>
                      <button
                        type="button"
                        aria-label={t("Cancel retry")}
                        onClick={() => setRetryingTurn(null)}
                        className="-mr-1 inline-flex size-5 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                      >
                        <X size={12} />
                      </button>
                    </div>
                  ) : undefined
                }
                inputFooter={
                  <QueuedMessages
                    messages={state.queuedMessages}
                    isStreaming={state.isStreaming}
                    onWithdraw={withdrawQueuedMessage}
                  />
                }
                inputPlaceholder={answerReady && !state.isStreaming ? askHint || undefined : undefined}
                inputPlaceholderCompletion={answerReady && !state.isStreaming ? askHint : ""}
              />
              {/* Starters sit between the composer and the spacer, so they ride
                up with the composer on the empty screen and disappear the
                moment the conversation has a first message. Picking one only
                writes it into the composer: sending stays the learner's. */}
              {!hasMessages && !isTutor ? (
                <StarterSuggestions
                  workspaceId={state.workspaceId || ""}
                  onPick={handlePrefillComposer}
                  disabled={state.isStreaming}
                />
              ) : null}
              <div
                aria-hidden="true"
                className="shrink-0"
                style={{
                  flexGrow: hasMessages ? 0 : 1.4,
                  transition: "flex-grow 650ms cubic-bezier(0.16, 1, 0.3, 1)",
                }}
              />
            </div>
            <NotebookRecordPicker
              open={showNotebookPicker}
              onClose={handleCloseNotebookPicker}
              onApply={handleApplyNotebookRecords}
            />
            <BookReferencePicker
              open={showBookPicker}
              initialReferences={selectedBookReferences}
              onClose={handleCloseBookPicker}
              onApply={handleApplyBookReferences}
            />
            <ReadingReferencePicker
              open={showReadingPicker}
              initialReferences={selectedReadingReferences}
              onClose={handleCloseReadingPicker}
              onApply={handleApplyReadingReferences}
            />
            <HistorySessionPicker
              open={showHistoryPicker}
              onClose={handleCloseHistoryPicker}
              onApply={handleApplyHistorySessions}
            />
            <MyAgentsPicker
              open={showAgentsPicker}
              onClose={handleCloseAgentsPicker}
              onApply={handleApplyAgentSessions}
            />
            <QuestionBankPicker
              open={showQuestionBankPicker}
              initialSelected={selectedQuestionEntries}
              onClose={handleCloseQuestionBankPicker}
              onApply={handleApplyQuestionEntries}
            />
            <MemoryPicker
              open={showMemoryPicker}
              initialFiles={selectedMemoryFiles}
              onClose={handleCloseMemoryPicker}
              onApply={handleApplyMemoryFiles}
            />
            <SaveToNotebookModal
              open={showSaveModal}
              payload={chatSavePayload}
              messages={chatSaveMessages}
              onClose={handleCloseSaveModal}
            />
            <FilePreviewDrawer
              open={previewSource !== null}
              source={previewSource}
              onClose={handleClosePreview}
            />
            <SessionViewerPanel
              taskDraftIds={draftTaskIds}
              onTaskDraftChange={ids => setDraftTaskSelections(value => ({ ...value, [state.sessionKey]: ids }))}
              ref={viewerPanelRef}
              open={viewerPanelOpen && previewSource === null}
              sessionId={state.sessionId}
              sessionKey={state.sessionKey}
              reboundFromKey={state.boundFromKey ?? null}
              conversation={viewerConversation}
              workspaceId={sessionStoreId}
              threads={threads}
              resourceCatalog={isTutor ? undefined : resourceCatalog}
              agents={isTutor ? [] : agentOptions}
              hideSpaceKeys={isTutor ? ["persona", "memory"] : undefined}
              tutorMode={isTutor}
              activity={sessionActivity}
              configSection={capabilityConfigSection}
              onClose={() => {
                // 用户明确关闭：让还在跑的 openPaperTabReliably 停手。
                panelClosedByUserRef.current = true;
                setViewerOpen(false);
              }}
              onAutoOpen={() => {
                const until = Number(
                  browserStorage.readRaw("session", VIEWER_AUTOOPEN_SUPPRESS_KEY) || 0,
                );
                if (Date.now() < until) return;
                if (!suppressViewerAutoOpenRef.current) setViewerOpen(true);
              }}
              onPaperSolve={(text, capability, questionText) => {
                // ④ KP 回写：面板点题 → 记录待回写，轮次结束后落库
                // 题面由调用方单独传（提示词里含“题目：”等前缀，不能靠剥首行）。
                const bare = questionText || text.split(String.fromCharCode(10)).slice(1).join(String.fromCharCode(10)).trim();
                const sid = getActivePaper();
                if (sid && bare) {
                  pendingSolveRef.current = { paperSessionId: sid, problemText: bare };
                  setPendingSolve({ paperSessionId: sid, problemText: bare });
                }
                const cap = capability || "deep_solve";
                // 先讲思路：进入 hintMode（首轮留白答案，之后可“再提示一步”）。
                if (cap === "guided") {
                  startHintMode(problemKey(bare));
                  setCapability(null);
                } else {
                  stopHintMode();
                }
                // 画图解题走确认门：切模式 + 预填 + 右侧聚焦配置卡，不自动发送
                if (cap === "visualize") {
                  setCapability("visualize");
                  markNextSendSkipsSolutionLocate(text);
                  handlePrefillComposer(text);
                  let cfgAttempts = 0;
                  const focusCfg = () => {
                    if (viewerPanelRef.current) {
                      viewerPanelRef.current.focusActivityHome();
                      return;
                    }
                    if (cfgAttempts++ < 40) setTimeout(focusCfg, 300);
                  };
                  focusCfg();
                  return;
                }
                // 动画 / 视频：切模式后直接发送（一次性生成）
                if (cap === "math_animator") setCapability("math_animator");
                else if (cap === "video_lesson") setCapability("video_lesson");
                else if (cap === "deep_solve") setCapability(null);
                void handleSend(text);
              }}
            />
          </div>
        </div>
      </GeogebraTabProvider>
    </QuizFollowupProvider>
    {pastedImageSolve ? (
      <PastedImageSolveDialog
        imageDataUrl={pastedImageSolve}
        initialProblems={pastedInitialProblems}
        onClose={() => {
          setRecentPaste(loadPasteRead());
          setPastedImageSolve(null);
          setPastedInitialProblems(undefined);
        }}
      />
    ) : null}
    </ResourceReuseContext.Provider>
  );
}

/**
 * Bridges the SessionViewerPanel's imperative ``openQuizFollowupTab`` into
 * the QuizFollowupController so descendants (QuizViewer) can call
 * ``controller.openFollowupTab(...)`` without prop-drilling the panel ref
 * through several layers of components.
 */
function QuizFollowupBridge({
  viewerPanelRef,
}: {
  viewerPanelRef: React.MutableRefObject<SessionViewerPanelHandle | null>;
}) {
  const controller = useQuizFollowupController();
  useEffect(() => {
    controller.setOpenTabHandler((ctx) => {
      viewerPanelRef.current?.openQuizFollowupTab(ctx);
    });
    return () => controller.setOpenTabHandler(null);
  }, [controller, viewerPanelRef]);
  return null;
}

/**
 * Same shape as QuizFollowupBridge, for the GeoGebra-tab opener exposed
 * to in-message CTAs (the ``ggbscript`` markdown fence becomes a card
 * that calls ``controller.openTab(...)`` here).
 */
function GeogebraTabBridge({
  viewerPanelRef,
}: {
  viewerPanelRef: React.MutableRefObject<SessionViewerPanelHandle | null>;
}) {
  const controller = useGeogebraTabOpener();
  useEffect(() => {
    if (!controller) return;
    controller.setOpenHandler((payload) => {
      viewerPanelRef.current?.openGeogebraTab(payload);
    });
    return () => controller.setOpenHandler(null);
  }, [controller, viewerPanelRef]);
  return null;
}

/**
 * Watches the turn's messages for connected-subagent runs and mirrors each
 * (grouped by the consult's call id) into its own side-viewer tab — opening +
 * focusing the panel when a consult starts, then live-refreshing as the
 * agent's native events stream in. Keeps the chat trace compact while the full
 * run shows in the sidebar.
 */
function SubagentTabWatcher({
  messages,
  viewerPanelRef,
}: {
  messages: { events?: StreamEvent[] }[];
  viewerPanelRef: React.MutableRefObject<SessionViewerPanelHandle | null>;
}) {
  useEffect(() => {
    // Group by turn so all of one turn's consults (DeepTutor may ask the agent
    // several questions in a row, each its own tool call) land in one tab as a
    // single running dialogue; fall back to the call id when no turn is set.
    const groups = new Map<string, { label: string; events: StreamEvent[] }>();
    for (const msg of messages) {
      for (const ev of msg.events ?? []) {
        const meta = (ev.metadata ?? {}) as Record<string, unknown>;
        if (meta.trace_kind !== "subagent_event") continue;
        const key = String(meta.turn_id || meta.call_id || meta.trace_id || "");
        if (!key) continue;
        const existing = groups.get(key);
        const label = String(
          meta.subagent_name || existing?.label || "Subagent",
        );
        if (existing) {
          existing.label = label;
          existing.events.push(ev);
        } else {
          groups.set(key, { label, events: [ev] });
        }
      }
    }
    for (const [key, group] of groups) {
      viewerPanelRef.current?.openSubagentTab(key, group.label, group.events);
    }
  }, [messages, viewerPanelRef]);
  return null;
}

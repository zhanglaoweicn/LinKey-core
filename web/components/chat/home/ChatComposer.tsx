"use client";

import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import {
  currentWorkspaceDraftLocation,
  saveWorkspaceDraft,
  readWorkspaceDraft,
  type WorkspaceDraft,
  type WorkspaceDraftLocation,
} from "@/lib/workspace-drafts";
import {
  ArrowUp,
  BookMarked,
  BookOpen,
  BookX,
  Bot,
  Brain,
  Camera,
  Check,
  ChevronDown,
  ChevronRight,
  ClipboardList,
  Database,
  FileUp,
  History,
  Loader2,
  MessageSquare,
  Mic,
  Paperclip,
  PencilRuler,
  Plug,
  Sparkles,
  Square,
  UserRound,
  Wand2,
  X,
} from "lucide-react";
import {
  ATTACHMENT_ACCEPT,
  classifyFile,
} from "@/lib/doc-attachments";
import { useTranslation } from "react-i18next";

import type { SelectedHistorySession } from "@/components/chat/HistorySessionPicker";
import type { SelectedQuestionEntry } from "@/components/chat/QuestionBankPicker";
import type { SelectedRecord } from "@/lib/notebook-selection-types";
import type { LLMSelection } from "@/features/chat/model/protocol";
import type { LLMOption } from "@/lib/llm-options";
import ChatSpaceMenu from "@/components/chat/space/ChatSpaceMenu";
import type { SpaceMemoryFile } from "@/lib/space-items";
import type { SelectedBookReference } from "@/lib/book-references";
import type { SelectedReadingReference } from "@/lib/reading-references";
import { usePartnerRoster } from "@/hooks/usePartnerRoster";
import { usePartnerGroups } from "@/hooks/usePartnerGroups";
import ContextBudgetChip, { type ContextBudget } from "./ContextBudgetChip";
import ComposerResources, {
  type ComposerResourceItem,
} from "./ComposerResources";
import KnowledgeSelector from "./KnowledgeSelector";
import { MistakeResourceList } from "./MistakeResourceList";
import styles from "./ChatComposer.module.css";
import { ComposerTray, type TrayCreate, type TrayMode } from "./ComposerTray";
import type { AnswerModeProps, PartnerLinkProps } from "./AnswerModeMenu";
import type { LeadToken } from "./ComposerLead";
import { modeIcon } from "./ComposerIcons";
import type { ComposerResourceCatalog } from "@/hooks/useComposerResources";
import type { ResourceSelection } from "@/features/chat/ChatStateAdapter";
import { CREATE_KINDS, isCreationKind } from "@/lib/creations";

import TaskLinkSelector from "@/components/tasks/TaskLinkSelector";
import { useTaskBoard } from "@/lib/task-board-store";
import { sessionTaskLinks } from "@/lib/task-board-api";

type SpaceSelectionCounts = {
  attachments: number;
  knowledge: number;
  chatHistory: number;
  myAgents: number;
  books: number;
  reading: number;
  notebooks: number;
  questionBank: number;
  persona: number;
  memory: number;
};
import type { ContextTreeItem } from "./ContextReferenceTree";
import SelectedResources from "./SelectedResources";
import { usePathname } from "next/navigation";
import { knowledgeBaseRef } from "@/lib/knowledge-helpers";
import { ComposerInput, type ComposerInputHandle } from "./ComposerInput";
import { VoiceInterruption } from "./VoiceInterruption";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";
import { useSttReadiness } from "@/lib/stt-readiness";
import VoiceRecordOverlay from "./VoiceRecordOverlay";
import type { CapabilityDef } from "@/features/capabilities/presentation";
import AttachmentProcessingStatus from "./AttachmentProcessingStatus";
import { Monitor } from "lucide-react";
import ScreenQuestion from "./ScreenQuestion";
import CameraCaptureModal from "@/components/camera/CameraCaptureModal";
import SolutionRecallDialog from "@/components/homework/SolutionRecallDialog";
import { locateSolvedConversation, lookupSolutionCard } from "@/lib/homework-api";
import { consumeSkipSolutionLocate } from "@/lib/solution-locate";
import { getActiveChildId } from "@/lib/tutor-profile-api";
import { normalizeImageFile } from "@/lib/camera";
import { notify } from "@/lib/notifications";
import { dataUrlToBlob } from "@/lib/pending-prompt";
import { buildSolvePrompt } from "@/lib/solve-modes";
import {
  HINT_MODE_EVENT,
  adoptPendingHint,
  archiveStuckQuestion,
  clearHintAttempt,
  currentHintTopic,
  focusHintTopic,
  isHintModeOn,
  migrateHintSession,
  problemKey,
  readHintAttempt,
  recordHintStep,
  saveHintAttempt,
  startHintMode,
  stopHintMode,
} from "@/lib/ask-question";
import { QuotedPassage } from "./QuotedPassage";
import { ANSWER_MODE_EVENT, getAnswerMode, guidedPrefix, setAnswerMode, type AnswerMode } from "@/lib/answer-mode";
import { TUTOR_HIDDEN_SPACE_KEYS } from "@/lib/student-resources";
import { isQuoteAttachment, quoteText } from "@/lib/quote-attachments";
import type { AttachmentProcessingItem } from "@/features/chat/selectors/attachment-processing";
import Tooltip from "@/shared/ui/Tooltip";
import { useCapabilityLabel } from "@/features/ui-layout/tokens";
import { usePageCustomization } from "@/context/PageCustomizationContext";
import { useUiLayout } from "@/hooks/useUiLayout";

interface PendingAttachment {
  type: string;
  filename: string;
  base64?: string;
  previewUrl?: string;
  size?: number;
  mimeType?: string;
  text?: string;
}

interface KnowledgeBase {
  name: string;
}

/** One row in the capability picker — shared by the built-in list and the
 *  "More" flyout so both render identically. */
function CapMenuItem({
  cap,
  selected,
  onSelect,
}: {
  cap: CapabilityDef;
  selected: boolean;
  onSelect: (value: string) => void;
}) {
  const { t } = useTranslation();
  const capabilityLabel = useCapabilityLabel();

  const Icon = cap.icon;
  return (
    <button
      type="button"
      onClick={() => onSelect(cap.value)}
      className={`flex w-full items-center gap-2.5 px-3 py-1.5 text-left transition-colors active:bg-[var(--muted)]/70 ${
        selected ? "bg-[var(--primary)]/[0.06]" : "hover:bg-[var(--muted)]/45"
      }`}
    >
      <Icon
        size={15}
        strokeWidth={1.7}
        className={`shrink-0 ${selected ? "text-[var(--primary)]" : "text-[var(--muted-foreground)]"}`}
      />
      <div className="min-w-0 flex-1">
        <div className="truncate text-[12.5px] font-medium leading-snug text-[var(--foreground)]">
          {capabilityLabel(cap)}
        </div>
        <div className="truncate text-[11px] leading-snug text-[var(--muted-foreground)]">
          {t(cap.description)}
        </div>
      </div>
      {selected && (
        <Check
          size={14}
          strokeWidth={2}
          className="shrink-0 text-[var(--primary)]"
        />
      )}
    </button>
  );
}

/**
 * The composer's primary action is a single control that spans the whole
 * turn — send, working, stop — rather than two buttons that swap places at
 * the moment of the click. These are its four states; only the skin changes.
 */
type SendState = "idle" | "blocked" | "ready" | "streaming";

/**
 * `idle` keeps a legible glyph on a hairline ring instead of fading the whole
 * button down: a translucent arrow on an equally translucent fill left the
 * arrow invisible in every theme. Readiness is carried by colour (neutral →
 * primary), not by opacity.
 *
 * Translucency goes through `color-mix` rather than Tailwind's `/NN` opacity
 * modifier. Tailwind 3 can only apply that modifier to colours it can split
 * into channels, so `bg-[var(--primary)]/90` — where the variable holds a hex
 * literal — compiles to nothing at all. `hover:ring-[5px]` and the lift carry
 * the hover state here; the fill deliberately doesn't shift, which also keeps
 * it from having to mix in a direction that reads right on all four themes.
 */
const SEND_STATE_CLASS: Record<SendState, string> = {
  idle: "cursor-default text-[var(--muted-foreground)] ring-1 ring-inset ring-[var(--border)]",
  // The glyph goes to `--foreground`, not `--primary-foreground`: this fill is
  // a wash of `--muted-foreground` and therefore sits near the background, so
  // only the foreground colour is guaranteed to read against it on all four
  // themes. (Inherited as `--primary-foreground`, which was white on pale grey
  // — invisible — but never showed because the old `/30` compiled to nothing.)
  blocked:
    "bg-[color-mix(in_srgb,var(--muted-foreground)_30%,transparent)] text-[var(--foreground)] hover:bg-[color-mix(in_srgb,var(--muted-foreground)_45%,transparent)]",
  ready:
    "bg-[var(--primary)] text-[var(--primary-foreground)] ring-[3px] ring-[color-mix(in_srgb,var(--primary)_18%,transparent)] hover:-translate-y-px hover:ring-[5px]",
  streaming: "bg-[var(--primary)] text-[var(--primary-foreground)]",
};

export default memo(function ChatComposer({
  submissionKey,
  taskSessionId,
  draftTaskIds = [],
  onDraftTaskIdsChange,
  onTasksLinked,
  composerRef,
  capMenuRef,
  capBtnRef,
  spaceMenuRef,
  spaceBtnRef,
  dragCounter,
  dragging,
  capMenuOpen,
  workspaceId = "",
  tutorMode = false,
  spaceMenuOpen,
  hasMessages,
  attachments,
  attachmentError,
  attachmentProcessing = [],
  activeCap,
  knowledgeBases,
  connectedAgents = [],
  selectedPartner = null,
  onSelectPartner,
  selectedPartnerGroup = null,
  onSelectPartnerGroup,
  answerBy = null,
  onAnswerByChange,
  selectedAgent = null,
  onSelectAgent,
  subagentBudget = null,
  onSubagentBudgetChange,
  contextBudget = null,
  selectedNotebookRecords,
  selectedBookReferences,
  selectedReadingReferences = [],
  selectedHistorySessions,
  selectedAgentSessions,
  selectedQuestionEntries,
  notebookReferenceGroups,
  selectedPersona,
  selectedMemoryFiles,
  selectedKnowledgeBases,
  isStreaming,
  awaitingUserReply = false,
  isVisualizeMode,
  capabilityNeedsConfirm,
  capabilityConfigConfirmed,
  onRequestConfigConfirm,
  capabilities: allCapabilities,
  customizable = false,
  onSetCapMenuOpen,
  onSetSpaceMenuOpen,
  onToggleKB,
  onSelectNotebookPicker,
  onSelectBookPicker,
  onSelectReadingPicker,
  onSelectHistoryPicker,
  onSelectAgentsPicker,
  onSelectQuestionBankPicker,
  onSelectPersonaPicker,
  onSelectMemoryPicker,
  onClearPersona,
  personaSelection,
  onPersonaSelectionChange,
  personaSelectorOpen,
  onPersonaSelectorOpenChange,
  replyLanguageOverride,
  replyLanguageOptions,
  replyLanguageDefaultLabel,
  replyLanguageDisabled,
  onReplyLanguageChange,
  resourceCatalog,
  resourceSelection,
  onResourceSelectionChange,
  createTarget = null,
  onCreateTargetChange,
  agentsAvailable = true,
  onToggleMemoryFile,
  onSend, teachingScope, teachingCommand,
  onAfterSend,
  onLocateSolvedQuestion,
  onRemoveAttachment,
  onPreviewAttachment,
  onRemoveHistory,
  onRemoveAgent,
  onRemoveBookReference,
  onRemoveReadingReference,
  onRemoveNotebook,
  onRemoveQuestion,
  onDragEnter,
  onDragLeave,
  onDragOver,
  onDrop,
  onPaste,
  onAddFiles,
  onSelectCapability,
  onCancelStreaming,
  prefillInputRef,
  focusInputRef,
  queueWhileStreaming = false,
  inputFooter,
  inputPlaceholder,
  inputPlaceholderCompletion,
  inputHeader,
  showCapabilityChip = true,
  docked = false,
  trayEnd,
}: {
  submissionKey?: string;
  taskSessionId?: string | null;
  draftTaskIds?: string[];
  onDraftTaskIdsChange?: (ids: string[]) => void;
  onTasksLinked?: () => void;
  composerRef: RefObject<HTMLDivElement | null>;
  capMenuRef: RefObject<HTMLDivElement | null>;
  capBtnRef: RefObject<HTMLButtonElement | null>;
  spaceMenuRef: RefObject<HTMLDivElement | null>;
  spaceBtnRef: RefObject<HTMLButtonElement | null>;
  dragCounter: RefObject<number>;
  dragging: boolean;
  capMenuOpen: boolean;
  /* The conversation's workspace, for task links. Choosing it is the
     shell's job (the sidebar and the location chip), not the composer's. */
  workspaceId?: string;
  /** LinkTutor 学生壳：隐藏知识库/书籍/阅读/题库等非决策组件。 */
  tutorMode?: boolean;
  spaceMenuOpen: boolean;
  hasMessages: boolean;
  attachments: PendingAttachment[];
  attachmentError: string | null;
  attachmentProcessing?: AttachmentProcessingItem[];
  activeCap: CapabilityDef;
  knowledgeBases: KnowledgeBase[];
  /** Connected local subagents (Claude Code / Codex) selectable for this turn. */
  connectedAgents?: { name: string; kind?: string }[];
  /** The connected agent selected for this turn, if any (single-select). */
  selectedPartner?: string | null;
  onSelectPartner?: (id: string | null) => void;
  selectedPartnerGroup?: string | null;
  onSelectPartnerGroup?: (id: string | null) => void;
  /** Who answers instead of DeepTutor: `partner:<id>`, `subagent:<name>`, or null. */
  answerBy?: string | null;
  onAnswerByChange?: (value: string | null) => void;
  selectedAgent?: string | null;
  onSelectAgent?: (name: string | null) => void;
  /** Max times LinKey may consult the selected agent this turn. */
  subagentBudget?: number | null;
  onSubagentBudgetChange?: (budget: number) => void;
  /** @deprecated Accepted for compatibility; the composer renders no picker. */
  llmOptions?: LLMOption[];
  /** @deprecated See `llmOptions`. */
  activeLLMDefault?: LLMSelection | null;
  /** @deprecated See `llmOptions`. */
  llmSelection?: LLMSelection | null;
  /** @deprecated See `llmOptions`. */
  llmOptionsLoading?: boolean;
  /** @deprecated See `llmOptions`. */
  llmOptionsError?: boolean;
  /** @deprecated See `llmOptions`. */
  onRefreshLLMOptions?: () => void;
  /**
   * Context-window breakdown measured on the last turn that reported one.
   * Omitted by surfaces that don't track it (quiz follow-up) and null until
   * the first turn completes — the chip is skipped entirely in both cases.
   */
  contextBudget?: ContextBudget | null;
  selectedNotebookRecords: SelectedRecord[];
  selectedBookReferences: SelectedBookReference[];
  selectedReadingReferences?: SelectedReadingReference[];
  selectedHistorySessions: SelectedHistorySession[];
  selectedAgentSessions: SelectedHistorySession[];
  selectedQuestionEntries: SelectedQuestionEntry[];
  notebookReferenceGroups: Array<{
    notebookId: string;
    notebookName: string;
    count: number;
  }>;
  selectedPersona: string | null;
  selectedMemoryFiles: SpaceMemoryFile[];
  selectedKnowledgeBases: string[];
  isStreaming: boolean;
  /** The live turn is paused on an ask_user card and needs an answer. */
  awaitingUserReply?: boolean;
  isVisualizeMode: boolean;
  /**
   * True when this turn must be explicitly confirmed before sending:
   * Quiz / Research always (they have required inputs); Visualize only when
   * the user enabled “Confirm each time”. When true, `canSend` is gated on
   * `capabilityConfigConfirmed`.
   */
  capabilityNeedsConfirm: boolean;
  capabilityConfigConfirmed: boolean;
  /**
   * Called when the user clicks the send button while config is required
   * but not yet confirmed. The page uses this to surface the config card
   * (open the Activity panel, scroll to it, etc.).
   */
  onRequestConfigConfirm: () => void;
  capabilities: CapabilityDef[];
  customizable?: boolean;
  onSetCapMenuOpen: (open: boolean | ((prev: boolean) => boolean)) => void;
  onSetSpaceMenuOpen: (open: boolean | ((prev: boolean) => boolean)) => void;
  onToggleKB: (name: string) => void;
  /** @deprecated Accepted for compatibility; the composer renders no picker. */
  onSelectLLM?: (selection: LLMSelection | null) => void;
  onSelectNotebookPicker: () => void;
  onSelectBookPicker: () => void;
  onSelectReadingPicker?: () => void;
  onSelectHistoryPicker: () => void;
  onSelectAgentsPicker: () => void;
  onSelectQuestionBankPicker: () => void;
  onSelectPersonaPicker: () => void;
  onSelectMemoryPicker: () => void;
  onClearPersona: () => void;
  /**
   * Session-persona wiring (main chat only). When `onPersonaSelectionChange`
   * is provided, the tray's answer list offers response styles and the
   * composer accepts `/persona`, which opens that list. The quiz follow-up
   * surface omits these and keeps its per-turn persona picker flow.
   */
  personaSelection?: string;
  onPersonaSelectionChange?: (persona: string) => void;
  personaSelectorOpen?: boolean;
  onPersonaSelectorOpenChange?: (open: boolean) => void;
  /** Main chat's session-level reply language, selected via /language. */
  replyLanguageOverride?: string | null;
  replyLanguageOptions?: readonly { value: string; label: string }[];
  replyLanguageDefaultLabel?: string;
  replyLanguageDisabled?: boolean;
  onReplyLanguageChange?: (value: string) => void;
  /**
   * Skill / MCP narrowing for this conversation. Supplied together: the
   * catalog is what may be picked (already clipped to what the workspace
   * allows) and the selection is what was picked, where empty means the
   * conversation inherits everything. Surfaces without a rail omit all three
   * and keep inheriting, exactly as before the pickers existed.
   */
  resourceCatalog?: ComposerResourceCatalog;
  resourceSelection?: ResourceSelection;
  onResourceSelectionChange?: (selection: ResourceSelection) => void;
  /** Create mode: the artifact kind this conversation is authoring, or null.
   *  Rendered (and its tray entry shown) only when a parent supplies both. */
  createTarget?: string | null;
  onCreateTargetChange?: (value: string | null) => void;
  /** Hide the My Agents reference entry (e.g. the quiz follow-up surface). */
  agentsAvailable?: boolean;
  onToggleMemoryFile: (file: SpaceMemoryFile) => void;
  onSend: (content: string) => void | boolean | Promise<void | boolean>;
  teachingScope?: string;
  teachingCommand?: (text: string) => boolean;
  /** Called after a successful send (used to re-arm “confirm each time”). */
  onAfterSend?: () => void;
  /** 这道题以前解过且原对话仍存在：定位到原对话（以及上次回答消息）。 */
  onLocateSolvedQuestion?: (target: {
    sessionId: string;
    messageId?: string | number | null;
  }) => void;
  onRemoveAttachment: (index: number) => void;
  onPreviewAttachment?: (index: number) => void;
  onRemoveHistory: (sessionId: string) => void;
  onRemoveAgent: (sessionId: string) => void;
  onRemoveBookReference: (bookId: string) => void;
  onRemoveReadingReference?: (materialId: string) => void;
  onRemoveNotebook: (notebookId: string) => void;
  onRemoveQuestion: (entryId: number) => void;
  onDragEnter: (event: React.DragEvent) => void;
  onDragLeave: (event: React.DragEvent) => void;
  onDragOver: (event: React.DragEvent) => void;
  onDrop: (event: React.DragEvent) => void;
  onPaste: (event: React.ClipboardEvent) => void;
  onAddFiles: (files: File[]) => void;
  onSelectCapability: (value: string) => void;
  onCancelStreaming: () => void;
  /**
   * Optional ref the composer writes its ``prefillInput`` function into
   * once mounted, so the message-list side (specifically
   * ``AskUserOptions`` chips) can drop a string into the textarea
   * without owning the composer's imperative handle directly.
   */
  prefillInputRef?: React.MutableRefObject<((text: string) => void) | null>;
  /** Receives a function that puts the caret in the textarea. */
  focusInputRef?: React.MutableRefObject<(() => void) | null>;
  /** Let a message be sent while a turn runs; the surface queues it. */
  queueWhileStreaming?: boolean;
  /** Shown just above the input, under any attachments (the queue). */
  inputFooter?: ReactNode;
  /** Override the composer placeholder (e.g. quiz follow-up). */
  inputPlaceholder?: string;
  /** A line Tab accepts while the composer is empty. See ComposerInput. */
  inputPlaceholderCompletion?: string;
  /**
   * Surface-owned context shown inside the box, above the text — the reading
   * companion's quoted passage. Inside rather than above, so it reads as part
   * of the message being written instead of a card floating over it.
   */
  inputHeader?: ReactNode;
  /**
   * Hide the capability chip. A surface that only ever runs one capability
   * — and names it in its own chrome — gains nothing from a picker that
   * cannot pick anything.
   */
  showCapabilityChip?: boolean;
  /**
   * The composer sits at the foot of a narrow pane (a side chat) rather than
   * in the middle of an empty page: it stays one line tall from the start and
   * its lists always open upward, into the pane, never off its bottom edge.
   */
  docked?: boolean;
  /** A surface's own control at the far end of the tray (who answers). */
  trayEnd?: ReactNode;
}) {
  const { t } = useTranslation();
  const pathname = usePathname();
  // 提示模式按“聊天会话”隔离：draft 是还没发第一条消息的新会话。
  const hintSessionId = useMemo(() => {
    const m = pathname?.match(/^\/(?:tutor\/)?chat\/([^/?#]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  }, [pathname]);
  const capabilityLabel = useCapabilityLabel();
  const { value: pageCustomization } = usePageCustomization();
  const controls = customizable ? pageCustomization.chat.controls : undefined;
  const capabilities = customizable ? allCapabilities.filter(cap => !pageCustomization.chat.hidden_modes.includes(cap.value)) : allCapabilities;
  // The modern layout picks the mode in the tray and writes it at the start
  // of the message; the classic one keeps its chip in the toolbar.
  // LinkTutor 学生端不暴露 DeepTutor 的研究/规划等上游模式：入口统一收掉。
  const modeInTray = useUiLayout() === "modern" && showCapabilityChip && !tutorMode;
  const canSelectPartner = Boolean(onSelectPartner || onAnswerByChange);
  const canSelectGroup = Boolean(onSelectPartnerGroup);
  const {
    partners,
    loading: partnersLoading,
    error: partnerLoadError,
  } = usePartnerRoster(canSelectPartner);
  const partnerName = partners.find(partner => partner.partner_id === selectedPartner)?.name || selectedPartner;
  const {
    groups: partnerGroups,
    loading: groupsLoading,
    error: groupLoadError,
  } = usePartnerGroups(canSelectGroup);
  const partnerGroupName = partnerGroups.find(group => group.group_id === selectedPartnerGroup)?.name || selectedPartnerGroup;

  const CapIcon = activeCap.icon;

  const [hasContent, setHasContent] = useState(false);
  const [moreCapsOpen, setMoreCapsOpen] = useState(false);
  // 语音识别未配置时不要把麦克风留成死入口。探测走全应用共享的
  // `useSttReadiness`：一次请求全应用复用，切会话、重进对话都同步命中缓存
  // （原来是每个 composer 各打一次 /api/settings/readiness）。
  // 加载失败按「可用」处理，避免因为 readiness 接口偶发失败而藏掉能用的功能。
  const sttReady = useSttReadiness();
  const [lastCapMenuOpen, setLastCapMenuOpen] = useState(capMenuOpen);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const restoreFocusOnReturnRef = useRef(false);
  const inputHandleRef = useRef<ComposerInputHandle>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const draftAttachmentsRef = useRef(attachments);
  const addDraftFilesRef = useRef(onAddFiles);
  useEffect(() => {
    draftAttachmentsRef.current = attachments;
  }, [attachments]);
  useEffect(() => {
    addDraftFilesRef.current = onAddFiles;
  }, [onAddFiles]);
  const restoredDraftRef = useRef(false);
  const restoreFailedRef = useRef(false);
  const draftSaveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const draftDirtyRef = useRef(false);
  const draftRevisionRef = useRef(0);
  const draftLocationRef = useRef<WorkspaceDraftLocation | null>(null);
  const draftTextRef = useRef("");
  const interactedBeforeRestoreRef = useRef(false);
  const restoreBaseRef = useRef<WorkspaceDraft | undefined | null>(null);
  const suppressDraftSaveRef = useRef(false);
  const locateInFlightRef = useRef(false);

  const draftWritesRef = useRef<Promise<void>>(Promise.resolve());
  const enqueueDraftWrite = useCallback((write: () => Promise<void>) => {
    const pending = draftWritesRef.current.catch(() => {}).then(write);
    draftWritesRef.current = pending;
    return pending;
  }, []);

  const collectDraft = useCallback(
    (): WorkspaceDraft => ({
      // Keep the last value in a ref: the imperative handle may already be
      // detached when the unmount cleanup runs.
      text: draftTextRef.current,
      attachments: draftAttachmentsRef.current.map(
        ({ filename, base64, mimeType }) => ({ filename, base64, mimeType }),
      ),
    }),
    [],
  );

  const cancelDraftSave = useCallback(() => {
    if (draftSaveTimerRef.current) {
      clearTimeout(draftSaveTimerRef.current);
      draftSaveTimerRef.current = null;
    }
    draftDirtyRef.current = false;
  }, []);

  const saveDraftInBackground = useCallback(async () => {
    if (!draftDirtyRef.current) return;
    const location = draftLocationRef.current;
    if (!location) return;
    const draft = collectDraft();
    draftDirtyRef.current = false;
    try {
      await enqueueDraftWrite(async () => {
      if (restoreFailedRef.current) {
        // The stored draft never reached the composer; merge instead of
        // overwriting it with only what was typed after the failure.
        if (restoreBaseRef.current === null) {
          restoreBaseRef.current = await readWorkspaceDraft(
            location.workspaceId,
            location.pathname,
          );
        }
        const base = restoreBaseRef.current;
        await saveWorkspaceDraft(
          {
            text: [base?.text, draft.text].filter(Boolean).join("\n"),
            attachments: [...(base?.attachments ?? []), ...draft.attachments],
          },
          location.workspaceId,
          location.pathname,
        );
      } else {
        await saveWorkspaceDraft(draft, location.workspaceId, location.pathname);
      }
      });
    } catch (error) {
      draftDirtyRef.current = true;
      console.warn("[ChatComposer] workspace draft autosave failed", error);
    }
  }, [collectDraft, enqueueDraftWrite]);

  const scheduleDraftSave = useCallback(() => {
    if (!restoredDraftRef.current && !restoreFailedRef.current) return;
    draftDirtyRef.current = true;
    if (draftSaveTimerRef.current) clearTimeout(draftSaveTimerRef.current);
    draftSaveTimerRef.current = setTimeout(() => {
      draftSaveTimerRef.current = null;
      void saveDraftInBackground();
    }, 500);
  }, [saveDraftInBackground]);
  useEffect(() => {
    let alive = true;
    const location = currentWorkspaceDraftLocation();
    draftLocationRef.current = location;
    const restore = readWorkspaceDraft(location.workspaceId, location.pathname);
    if (!restoredDraftRef.current) {
      void restore
        .then((draft) => {
          if (!alive || restoredDraftRef.current) return;
          restoredDraftRef.current = true;
          if (!draft) {
            if (interactedBeforeRestoreRef.current) scheduleDraftSave();
            return;
          }
          const current = inputHandleRef.current?.getValue() || "";
          const restoredText = current ? `${draft.text}\n${current}` : draft.text;
          draftTextRef.current = restoredText;
          // Restoring is not user input; don't queue a save that would write
          // the draft straight back to storage.
          suppressDraftSaveRef.current = true;
          inputHandleRef.current?.setValue(restoredText);
          queueMicrotask(() => {
            suppressDraftSaveRef.current = false;
          });
          if (interactedBeforeRestoreRef.current) scheduleDraftSave();
          const files = draft.attachments
            .filter((item) => item.base64)
            .map((item) => {
              const bytes = Uint8Array.from(atob(item.base64!), (char) =>
                char.charCodeAt(0),
              );
              return new File([bytes], item.filename, {
                type: item.mimeType || "application/octet-stream",
              });
            });
          if (files.length) addDraftFilesRef.current(files);
        })
        .catch((error) => {
          if (!alive) return;
          restoreFailedRef.current = true;
          console.warn(
            "[ChatComposer] workspace draft restore failed; keeping the stored draft untouched",
            error,
          );
        });
    }
    // The stored draft never made it into the composer, so saving the composer
    // as-is could clobber it. Skip when nothing new was typed; otherwise merge
    // the new input on top of the stored draft. If even the re-read fails,
    // reject the switch (as on main) instead of losing the new input.
    const saveAfterFailedRestore = () => {
      restoreFailedRef.current = true;
      const draft = collectDraft();
      if (!draft.text && !draft.attachments.length) return Promise.resolve();
      const merge = (stored?: WorkspaceDraft) =>
        saveWorkspaceDraft({
          text: [stored?.text, draft.text].filter(Boolean).join("\n"),
          attachments: [...(stored?.attachments ?? []), ...draft.attachments],
        }, location.workspaceId, location.pathname);
      // Re-read only once per mount so a retried switch merges the original
      // stored draft instead of re-appending the composer to itself. Autosave
      // shares the same cache: it may already have written base + typed text.
      if (restoreBaseRef.current !== null) return merge(restoreBaseRef.current);
      return readWorkspaceDraft(location.workspaceId, location.pathname).then((stored) => {
        restoreBaseRef.current = stored ?? { text: "", attachments: [] };
        return merge(restoreBaseRef.current);
      });
    };
    const save = (event: Event) => {
      (event as CustomEvent<Promise<void>[]>).detail.push(
        enqueueDraftWrite(async () => {
          // The switch (and any draft transfer before navigation) must wait
          // for older autosaves, including their asynchronous identity reads.
          await restore.catch(() => { restoreFailedRef.current = true; });
          const revision = draftRevisionRef.current;
          if (restoreFailedRef.current) {
            await saveAfterFailedRestore();
          } else {
            await saveWorkspaceDraft(collectDraft(), location.workspaceId, location.pathname);
          }
          // A successful switch already persisted this revision. Do not let
          // unmount restore a source draft that beforeNavigate just moved.
          // If the user typed while the save ran, keep that newer input dirty.
          if (draftRevisionRef.current === revision) cancelDraftSave();
        }),
      );
    };
    window.addEventListener("deeptutor:before-workspace-switch", save);
    return () => {
      alive = false;
      window.removeEventListener("deeptutor:before-workspace-switch", save);
      if (draftSaveTimerRef.current) {
        clearTimeout(draftSaveTimerRef.current);
        draftSaveTimerRef.current = null;
      }
      if (!draftDirtyRef.current) return;
      if (restoredDraftRef.current || restoreFailedRef.current) {
        void saveDraftInBackground();
        return;
      }
      // The composer unmounted before the stored draft arrived. Merge it with
      // whatever was typed so neither side is lost.
      void enqueueDraftWrite(async () => {
        let draft: WorkspaceDraft | undefined;
        try {
          draft = await restore;
        } catch {
          if (draftDirtyRef.current) await saveAfterFailedRestore();
          return;
        }
        if (!draftDirtyRef.current) return;
        const current = collectDraft();
        await saveWorkspaceDraft({
          text: [draft?.text, current.text].filter(Boolean).join("\n"),
          attachments: [...(draft?.attachments ?? []), ...current.attachments],
        }, location.workspaceId, location.pathname);
      }).catch((error) => {
        console.warn("[ChatComposer] could not preserve draft after unmount", error);
      });
    };
  }, [cancelDraftSave, collectDraft, enqueueDraftWrite, saveDraftInBackground, scheduleDraftSave]);

  // Attachments are part of the same draft. Their signature is a cheap way to
  // react to add/remove without re-saving on every parent render.
  const attachmentSignature = attachments
    .map((item) => `${item.filename}:${item.base64?.length ?? 0}:${item.mimeType ?? ""}`)
    .join("|");
  const attachmentsInitializedRef = useRef(false);
  useEffect(() => {
    if (!attachmentsInitializedRef.current) {
      attachmentsInitializedRef.current = true;
      return;
    }
    if (suppressDraftSaveRef.current) return;
    draftRevisionRef.current += 1;
    if (!restoredDraftRef.current && !restoreFailedRef.current) {
      interactedBeforeRestoreRef.current = true;
      draftDirtyRef.current = true;
      return;
    }
    draftLocationRef.current = currentWorkspaceDraftLocation();
    scheduleDraftSave();
  }, [attachmentSignature, scheduleDraftSave]);
  if (lastCapMenuOpen !== capMenuOpen) {
    setLastCapMenuOpen(capMenuOpen);
    if (!capMenuOpen) setMoreCapsOpen(false);
  }

  useEffect(() => {
    if (!prefillInputRef) return;
    prefillInputRef.current = (text: string) => {
      inputHandleRef.current?.setValue(text);
    };
    return () => {
      if (prefillInputRef) prefillInputRef.current = null;
    };
  }, [prefillInputRef]);

  // Microphone → speech-to-text. Appends the transcript to whatever is already
  // in the composer so a dictated phrase can be combined with typed text.
  const recordingScope = useRef<string | undefined>(undefined);
  const currentScope = useRef(teachingScope);
  currentScope.current = teachingScope;
  const handleTranscript = useCallback((text: string) => {
    if (recordingScope.current !== currentScope.current) return;
    const current = inputHandleRef.current?.getValue() || "";
    const next = current.trim() ? `${current.trimEnd()} ${text}` : text;
    inputHandleRef.current?.setValue(next);
  }, []);
  const [listening,setListening]=useState(false);
  const recorder = useVoiceRecorder(handleTranscript);
  useEffect(()=>{
    if(recordingScope.current!==teachingScope && recorder.state!=="idle")recorder.cancel();
  },[teachingScope,recorder.state,recorder.cancel]);

  // 单张图片附件先进入拍题/框选流程；多张或非图片仍按普通附件。
  const [screen,setScreen]=useState<{scope:string|undefined;crop?:string}|null>(null);
  const closeScreen=useCallback(()=>setScreen(null),[]);
  useEffect(()=>{if(screen && (screen.scope!==teachingScope || isStreaming))closeScreen()},[screen,teachingScope,isStreaming,closeScreen]);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [uploadedImage, setUploadedImage] = useState<{ dataUrl: string; name?: string } | null>(null);
  // 拍摄按钮先问“拍还是导入”：导入走同一个文件选择器，单张图片会进框选。
  const [cameraMenuOpen, setCameraMenuOpen] = useState(false);
  const cameraMenuRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!cameraMenuOpen) return;
    const onPointerDown = (event: MouseEvent | TouchEvent) => {
      if (!cameraMenuRef.current?.contains(event.target as Node)) {
        setCameraMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("touchstart", onPointerDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("touchstart", onPointerDown);
    };
  }, [cameraMenuOpen]);
  // “上次讲解”：输入框里已有题目时查一次精确命中，避免重复解一遍。
  const [recallQuestion, setRecallQuestion] = useState<string | null>(null);
  const handlePickFiles = useCallback(() => {
    fileInputRef.current?.click();
  }, []);

  const handleFileInputChange = useCallback(
    async (event: React.ChangeEvent<HTMLInputElement>) => {
      const picked = Array.from(event.target.files ?? []);
      // Reset so picking the same file twice still triggers `change`.
      event.target.value = "";
      if (!picked.length) return;
      // 单张图片按“试卷”处理：先框选/读题，而不是只挂一个附件。
      if (picked.length === 1 && classifyFile(picked[0]) === "image") {
        const file = picked[0];
        try {
          // 与拍整页/训练页同一纪律：EXIF 方向转正、长边压到 2200px、转 JPEG。
          // 否则 4K/HEIC 或带旋转的照片会在框选层黑图/横躺。
          const dataUrl = await normalizeImageFile(file);
          setUploadedImage({ dataUrl, name: file.name });
          setCameraOpen(true);
          return;
        } catch {
          notify("这张图片无法读取（可能是不支持的 HEIC 或文件过大）。", { tone: "error" });
          return;
        }
      }
      onAddFiles(picked);
    },
    [onAddFiles, setCameraOpen, setUploadedImage],
  );

  const focusTextarea = useCallback(() => {
    requestAnimationFrame(() => textareaRef.current?.focus());
  }, []);

  // 高拍仪/摄像头拍照 → 拍出的 JPEG 直接走附件管线（onAddFiles），后端零改动；
  // 拍题讲解回调：题面 prefill 进输入框，裁图进附件，用户按发送即可。
  const [hintMode, setHintMode] = useState(false);
  const [learningMode, setLearningMode] = useState<AnswerMode>("guided");
  const [attemptOpen, setAttemptOpen] = useState(false);
  const [attemptText, setAttemptText] = useState("");

  useEffect(() => {
    const sync = () => setLearningMode(getAnswerMode());
    sync();
    window.addEventListener(ANSWER_MODE_EVENT, sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener(ANSWER_MODE_EVENT, sync);
      window.removeEventListener("storage", sync);
    };
  }, []);

  // “问一道题”：首轮进入提示模式；**不再自动唤起相机**（2026-12-06）。
  // 相机只由用户主动点“拍照导入”打开，避免一进聊天页就被高拍仪弹窗挡住。
  const prevHintSession = useRef(hintSessionId);
  useEffect(() => {
    if (typeof window === "undefined") return;
    // 新会话发第一条消息后 path 从 /tutor/chat 变成 /tutor/chat/<id>：
    // 把 draft 的提示状态带过去，不跨两个真实会话迁移。
    if (prevHintSession.current !== hintSessionId) {
      migrateHintSession(prevHintSession.current, hintSessionId);
      prevHintSession.current = hintSessionId;
    }
    const syncHint = () => setHintMode(adoptPendingHint(hintSessionId));
    syncHint();
    window.addEventListener(HINT_MODE_EVENT, syncHint);
    return () => {
      window.removeEventListener(HINT_MODE_EVENT, syncHint);
    };
  }, [hintSessionId]);
  const handleCameraCapture = useCallback(
    (file: File) => {
      onAddFiles([file]);
      focusTextarea();
    },
    [onAddFiles, focusTextarea],
  );
  const handleCameraExplain = useCallback(
    async (payload: {
      text: string;
      prompt?: string;
      questionText?: string;
      imageDataUrl: string;
      sessionId?: string;
      problem?: { question_text?: string; question_latex?: string; subject?: string; options?: Record<string, string> };
      capability?: "deep_solve" | "math_animator" | "visualize" | "video_lesson" | "guided";
    }) => {
      const blob = dataUrlToBlob(payload.imageDataUrl);
      if (blob) {
        // RegExp 构造规避 Tailwind 扫描器把字符类误当 utility（同 CameraCaptureModal）；
        // 源码里连注释都不能出现那种字面写法，扫描器不区分代码与注释。
        const stamp = new Date().toISOString().replace(/\D/g, "").slice(0, 14);
        onAddFiles([new File([blob], `homework-${stamp}.jpg`, { type: "image/jpeg" })]);
      }
      // 相机回调现在直接带干净题面和统一提示词（lib/solve-modes），这里不再
      // 按能力二次拼装；只有旧调用方没带 prompt 时才走兼容分支。
      const question = payload.questionText
        || (payload.text.includes("\n")
          ? payload.text.split("\n").slice(1).join("\n").trim()
          : payload.text);
      const hintOn = hintMode || isHintModeOn(hintSessionId);
      const capability = payload.capability || "deep_solve";
      // 重新拍照/导入的同一道题：先查本地解题记录，避免再花一次 token。
      // 只在完整讲解模式下自动查；提示模式/动画/视频仍按原流程走。
      if (capability === "deep_solve" && !hintOn && question.trim()) {
        try {
          const recall = await lookupSolutionCard({
            question_text: question,
            child_id: getActiveChildId(),
          });
          if (recall.ok && recall.card) {
            setRecallQuestion(question);
          }
        } catch {
          // 查询失败不挡讲题
        }
      }
      const topic = question || payload.text;
      // guided（先讲思路）本质是 deep_solve 的一种模式，不是独立能力：
      // 仍走 deep_solve 管线，只是提示词要求留白答案。
      const effectiveCap = capability === "guided" ? "deep_solve" : capability;
      // 动画/视频的 1-3 分钟预期提示由 CameraCaptureModal 在交接前 notify
      // （文案统一来自 lib/solve-modes 的 SOLVE_MODE_NOTICES），这里不再重复弹。
      if (capability === "guided") {
        startHintMode(problemKey(topic), hintSessionId);
      } else {
        // 上一次“先讲思路”后点了动画/画图：必须退出提示模式，否则会被
        // 当成“再提示一步”继续留白。
        stopHintMode(hintSessionId);
      }
      if (effectiveCap !== "deep_solve") {
        onSelectCapability(effectiveCap);
      } else if (activeCap.value) {
        onSelectCapability("");
      }
      const text = payload.prompt
        || (capability === "visualize"
          ? `请用图示/动画讲清楚这道题：先拆条件，再画图或动态演示关键变化，最后给答案。\n\n题目：${topic}`
          : capability === "math_animator"
            ? `请用动画把这道题讲清楚：把关键变化动起来，一步一步演示，最后给答案。\n\n题目：${topic}`
            : capability === "video_lesson"
              ? buildSolvePrompt("video_lesson", { text: topic })
              : capability === "guided"
                ? buildSolvePrompt("guided", { text: topic })
                : hintOn
                  ? `请给出这道题的完整解题过程，但不要写最终答案：步骤要完整、清楚，用初中生能懂的话；符号第一次出现要解释，不要点明正确选项。最后只写“答案：____”，把答案留空，让学生自己算。\n\n题目：${topic}`
                  : payload.text);
      if (effectiveCap === "deep_solve") {
        inputHandleRef.current?.setValue(text);
        focusTextarea();
      } else {
        // 切能力会让输入区/tray 重挂载；等一帧再写入，避免刚 set 的文本被清掉。
        window.setTimeout(() => {
          inputHandleRef.current?.setValue(text);
          focusTextarea();
        }, 60);
      }
      // “问一道题”明确是“不会做”：读题已归档到试题集，这里补名字并收进错题本。
      if (hintOn || capability === "guided") {
        // 相机读完题后，把提示主题从 pending 落到这道题，后续“再提示一步”
        // 仍然属于同一道题，不会和同会话里的另一道题混在一起。
        focusHintTopic(problemKey(question || payload.text), hintSessionId);
        void archiveStuckQuestion({ sessionId: payload.sessionId, problem: payload.problem });
      }
    },
    [activeCap.value, hintMode, hintSessionId, onAddFiles, focusTextarea, onSelectCapability, setRecallQuestion],
  );

  useEffect(() => {
    if (!focusInputRef) return;
    focusInputRef.current = focusTextarea;
    return () => {
      focusInputRef.current = null;
    };
  }, [focusInputRef, focusTextarea]);

  useEffect(() => {
    const rememberFocus = () => {
      restoreFocusOnReturnRef.current =
        document.activeElement === textareaRef.current;
    };
    const restoreFocus = () => {
      if (
        restoreFocusOnReturnRef.current &&
        document.visibilityState === "visible"
      ) {
        focusTextarea();
      }
    };

    window.addEventListener("blur", rememberFocus);
    window.addEventListener("focus", restoreFocus);
    document.addEventListener("visibilitychange", restoreFocus);
    return () => {
      window.removeEventListener("blur", rememberFocus);
      window.removeEventListener("focus", restoreFocus);
      document.removeEventListener("visibilitychange", restoreFocus);
    };
  }, [focusTextarea]);

  useEffect(() => {
    if (!hasMessages) focusTextarea();
  }, [hasMessages, focusTextarea]);

  const handleSelectCapability = useCallback(
    (value: string) => {
      setMoreCapsOpen(false);
      onSelectCapability(value);
    },
    [onSelectCapability, setMoreCapsOpen],
  );

  // Functional-update form keeps `handleInputChange` identity stable across
  // every keystroke (no `hasContent` in deps), so the memoized ComposerInput
  // doesn't get re-rendered just because we observed a content-empty toggle.
  const handleInputChange = useCallback((val: string) => {
    draftTextRef.current = val;
    const next = !!val.trim();
    setHasContent((prev) => (prev === next ? prev : next));
    if (suppressDraftSaveRef.current) return;
    draftRevisionRef.current += 1;
    if (!restoredDraftRef.current && !restoreFailedRef.current) {
      interactedBeforeRestoreRef.current = true;
      draftDirtyRef.current = true;
      return;
    }
    draftLocationRef.current = currentWorkspaceDraftLocation();
    scheduleDraftSave();
  }, [scheduleDraftSave]);

  const clearComposerAfterSubmit = useCallback(() => {
    if (restoredDraftRef.current && !restoreFailedRef.current) {
      const location = draftLocationRef.current ?? currentWorkspaceDraftLocation();
      void enqueueDraftWrite(() => saveWorkspaceDraft(
        { text: "", attachments: [] },
        location.workspaceId,
        location.pathname,
      )).catch(() => {});
    }
    setHasContent(false);
    // Suppress the draft save that the clear below would otherwise queue:
    // the message is handled, so there is nothing left to restore.
    suppressDraftSaveRef.current = true;
    inputHandleRef.current?.clear();
    draftTextRef.current = "";
    queueMicrotask(() => {
      suppressDraftSaveRef.current = false;
    });
    cancelDraftSave();
    // Sending can move focus to the button or rerender the empty-state
    // composer into the conversation layout. Restore it after that update
    // so the user can keep typing, including after switching back to the tab.
    focusTextarea();
  }, [cancelDraftSave, enqueueDraftWrite, focusTextarea]);

  const liveKey = useRef(submissionKey);
  liveKey.current = submissionKey;
  const sending = useRef(false);
  const doSend = useCallback(
    (content: string) => {
      // Keyboard and button submissions share the same admission checks.
      // A refused submission must leave the draft in the input.
      if (sending.current || (isStreaming && !awaitingUserReply && !queueWhileStreaming)) return false;
      if (capabilityNeedsConfirm && !capabilityConfigConfirmed) {
        onRequestConfigConfirm();
        return false;
      }
      // “问一道题”直接打字提问时，把提示主题从 pending 绑到这道题：
      // 后续多轮作答/再提示仍属同一道题，画图讲/生成课件也能据此找回原题。
      const activeTopic = currentHintTopic(hintSessionId || undefined);
      if (
        hintMode &&
        content.trim() &&
        (!activeTopic || activeTopic === "pending" || activeTopic === "general")
      ) {
        focusHintTopic(problemKey(content), hintSessionId || undefined);
      }
      const original = draftTextRef.current;
      const owner = getActiveChildId();
      sending.current = true;
      void (async () => {
        try {
          const accepted = await onSend(content);
          if (accepted === false || owner !== getActiveChildId() || liveKey.current !== submissionKey) return;
          if (original === draftTextRef.current) clearComposerAfterSubmit();
          onAfterSend?.();
        } catch (error) {
          console.warn("Chat submission failed", error);
        } finally {
          sending.current = false;
        }
      })();
      // ComposerInput must not clear before asynchronous admission.
      return false;
    },
    [awaitingUserReply, capabilityConfigConfirmed, capabilityNeedsConfirm,
      clearComposerAfterSubmit, hintMode, hintSessionId,
      isStreaming, queueWhileStreaming, submissionKey, onAfterSend, onRequestConfigConfirm, onSend],
  );

  /**
   * Before a typed question enters the solve pipeline, check whether the same
   * question was solved before. A hit with an existing conversation jumps back
   * there instead of spending another turn; a card with no surviving
   * conversation falls back to the recall dialog. Misses and failures use the
   * normal flow (chat / visualize / video lesson).
   */
  const submitWithSolutionLocate = useCallback(
    (
      lookupText: string,
      outgoing: string,
      options?: { skipSolutionLocate?: boolean },
    ) => {
      if (locateInFlightRef.current) return false;
      const question = String(lookupText || "").trim();
      const skip =
        options?.skipSolutionLocate === true ||
        consumeSkipSolutionLocate(question, outgoing);
      const shouldLocate =
        tutorMode &&
        Boolean(onLocateSolvedQuestion) &&
        !skip &&
        Boolean(question) &&
        attachments.length === 0 &&
        !isStreaming &&
        !awaitingUserReply &&
        !(capabilityNeedsConfirm && !capabilityConfigConfirmed);
      if (!shouldLocate) return doSend(outgoing);

      const owner = getActiveChildId();
      const unchanged = () => owner === getActiveChildId() && liveKey.current === submissionKey &&
        draftTextRef.current.trim() === question;
      locateInFlightRef.current = true;
      void (async () => {
        let handled = false;
        try {
          const result = await locateSolvedConversation({
            question_text: question,
            child_id: getActiveChildId(),
          });
          if (!unchanged()) return;
          if (result.ok && result.found) {
            if (result.session_available && result.session_id) {
              handled = true;
              onLocateSolvedQuestion?.({
                sessionId: result.session_id,
                messageId: result.message_id ?? null,
              });
            } else {
              // 题解还在，但原对话已被删除/未关联：显示上次讲解，仍可重讲。
              handled = true;
              setRecallQuestion(question);
            }
          }
        } catch {
          // 查询失败不挡正常解题。
        } finally {
          locateInFlightRef.current = false;
        }
        if (handled) {
          clearComposerAfterSubmit();
          return;
        }
        if (unchanged()) doSend(outgoing);
      })();
      return false;
    },
    [
      attachments.length,
      awaitingUserReply,
      capabilityConfigConfirmed,
      capabilityNeedsConfirm,
      clearComposerAfterSubmit,
      doSend,
      isStreaming,
      onLocateSolvedQuestion,
      submissionKey,
      tutorMode,
    ],
  );

  const sendWithMode = useCallback(
    (content: string, options?: { skipSolutionLocate?: boolean }) => {
      const text = String(content || "");
      if (!awaitingUserReply && teachingCommand?.(text)) {
        clearComposerAfterSubmit();
        return true;
      }
      const alreadyGuided =
        text.includes("【学习模式：你来讲】") ||
        text.startsWith("我想自己把这道题讲一遍");
      const outgoing =
        learningMode === "guided" && !hintMode && !alreadyGuided
          ? `${guidedPrefix()}\n\n${text}`
          : text;
      return submitWithSolutionLocate(text, outgoing, options);
    },
    [hintMode, learningMode, submitWithSolutionLocate, awaitingUserReply, teachingCommand, clearComposerAfterSubmit],
  );

  const { board: taskBoard } = useTaskBoard();
  const linkedTaskIds = taskSessionId
    ? sessionTaskLinks(taskBoard, taskSessionId, workspaceId ?? "")?.task_ids ?? []
    : draftTaskIds;
  const taskPanelPending = useRef(false);
  useEffect(() => {
    // Let users finish selecting tasks before the viewer changes the layout.
    if (taskPanelPending.current && !spaceMenuOpen && !personaSelectorOpen) {
      taskPanelPending.current = false;
      onTasksLinked?.();
    }
  }, [spaceMenuOpen, personaSelectorOpen, onTasksLinked]);

  const hasReferences =
    !!linkedTaskIds.length ||
    !!attachments.length ||
    !!selectedBookReferences.length ||
    !!selectedReadingReferences.length ||
    !!selectedNotebookRecords.length ||
    !!selectedHistorySessions.length ||
    !!selectedAgentSessions.length ||
    !!selectedQuestionEntries.length ||
    !!selectedPersona ||
    !!selectedMemoryFiles.length;

  // `capabilityNeedsConfirm && !capabilityConfigConfirmed` blocks send so the
  // user has to click *Confirm* in the right-side Activity panel first.
  // Clicking the send button while in this state surfaces the config card
  // (via `onRequestConfigConfirm`) instead of silently doing nothing.
  const isConfigBlocked = capabilityNeedsConfirm && !capabilityConfigConfirmed;
  const hasIntent = hasContent || hasReferences;
  // A turn paused on a question is technically still streaming, but the only
  // thing that can move it forward is the user's answer. Locking the composer
  // there made the interactive card the ONLY way to answer — and left the
  // learner with no way out at all if the card failed to render.
  // Where the surface can hold messages for a running turn, a message typed
  // mid-turn is sent (queued) and Stop moves to a button of its own.
  const queuing = Boolean(queueWhileStreaming) && isStreaming && !awaitingUserReply;
  const streamingBlocksSend = isStreaming && !awaitingUserReply && !(queuing && hasIntent);
  const canSend = hasIntent && !streamingBlocksSend && !isConfigBlocked;

  // `blocked` only exists once there is intent: without it the button stays
  // `idle` so an empty composer doesn't present a live send affordance. That
  // makes intent — not `canSend` — the thing that decides interactivity, so
  // the `blocked` state can stay clickable and surface the config card.
  const sendState: SendState = streamingBlocksSend
    ? "streaming"
    : !hasIntent
      ? "idle"
      : isConfigBlocked
        ? "blocked"
        : "ready";

  const spaceSelectionCounts: SpaceSelectionCounts = {
    attachments: attachments.length,
    knowledge: selectedKnowledgeBases.length,
    chatHistory: selectedHistorySessions.length,
    myAgents: selectedAgentSessions.length,
    books: selectedBookReferences.reduce(
      (total, ref) => total + ref.pages.length,
      0,
    ),
    reading: selectedReadingReferences.reduce(
      (total, reference) => total + reference.units.length,
      0,
    ),
    notebooks: selectedNotebookRecords.length,
    questionBank: selectedQuestionEntries.length,
    persona: selectedPersona ? 1 : 0,
    memory: selectedMemoryFiles.length,
  };
  // One selection summary for files, references, and conversation resources.
  const contextTreeItems: ContextTreeItem[] = [
    // Quotes are drawn as passages above the input, not listed as files.
    ...attachments.flatMap((file, index): ContextTreeItem[] => isQuoteAttachment(file) ? [] : [{key:`file-${index}`, icon:Paperclip, kind:t("Attach files"),label:file.filename,thumbnailUrl:file.type === "image" ? file.previewUrl : undefined,onClick:()=>onPreviewAttachment?.(index),onRemove:()=>onRemoveAttachment(index)}]),
    ...selectedKnowledgeBases.map((id): ContextTreeItem => ({key:`kb-${id}`,icon:Database,kind:t("Knowledge"),label:knowledgeBases.find(kb=>knowledgeBaseRef(kb)===id)?.name || id,onRemove:()=>onToggleKB(id)})),
    ...selectedBookReferences.map((book): ContextTreeItem => ({
      key: `book-${book.bookId}`,
      icon: BookOpen,
      kind: t("Book"),
      label: `${book.bookTitle} (${book.pages.length})`,
      onRemove: () => onRemoveBookReference(book.bookId),
    })),
    ...selectedReadingReferences.map((material): ContextTreeItem => ({
      key: `reading-${material.materialId}-r${material.revision}`,
      icon: BookMarked,
      kind: t("Reading"),
      label: `${material.materialTitle} (${material.units.length})`,
      onRemove: onRemoveReadingReference
        ? () => onRemoveReadingReference(material.materialId)
        : undefined,
    })),
    ...notebookReferenceGroups.map((group): ContextTreeItem => ({
      key: `nb-${group.notebookId}`,
      icon: BookOpen,
      kind: t("Notebook"),
      label: `${group.notebookName} (${group.count})`,
      onRemove: () => onRemoveNotebook(group.notebookId),
    })),
    ...selectedHistorySessions.map((session): ContextTreeItem => ({
      key: `hist-${session.sessionId}`,
      icon: MessageSquare,
      kind: t("Chat History"),
      label: session.title,
      onRemove: () => onRemoveHistory(session.sessionId),
    })),
    ...selectedAgentSessions.map((session): ContextTreeItem => ({
      key: `agent-${session.sessionId}`,
      icon: Bot,
      kind: t("My Agents"),
      label: session.title,
      onRemove: () => onRemoveAgent(session.sessionId),
    })),
    ...selectedQuestionEntries.map((entry): ContextTreeItem => ({
      key: `q-${entry.id}`,
      icon: ClipboardList,
      kind: t("Question Bank"),
      label: entry.question,
      onRemove: () => onRemoveQuestion(entry.id),
    })),
    ...(selectedPersona
      ? [
          {
            key: "persona",
            icon: UserRound,
            kind: t("Persona"),
            label: selectedPersona,
            onRemove: onClearPersona,
          } satisfies ContextTreeItem,
        ]
      : []),
    ...selectedMemoryFiles.map((file): ContextTreeItem => ({
      key: `mem-${file}`,
      icon: Brain,
      kind: t("Memory"),
      label: file === "summary" ? t("Summary") : t("Profile"),
      onRemove: () => onToggleMemoryFile(file),
    })),
  ];

  // The mode, skills and connectors from the tray open the message itself
  // instead of joining the attachments: they say how to answer, not what to
  // read. The mode goes first, the way a command would.
  const modeToken: LeadToken[] =
    modeInTray && activeCap.value
      ? [
          {
            key: `mode:${activeCap.value}`,
            icon: modeIcon(activeCap),
            kind: t("Mode"),
            label: capabilityLabel(activeCap),
            onRemove: () => handleSelectCapability(""),
          },
        ]
      : [];
  const trayMode: TrayMode | undefined = modeInTray
    ? { capabilities, value: activeCap.value, onChange: handleSelectCapability }
    : undefined;
  // Create mode's own chip reads "Create Skill" / "Create Persona" and comes
  // before even the mode token: picking a kind already forced the mode back
  // to plain chat (see `trayCreate.onChange`), so the two never coexist, but
  // this keeps the ordering right the instant a mode is chosen afterwards —
  // which itself clears create mode (`onSelectCapability` in the parent).
  const createKindDef = isCreationKind(createTarget) ? CREATE_KINDS[createTarget] : null;
  const createToken: LeadToken[] =
    !tutorMode && onCreateTargetChange && createKindDef
      ? [
          {
            key: `create:${createKindDef.kind}`,
            icon: PencilRuler,
            kind: t("Create"),
            prefix: t("Create"),
            label: t(createKindDef.labelKey),
            onRemove: () => onCreateTargetChange(null),
          },
        ]
      : [];
  const trayCreate: TrayCreate | undefined = onCreateTargetChange && !tutorMode
    ? {
        value: createTarget,
        onChange: (kind) => {
          onCreateTargetChange(kind);
          // Create mode only makes sense on the plain chat loop.
          if (kind) handleSelectCapability("");
        },
      }
    : undefined;
  const leadTokens: LeadToken[] = [
    ...createToken,
    ...modeToken,
    ...(resourceSelection && onResourceSelectionChange
      ? [
          ...resourceSelection.skills.map((id): LeadToken => ({
            key: `skill:${id}`,
            icon: Wand2,
            kind: t("Skills"),
            label: resourceCatalog?.skills.find((option) => option.id === id)?.name || id,
            onRemove: () =>
              onResourceSelectionChange({
                ...resourceSelection,
                skills: resourceSelection.skills.filter((value) => value !== id),
              }),
          })),
          ...resourceSelection.mcp.map((id): LeadToken => ({
            key: `mcp:${id}`,
            icon: Plug,
            kind: t("composer.tray.connectors"),
            label: resourceCatalog?.mcp.find((option) => option.id === id)?.name || id,
            onRemove: () =>
              onResourceSelectionChange({
                ...resourceSelection,
                mcp: resourceSelection.mcp.filter((value) => value !== id),
              }),
          })),
        ]
      : []),
  ];
  const answerMode: AnswerModeProps | undefined =
    !tutorMode && (onPersonaSelectionChange || onAnswerByChange)
      ? {
          persona: onPersonaSelectionChange
            ? { value: personaSelection ?? "", onChange: onPersonaSelectionChange }
            : undefined,
          answerers: onAnswerByChange
            ? {
                value: answerBy,
                onChange: onAnswerByChange,
                partners,
                agents: connectedAgents,
                loading: partnersLoading,
                error: partnerLoadError,
              }
            : undefined,
          // `/persona` opens this list; only when the parent can hear it close.
          open: onPersonaSelectorOpenChange ? Boolean(personaSelectorOpen) : undefined,
          onOpenChange: onPersonaSelectorOpenChange,
        }
      : undefined;
  // Working with partners: DeepTutor still answers, having asked them first.
  const partnerLinks: PartnerLinkProps | undefined =
    !tutorMode && (onSelectAgent || onSelectPartner || onSelectPartnerGroup)
      ? {
          agents:
            onSelectAgent && connectedAgents.length
              ? {
                  options: connectedAgents,
                  selected: selectedAgent,
                  onSelect: onSelectAgent,
                  budget: subagentBudget,
                  onBudgetChange: onSubagentBudgetChange,
                }
              : undefined,
          partners: onSelectPartner
            ? {
                options: partners,
                selected: selectedPartner,
                onSelect: onSelectPartner,
                loading: partnersLoading,
                error: partnerLoadError,
              }
            : undefined,
          groups: onSelectPartnerGroup
            ? {
                options: partnerGroups,
                selected: selectedPartnerGroup,
                onSelect: onSelectPartnerGroup,
                loading: groupsLoading,
                error: groupLoadError,
              }
            : undefined,
        }
      : undefined;

  const handleManualSend = useCallback(() => {
    if (isConfigBlocked) {
      // Don't silently fail — surface the config card so the user knows
      // they need to confirm settings first.
      onRequestConfigConfirm();
      return;
    }
    if (!canSend) return;
    const content = inputHandleRef.current?.getValue() || "";
    submitWithSolutionLocate(content, content);
  }, [canSend, isConfigBlocked, onRequestConfigConfirm, submitWithSolutionLocate]);

  // One button, so one handler: mid-turn the same control cancels — except
  // while the turn is waiting on the user, where sending IS how it continues.
  const handleSendButtonClick = useCallback(() => {
    if (streamingBlocksSend) {
      onCancelStreaming();
      return;
    }
    handleManualSend();
  }, [handleManualSend, streamingBlocksSend, onCancelStreaming]);

  const sendLabel =
    sendState === "streaming"
      ? t("Stop generating")
      : awaitingUserReply
        ? t("Send answer")
        : queuing
          ? t("Queue message")
          : t("Send");
  const sendTitle =
    sendState === "blocked"
      ? t("Confirm settings on the right to send.")
      : sendLabel;

  // The panel holds materials only; skills, connectors and how to answer live
  // in the tray under the box. Omitted catalogs stay hidden.
  const resourceItems: ComposerResourceItem[] = [];
  // 学生侧聊（tutorMode）也要关联教材库——知识库是学生三类保留资源之一；
  // 主聊 tutorMode 整个弹层按钮不渲染（下方 !tutorMode 门），不受影响。
  if (onToggleKB) {
    resourceItems.push({
      key: "knowledge",
      group: "Reference materials",
      summary: selectedKnowledgeBases.length
        ? `${selectedKnowledgeBases.length} ${t("selected")}`
        : knowledgeBases.length > 0
          ? t("Default")
          : t("No KB"),
      onClear: selectedKnowledgeBases.length
        ? () => [...selectedKnowledgeBases].forEach(onToggleKB)
        : undefined,
      label: t("Knowledge"),
      icon: Database,
      count: selectedKnowledgeBases.length,
      node: (
        <KnowledgeSelector
          knowledgeBases={knowledgeBases}
          selected={selectedKnowledgeBases}
          onToggle={onToggleKB}
          embedded
          tutorMode={tutorMode}
        />
      ),
    });
  }
  // ③ 错题本资源:最近的拍题错题,点选即预填讲解请求(与错题本页/今日
  // 训练同一数据层)。count 恒 0:面板的"已配置"高亮由选中数驱动,错题
  // 数在分节内部展示。
  resourceItems.push({
    key: "mistakes",
    group: "Reference materials",
    label: t("Mistake notebook"),
    icon: BookX,
    count: 0,
    node: (
      <MistakeResourceList
        onPick={(questionText) => {
          inputHandleRef.current?.setValue(
            `请逐步讲解这道题:\n${questionText}`,
          );
        }}
      />
    ),
  });

  return (
    <div
      ref={composerRef}
      className={`relative ${spaceMenuOpen || personaSelectorOpen ? "z-[61]" : "z-20"} mx-auto w-full shrink-0 ${
        // Docked in a pane: the pane is the frame, so the composer keeps a
        // narrow margin instead of the page's wide gutter.
        docked ? "px-3 pb-3 pt-1" : `px-6 pb-8 ${hasMessages ? "pt-1 max-w-[960px]" : "max-w-[768px]"}`
      }`}
      style={{
        transition: "max-width 650ms cubic-bezier(0.16, 1, 0.3, 1)",
      }}
    >
      {hasMessages && !docked && (
        <div className="pointer-events-none absolute inset-x-0 top-0 h-6 bg-gradient-to-b from-transparent to-[var(--background)]/72" />
      )}

      {hintMode && hasMessages && !isStreaming ? (
        <div className="mb-2 flex flex-wrap items-center gap-2 rounded-2xl border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[12px] shadow-sm">
          <span className="font-semibold text-[var(--primary)]">过程模式</span>
          <span className="text-[var(--muted-foreground)]">先试着说说你的思路。可以打字，也可以点麦克风。</span>
          <span className="flex-1" />
          <button
            type="button"
            onClick={() => {
              setAttemptOpen((open) => !open);
              setAttemptText(readHintAttempt(hintSessionId));
            }}
            className="rounded-lg border border-[var(--border)] px-2.5 py-1 text-[11.5px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)]/40 hover:text-[var(--primary)]"
          >
            先说说我想到哪一步
          </button>
          <button
            type="button"
            onClick={focusTextarea}
            className="rounded-lg border border-[var(--border)] px-2.5 py-1 text-[11.5px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)]/40 hover:text-[var(--primary)]"
          >
            我算出来了
          </button>
          <button
            type="button"
            onClick={() => {
              recordHintStep(hintSessionId, "more");
              onSend("这一步我没看懂，请把刚才的过程再讲细一点，仍然不要直接给最终答案。");
            }}
            className="rounded-lg border border-[var(--border)] px-2.5 py-1 text-[11.5px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)]/40 hover:text-[var(--primary)]"
          >
            没看懂，再讲细一点
          </button>
          <button
            type="button"
            onClick={() => {
              recordHintStep(hintSessionId, "full");
              stopHintMode(hintSessionId);
              setHintMode(false);
              onSend("请给出最终答案，并说明如果学生算错，最可能错在哪一步。");
            }}
            className="rounded-lg bg-[var(--primary)] px-2.5 py-1 text-[11.5px] font-medium text-[var(--primary-foreground)]"
          >
            直接看答案
          </button>
          <button
            type="button"
            onClick={() => {
              stopHintMode(hintSessionId);
              setHintMode(false);
              setAttemptOpen(false);
            }}
            className="rounded-lg px-2 py-1 text-[11.5px] text-[var(--muted-foreground)] hover:bg-[var(--muted)]/50"
          >
            退出
          </button>
          <div className="basis-full flex flex-wrap items-center gap-1.5 border-t border-[var(--border)]/60 pt-2">
            <span className="mr-0.5 text-[11px] font-medium text-[var(--muted-foreground)]">卡在哪一步？</span>
            {[
              {
                key: "reread",
                icon: BookOpen,
                label: "题目没读懂",
                prompt:
                  "这道题的题目我没读懂。请先把题干里的已知条件、要求解什么和关键名词解释清楚，再只提示第一步，不要直接给答案。",
              },
              {
                key: "start",
                icon: Brain,
                label: "不知道从哪开始",
                prompt:
                  "我不知道从哪开始。请只提示第一步应该先找什么条件、先设什么或先画什么，不要直接给答案。",
              },
              {
                key: "stuck",
                icon: MessageSquare,
                label: "有一步没跟上",
                prompt:
                  "刚才那一步我没跟上。请只把这一步拆细讲一遍，并说明它和上一步怎么接，不要直接给最终答案。",
              },
              {
                key: "another",
                icon: ClipboardList,
                label: "想再练一道",
                prompt:
                  "这题我想先停一下，请再给我一道同类型、同难度的练习题练手，先不要给答案。",
              },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => {
                    if (item.key === "another") {
                      stopHintMode(hintSessionId);
                      setHintMode(false);
                      setAttemptOpen(false);
                      onSend(item.prompt);
                      return;
                    }
                    recordHintStep(hintSessionId, "more");
                    onSend(item.prompt);
                  }}
                  className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[11.5px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)]/40 hover:text-[var(--primary)]"
                >
                  <Icon size={11.5} strokeWidth={1.9} />
                  {item.label}
                </button>
              );
            })}
          </div>
          {attemptOpen ? (
            <div className="basis-full flex flex-wrap items-start gap-2 pt-1">
              <textarea
                value={attemptText}
                onChange={(event) => {
                  const value = event.target.value.slice(0, 1200);
                  setAttemptText(value);
                  saveHintAttempt(hintSessionId, value);
                }}
                placeholder="写出你想到的一步，哪怕不完整；也可以点麦克风说"
                className="min-h-[56px] flex-1 resize-y rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[12px] leading-relaxed text-[var(--foreground)] outline-none focus:border-[var(--primary)]/50"
              />
              <button
                type="button"
                disabled={!attemptText.trim()}
                onClick={() => {
                  const text = attemptText.trim();
                  if (!text) return;
                  recordHintStep(hintSessionId, "attempt");
                  saveHintAttempt(hintSessionId, text);
                  setAttemptOpen(false);
                  onSend(
                    `我先说说我想到哪一步：${text}
请只针对我的思路继续提示：指出哪一步对、哪一步卡住，不要直接给最终答案。`,
                  );
                }}
                className="rounded-lg bg-[var(--primary)] px-3 py-1.5 text-[11.5px] font-medium text-[var(--primary-foreground)] disabled:opacity-40"
              >
                说说
              </button>
              <button
                type="button"
                onClick={() => {
                  clearHintAttempt(hintSessionId);
                  setAttemptText("");
                  setAttemptOpen(false);
                }}
                className="rounded-lg px-2 py-1.5 text-[11.5px] text-[var(--muted-foreground)] hover:bg-[var(--muted)]/50"
              >
                清空
              </button>
            </div>
          ) : null}
        </div>      ) : null}

      <div className="relative">
        {teachingScope && (listening || (sttReady !== false && controls?.voice !== false)) && recorder.state==="idle" && !awaitingUserReply &&
          <VoiceInterruption key={teachingScope} busy={!!isStreaming} cancel={onCancelStreaming}
            lock={setListening} onText={text=>{recordingScope.current=teachingScope;handleTranscript(text)}} />}
        {/* 录音中：整条输入框换成蓝色波形浮层（X 取消 / ↑ 结束发送）。 */}
        {recorder.state==="transcribing" && recordingScope.current===teachingScope && (
          <div className="flex items-center gap-2 rounded-xl bg-[var(--lt-surface-2)] px-3 py-2 text-xs">
            <span className="min-w-0 flex-1 truncate" role="status">{recorder.partial || "正在转写…"}</span>
            <button type="button" onClick={recorder.cancel}>取消转写</button>
          </div>
        )}
        {recorder.state === "recording" ? (
          <VoiceRecordOverlay
            levelsRef={recorder.levelsRef}
            onCancel={recorder.cancel}
            onSend={recorder.stop}
          />
        ) : null}
        <div
          className={`${styles.surface} dt-composer-surface relative rounded-[26px] border bg-[var(--card)] shadow-[0_1px_2px_rgba(0,0,0,0.025),0_10px_28px_-10px_rgba(0,0,0,0.08)] transition-colors ${
            dragging
              ? "border-[var(--primary)] bg-[var(--primary)]/[0.03]"
              : "border-[var(--border)]/55"
          }`}
          onDragEnter={onDragEnter}
          onDragLeave={onDragLeave}
          onDragOver={onDragOver}
          onDrop={onDrop}
          data-drag-counter={dragCounter.current}
        >
          {dragging && (
            <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center rounded-[26px] border-2 border-dashed border-[var(--primary)]/50 bg-[var(--primary)]/[0.04]">
              <div className="flex flex-col items-center gap-1 text-[var(--primary)]">
                <Paperclip size={22} strokeWidth={1.6} />
                <span className="text-[13px] font-medium">
                  {t("Drop files here")}
                </span>
                <span className="text-[11px] text-[var(--primary)]/70">
                  {t("Images, Office docs, code & text")}
                </span>
              </div>
            </div>
          )}

          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept={ATTACHMENT_ACCEPT}
            onChange={handleFileInputChange}
            className="hidden"
            aria-hidden="true"
            tabIndex={-1}
          />

          {inputHeader}
          {attachments.map((file, index) =>
            isQuoteAttachment(file) ? (
              <QuotedPassage
                key={`quote-${index}`}
                quote={quoteText(file)}
                onRemove={() => onRemoveAttachment(index)}
              />
            ) : null,
          )}
          <SelectedResources items={contextTreeItems}/>
          <AttachmentProcessingStatus items={attachmentProcessing} />
          {inputFooter}
          <ComposerInput
            ref={inputHandleRef}
            textareaRef={textareaRef}
            isVisualizeMode={isVisualizeMode}
            isStreaming={streamingBlocksSend}
            canSendEmpty={hasReferences}
            onSend={sendWithMode}
            onInputChange={handleInputChange}
            onPaste={onPaste}
            connectedAgents={connectedAgents}
            selectedAgent={selectedAgent}
            onSelectAgent={onSelectAgent}
            selectedCounts={spaceSelectionCounts}
            knowledgeAvailable={false}
            personaAvailable={!tutorMode && !onPersonaSelectionChange}
            hiddenSpaceKeys={
              tutorMode
                ? ["knowledge", "books", "reading", "question_bank", "my_agents", "persona", "memory", "notebooks"]
                : undefined
            }
            onSelectAttach={handlePickFiles}
            agentsAvailable={agentsAvailable}
            onSelectNotebookPicker={onSelectNotebookPicker}
            onSelectBookPicker={onSelectBookPicker}
            onSelectReadingPicker={onSelectReadingPicker}
            onSelectHistoryPicker={onSelectHistoryPicker}
            onSelectAgentsPicker={onSelectAgentsPicker}
            onSelectQuestionBankPicker={onSelectQuestionBankPicker}
            onSelectPersonaPicker={onSelectPersonaPicker}
            onSelectMemoryPicker={onSelectMemoryPicker}
            onOpenPersonaSelector={
              !tutorMode && onPersonaSelectionChange && onPersonaSelectorOpenChange
                ? () => onPersonaSelectorOpenChange(true)
                : undefined
            }
            replyLanguageOverride={replyLanguageOverride}
            replyLanguageOptions={replyLanguageOptions}
            replyLanguageDefaultLabel={replyLanguageDefaultLabel}
            replyLanguageDisabled={replyLanguageDisabled}
            onReplyLanguageChange={onReplyLanguageChange}
            languagePickerBelow={!hasMessages && !docked}
            placeholder={
              learningMode === "guided" && !hasMessages && !hintMode
                ? "把题目拍下来或直接输入，我先陪你想一步…"
                : hintMode && !hasMessages
                  ? "拍照、导入或粘贴题目，也可以直接输入…"
                : inputPlaceholder ?? (createKindDef ? t(createKindDef.placeholderKey) : undefined)
            }
            placeholderCompletion={inputPlaceholderCompletion}
            minHeight={hasMessages || docked ? 28 : 64}
            lead={leadTokens}
          />

          {attachmentError && (
            <div className="px-4 pb-2 text-[11px] text-red-600">
              {attachmentError}
            </div>
          )}

          {recorder.error && (
            <div role="alert" className="flex flex-wrap items-center gap-2 px-4 pb-2 text-[11px] text-red-600">
              <span>{recorder.error}</span>
              {recorder.browserSttAvailable ? (
                <button
                  type="button"
                  onClick={() => {recordingScope.current=teachingScope;void recorder.startBrowserFallback()}}
                  className="rounded border border-current/30 px-1.5 py-0.5 text-[10.5px] hover:bg-current/10"
                >
                  改用系统听写（再说一次）
                </button>
              ) : null}
            </div>
          )}

          {/* Claude-style chrome-free toolbar: no divider against the input
              area, no pill borders — quiet text/icon buttons that surface
              on hover. */}
          <div className="px-3 pb-2 pt-0.5">
            <div className={styles.toolbar}>
              <div className={styles.context}>
                {tutorMode ? (
                  <div
                    className="flex shrink-0 items-center rounded-lg border border-[var(--border)] bg-[var(--card)] p-0.5"
                    role="group"
                    aria-label="学习模式"
                  >
                    <button
                      type="button"
                      onClick={() => {
                        if (hintMode) {
                          stopHintMode(hintSessionId);
                          setHintMode(false);
                        }
                        setLearningMode("fast");
                        setAnswerMode("fast");
                      }}
                      aria-pressed={learningMode === "fast"}
                      data-active={learningMode === "fast" ? "true" : undefined}
                      className={`rounded-md px-2 py-0.5 text-[10.5px] transition-colors ${
                        learningMode === "fast"
                          ? "bg-[var(--primary)]/12 font-medium text-[var(--primary)]"
                          : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      }`}
                      title="完整讲解：一步一步讲清楚"
                    >
                      完整讲解
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setLearningMode("guided");
                        setAnswerMode("guided");
                      }}
                      aria-pressed={learningMode === "guided"}
                      data-active={learningMode === "guided" ? "true" : undefined}
                      className={`rounded-md px-2 py-0.5 text-[10.5px] transition-colors ${
                        learningMode === "guided"
                          ? "bg-[var(--primary)]/12 font-medium text-[var(--primary)]"
                          : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      }`}
                      title="提示模式（推荐）：先给方法，答案留给你"
                    >
                      提示模式
                    </button>
                  </div>
                ) : null}
                {!tutorMode && (
                  <ComposerResources
                    selectedCount={contextTreeItems.length}
                    items={resourceItems}
                    open={spaceMenuOpen}
                    onOpenChange={onSetSpaceMenuOpen}
                    onBack={() => {}}
                    triggerRef={spaceBtnRef}
                    panelRef={spaceMenuRef}
                    materials={(query) => (
                      <ChatSpaceMenu
                        variant="resources"
                        query={query}
                        hiddenKeys={tutorMode ? [...TUTOR_HIDDEN_SPACE_KEYS] : undefined}
                        selectedCounts={spaceSelectionCounts}
                        knowledgeAvailable={false}
                        personaAvailable={!tutorMode && !onPersonaSelectionChange}
                        agentsAvailable={agentsAvailable}
                        readingAvailable={Boolean(onSelectReadingPicker)}
                        onSelectItem={(key) => {
                          onSetSpaceMenuOpen(false);
                          if (key === "attach") handlePickFiles();
                          else if (key === "chat_history")
                            onSelectHistoryPicker();
                          else if (key === "my_agents") onSelectAgentsPicker();
                          else if (key === "books") onSelectBookPicker();
                          else if (key === "reading") onSelectReadingPicker?.();
                          else if (key === "notebooks") onSelectNotebookPicker();
                          else if (key === "question_bank")
                            onSelectQuestionBankPicker();
                          else if (key === "persona") onSelectPersonaPicker();
                          else if (key === "memory") onSelectMemoryPicker();
                        }}
                      />
                    )}
                  />
                )}

                {!tutorMode && showCapabilityChip && !modeInTray && (
                  /* 对话方式按钮化：常用模式常驻为按钮行，学生一眼可切换；
                    次级（agent-loop）模式收进 More 下拉，避免长尾淹没主路径。 */
                  <div
                    className="flex min-w-0 max-w-full items-center gap-1 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
                    role="toolbar"
                    aria-label={t("Conversation mode")}
                  >
                    {capabilities
                      .filter((cap) => !cap.secondary && !cap.legacy)
                      .map((cap) => {
                        const CapButtonIcon = cap.icon;
                        const active = activeCap.value === cap.value;
                        return (
                          <Tooltip key={cap.value} label={t(cap.description)} side="top">
                            <button
                              type="button"
                              onClick={() => handleSelectCapability(cap.value)}
                              aria-pressed={active}
                              className={`inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg px-2 text-[13px] font-medium transition-[background-color,color,transform] duration-150 active:scale-[0.97] ${
                                active
                                  ? "bg-[var(--primary)]/[0.12] text-[var(--primary)]"
                                  : "text-[var(--muted-foreground)] hover:bg-[var(--muted)]/55 hover:text-[var(--foreground)]"
                              }`}
                            >
                              <CapButtonIcon size={15} strokeWidth={1.8} className="shrink-0" />
                              <span className="whitespace-nowrap">{t(cap.label)}</span>
                            </button>
                          </Tooltip>
                        );
                      })}

                    {(() => {
                      const loopCaps = capabilities.filter(
                        (cap) => cap.secondary && !cap.legacy,
                      );
                      if (loopCaps.length === 0) return null;
                      const loopSelected = loopCaps.some(
                        (cap) => cap.value === activeCap.value,
                      );
                      return (
                        <div className="relative shrink-0">
                          <Tooltip label={t("More Capabilities")} suppressed={capMenuOpen} side="top">
                            <button
                              ref={capBtnRef}
                              aria-haspopup="menu"
                              aria-expanded={capMenuOpen}
                              onClick={() => onSetCapMenuOpen((v) => !v)}
                              aria-label={t("More Capabilities")}
                              className={`inline-flex h-8 items-center gap-1 rounded-lg px-1.5 text-[13px] font-medium transition-[background-color,color] duration-150 ${
                                capMenuOpen || loopSelected
                                  ? "bg-[var(--primary)]/[0.12] text-[var(--primary)]"
                                  : "text-[var(--muted-foreground)] hover:bg-[var(--muted)]/55 hover:text-[var(--foreground)]"
                              }`}
                            >
                              <Sparkles size={15} strokeWidth={1.8} className="shrink-0" />
                              <ChevronDown
                                size={13}
                                strokeWidth={2}
                                className={`shrink-0 transition-transform duration-200 ${capMenuOpen ? "rotate-180" : ""}`}
                              />
                            </button>
                          </Tooltip>

                          {capMenuOpen && (
                            <div
                              ref={capMenuRef}
                              className="dt-popup-up absolute bottom-full left-0 z-50 mb-1.5 w-[260px] overflow-visible rounded-xl border border-[var(--border)] bg-[var(--popover)] py-1 shadow-lg backdrop-blur-md"
                            >
                              {loopCaps.map((cap) => (
                                <CapMenuItem
                                  key={cap.value}
                                  cap={cap}
                                  selected={activeCap.value === cap.value}
                                  onSelect={handleSelectCapability}
                                />
                              ))}
                            </div>
                          )}
                        </div>
                      );
                    })()}
                  </div>
                )}

              </div>

              <div className={styles.actions}>
                {/* No model picker: one account is provisioned with a single
                    server-side plan, and the learner is only buying "it can
                    solve my problem". Naming the model made them choose among
                    options they cannot evaluate, and the list cost a catalog
                    request on every composer mount. */}
                {contextBudget ? <ContextBudgetChip budget={contextBudget} /> : null}

                <div className="relative shrink-0" ref={cameraMenuRef}>
                  <Tooltip label="拍题 / 导入图片 / 屏幕选题" side="top">
                    <button
                      type="button"
                      onClick={() => setCameraMenuOpen((v) => !v)}
                      aria-haspopup="menu"
                      aria-expanded={cameraMenuOpen}
                      className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-[10px] border border-[var(--border)] px-2.5 text-[12px] font-medium text-[var(--foreground)] transition-[background-color,color,transform] duration-150 hover:bg-[var(--muted)]/55 active:scale-95"
                      aria-label="拍题或导入图片"
                    >
                      <Camera size={15} strokeWidth={1.9} />
                      <span>拍题</span>
                    </button>
                  </Tooltip>
                  {cameraMenuOpen ? (
                    <div className="dt-popup-up absolute bottom-full right-0 z-50 mb-1.5 w-[148px] rounded-xl border border-[var(--border)] bg-[var(--popover)] p-1 shadow-lg backdrop-blur-md">
                      <button
                        type="button"
                        onClick={() => {
                          setCameraMenuOpen(false);
                          setUploadedImage(null);
                          setCameraOpen(true);
                        }}
                        className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12.5px] text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]/55"
                      >
                        <Camera size={15} strokeWidth={1.8} />
                        拍摄
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setCameraMenuOpen(false);
                          handlePickFiles();
                        }}
                        className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12.5px] text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]/55"
                      >
                        <FileUp size={15} strokeWidth={1.8} />
                        导入
                      </button>
                      <button type="button" disabled={!!isStreaming} onClick={()=>{setCameraMenuOpen(false);setScreen({scope:teachingScope})}}
                        className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12.5px] hover:bg-[var(--muted)]/55 disabled:opacity-50">
                        <Monitor size={15}/> 屏幕选题
                      </button>
                    </div>
                  ) : null}
                </div>

                <Tooltip
                  label="上次讲解"
                  description="先输入题目；点这里查同一道题以前讲过的内容"
                  side="top"
                >
                  <button
                    type="button"
                    onClick={() => {
                      const text = (draftTextRef.current || "").trim();
                      if (!text) {
                        focusTextarea();
                        notify("先在输入框里写下题目，再点「上次讲解」。", {
                          tone: "info",
                          durationMs: 4000,
                        });
                        return;
                      }
                      setRecallQuestion(text);
                    }}
                    className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] text-[var(--muted-foreground)] transition-[background-color,color,transform] duration-150 hover:bg-[var(--muted)]/55 hover:text-[var(--foreground)] active:scale-90"
                    aria-label="上次讲解"
                  >
                    <History size={16} strokeWidth={1.9} />
                  </button>
                </Tooltip>

                {sttReady !== false && (controls?.voice !== false || recorder.state !== "idle") && <Tooltip
                  label={recorder.state === "recording" ? t("Stop recording") : t("Record voice")}
                  description={recorder.error || undefined}
                  side="top"
                >
                  <button
                    type="button"
                    onClick={()=>{if(recorder.state==="idle")recordingScope.current=teachingScope;recorder.toggle()}}
                    disabled={listening || recorder.state === "transcribing" || isStreaming}
                    className={`group relative inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] transition-[background-color,color,transform] duration-150 active:scale-90 disabled:opacity-40 ${
                      recorder.state === "recording"
                        ? "bg-red-500/15 text-red-500"
                        : "text-[var(--muted-foreground)] hover:bg-[var(--muted)]/55 hover:text-[var(--foreground)]"
                    }`}
                    aria-label={recorder.state === "recording" ? t("Stop recording") : t("Record voice")}
                  >
                    {recorder.state === "recording" && (
                      <span className="pointer-events-none absolute inset-0 rounded-[10px] border border-red-500/40 animate-pulse" />
                    )}
                    {recorder.state === "transcribing" ? (
                      <Loader2
                        size={16}
                        strokeWidth={1.9}
                        className="animate-spin"
                      />
                    ) : (
                      <Mic size={16} strokeWidth={1.9} />
                    )}
                  </button>
                </Tooltip>}

                {/* The thing you press is the thing that's working is the
                    thing you press to stop — one element for the whole turn,
                    so the button never swaps out from under the cursor at the
                    moment of the click. The glyph crossfades arrow→square in
                    place (both stacked in the same grid cell) and the progress
                    ring moves to the perimeter, where it can spin without
                    fighting the square for the same space. */}
                {queuing && hasIntent ? (
                  <Tooltip label={t("Stop generating")} side="top">
                    <button
                      type="button"
                      onClick={onCancelStreaming}
                      aria-label={t("Stop generating")}
                      className="relative ml-1 inline-grid h-8 w-8 shrink-0 place-items-center rounded-full text-[var(--muted-foreground)] ring-1 ring-inset ring-[var(--border)] transition-colors hover:text-[var(--foreground)] active:scale-95"
                    >
                      <span className="pointer-events-none absolute -inset-[3px] rounded-full border-2 border-[color-mix(in_srgb,var(--primary)_15%,transparent)] border-t-[var(--primary)] animate-spin" />
                      <Square size={10} strokeWidth={2.6} className="fill-current" />
                    </button>
                  </Tooltip>
                ) : null}
                <Tooltip label={sendTitle} side="top">
                  <button
                    type="button"
                    onClick={handleSendButtonClick}
                    disabled={sendState === "idle"}
                    className={`group relative ml-1 inline-grid h-8 w-8 shrink-0 place-items-center rounded-full transition-[background-color,box-shadow,transform] duration-200 active:scale-95 ${SEND_STATE_CLASS[sendState]}`}
                    data-lk-main-send={sendState==="ready" && !awaitingUserReply && !queuing ? "ready" : "waiting"}
                    aria-label={sendLabel}
                  >
                    {sendState === "streaming" && (
                      // Outside the fill, so "still working" reads at a glance
                      // and dims on hover to hand the control back as "stop".
                      <span className="pointer-events-none absolute -inset-[3px] rounded-full border-2 border-[color-mix(in_srgb,var(--primary)_15%,transparent)] border-t-[var(--primary)] animate-spin transition-opacity group-hover:opacity-30" />
                    )}
                    <ArrowUp
                      size={16}
                      strokeWidth={2.5}
                      className={`col-start-1 row-start-1 transition-[opacity,transform] duration-200 ${
                        sendState === "streaming"
                          ? "scale-50 opacity-0"
                          : "scale-100 opacity-100"
                      }`}
                    />
                    <Square
                      size={10}
                      strokeWidth={2.6}
                      className={`col-start-1 row-start-1 fill-current transition-[opacity,transform] duration-200 ${
                        sendState === "streaming"
                          ? "scale-100 opacity-100"
                          : "scale-50 opacity-0"
                      }`}
                    />
                  </button>
                </Tooltip>
              </div>
            </div>
          </div>
        </div>
        {trayMode || (resourceCatalog && resourceSelection && onResourceSelectionChange) || trayCreate || answerMode || partnerLinks || trayEnd ? (
          <ComposerTray
            controls={
              tutorMode
                ? {
                    skills: false,
                    mcp: false,
                    create: false,
                    partners: false,
                    preferences: false,
                    voice: controls?.voice ?? true,
                  }
                : controls
            }
            placement={hasMessages || docked ? "up" : "down"}
            mode={trayMode}
            resources={
              resourceCatalog && resourceSelection && onResourceSelectionChange
                ? { catalog: resourceCatalog, selection: resourceSelection, onChange: onResourceSelectionChange }
                : undefined
            }
            create={trayCreate}
            partners={partnerLinks}
            answer={answerMode}
            end={trayEnd}
          />
        ) : null}
        {screen && screen.scope===teachingScope && !isStreaming && (
          screen.crop ? <CameraCaptureModal open initialImage={{dataUrl:screen.crop,name:"screen-question.jpg"}}
            onClose={closeScreen} onCapture={handleCameraCapture} onExplain={handleCameraExplain}
            requireReading={hintMode || isHintModeOn(hintSessionId)} />
          : <ScreenQuestion close={closeScreen} accept={crop=>setScreen(old=>old && old.scope===currentScope.current ? {...old,crop}:null)}/>
        )}
        <CameraCaptureModal
          open={cameraOpen}
          initialImage={uploadedImage}
          onClose={() => {
            setCameraOpen(false);
            setUploadedImage(null);
          }}
          onCapture={handleCameraCapture}
          onExplain={handleCameraExplain}
          requireReading={hintMode || isHintModeOn(hintSessionId)}
        />
        <SolutionRecallDialog
          open={Boolean(recallQuestion)}
          questionText={recallQuestion || ""}
          childId={getActiveChildId()}
          onClose={() => setRecallQuestion(null)}
          onRetry={() => {
            const text = recallQuestion || "";
            setRecallQuestion(null);
            if (text) sendWithMode(text, { skipSolutionLocate: true });
          }}
        />
      </div>
    </div>
  );
});

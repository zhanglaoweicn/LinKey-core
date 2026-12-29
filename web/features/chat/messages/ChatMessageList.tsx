"use client";

import dynamic from "next/dynamic";
import { UsageFooter } from "./UsageFooter";
import { AnswerFeedback } from "./AnswerFeedback";
import RagSourceStrip from "./RagSourceStrip";
import { VideoLessonProgress } from "./VideoLessonProgress";
import RelatedLessonCard from "./RelatedLessonCard";
import SolveTeachingActions from "./SolveTeachingActions";
import { cumulativeMessageUsage, messageUsage } from "./usage-summary";
import {
  memo,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  BookMarked,
  BookOpen,
  Bot,
  Brain,
  Check,
  ChevronLeft,
  ChevronRight,
  Clapperboard,
  ClipboardList,
  Copy,
  AlertCircle,
  Database,
  Film,
  Loader2,
  MessageSquare,
  Pencil,
  RefreshCcw,
  RotateCcw,
  Shapes,
  ShieldCheck,
  Square,
  UserRound,
  UsersRound,
  X,
  Trash2,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import type { SelectedHistorySession } from "@/components/chat/HistorySessionPicker";
import type { SelectedQuestionEntry } from "@/components/chat/QuestionBankPicker";
import { ActivityFold, FoldCaret } from "@/components/activity";
import { LearningText } from "@/components/common/LearningText";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import { hasMarkdownMath } from "@/lib/latex";
import { visibleQuestionText, withoutGuidedPrompt } from "@/lib/visible-user-content";
import { currentHintTopic, problemKey } from "@/lib/ask-question";
import { useHintMode } from "@/lib/use-hint-mode";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import AssistantResponse from "@/components/common/AssistantResponse";
import {
  InlineFileCardProvider,
  mergeGeneratedFiles,
  unlinkedGeneratedFiles,
} from "@/components/common/InlineFileCard";
import Tooltip from "@/shared/ui/Tooltip";
import type {
  MessageAttachment,
  MessageRequestSnapshot,
} from "@/features/chat/ChatStateAdapter";
import { apiFetch, apiUrl } from "@/lib/api";
import { notify } from "@/lib/notifications";
import { docIconFor } from "@/lib/doc-attachments";
import { isQuoteAttachment, quoteText } from "@/lib/quote-attachments";
import { QUOTE_RULE_CLASS } from "@/components/chat/home/QuotedPassage";

import {
  GeneratedOutputFileActions,
  supportsGeneratedOutputActions,
} from "@/components/chat/GeneratedOutputFileActions";
import { PlayAudioButton } from "@/components/voice/SpeechButton";
export { PlayAudioButton } from "@/components/voice/SpeechButton";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { getActiveChildId } from "@/lib/tutor-profile-api";
import { useVoicePlaybackRate, VOICE_PLAYBACK_RATES } from "@/hooks/useVoicePlaybackRate";
import { extractMathAnimatorResult } from "@/lib/math-animator-types";
import { questionRecord } from "@/lib/question-record";
import { indexSolutions } from "@/lib/solution-history";
import { extractVideoLessonResult } from "@/lib/video-lesson-types";
import {
  extractQuizQuestions,
  extractQuizTurnId,
  extractStreamingQuizQuestions,
} from "@/lib/quiz-types";
import { extractVisualizeResult, visualizeResultFromContent } from "@/lib/visualize-types";
import type { StreamEvent } from "@/features/chat/model/protocol";
import { hasVisibleMarkdownContent } from "@/lib/markdown-display";
import type { SelectedBookReference } from "@/lib/book-references";
import type { SessionSummary } from "@/lib/session-api";
import MessageThreadMarker from "./MessageThreadMarker";
import { buildVisiblePath, type SiblingInfo } from "@/lib/message-branches";
import { turnAnchorKey } from "@/lib/chat-outline";
import { readingPassageHref } from "@/lib/reading-citations";
import { shouldSubmitOnEnter } from "@/lib/composer-keyboard";
import { useImeComposing } from "@/lib/use-ime-composing";
import type { SpaceMemoryFile } from "@/lib/space-items";
import {
  AskUserOptions,
  extractAskUserPayload,
  extractMessageSegments,
  leadingTraceEvents,
  type MessageSegment,
} from "@/components/chat/home/AskUserOptions";
import {
  collectMasteryAnswerRejections,
  collectMasteryGrades,
  collectMasterySkips,
  extractMasteryQuestion,
  type MasteryGradeResult,
  type MasteryAnswerRejection,
  type MasteryQuestion,
} from "@/lib/mastery-question";
import { SetupCredentialCard } from "@/components/chat/home/SetupCredentialCard";
import { extractSetupCredential } from "@/lib/setup-signals";
import { PartnerDraftCard } from "@/components/chat/home/PartnerDraftCard";
import { extractPartnerDraft } from "@/lib/partner-draft";
import { CreationDraftCard } from "@/components/chat/home/CreationDraftCard";
import { extractCreationDraft } from "@/lib/creation-draft";
import { extractMasteryHandoffs } from "@/lib/mastery-handoff";
import ContextReferenceTree, {
  type ContextTreeItem,
} from "@/components/chat/home/ContextReferenceTree";
import {
  AssistantActivity,
  NestedTraceFlow,
  TraceFlow,
} from "@/features/chat/trace/TracePresentation";
import { hasSettledFinalRound } from "@/features/chat/trace/selectors";
import type { MessageTraceMetadata } from "@/features/chat/trace/memory";
import { supportsSubmissionReplacement, type OrphanedFailedTurn } from "@/lib/session-api";
import { agentGlyph } from "@/components/agents/agent-icons";
import { useConsultationReference } from "@/hooks/useConsultationReference";
import { useConnectedAgentKinds } from "@/hooks/useConnectedAgentKinds";
import { usePartner } from "@/hooks/usePartnerRoster";
import { AnswererMark } from "@/features/chat/trace/AnswererMark";
import { answererOf, parseAnswerBy } from "@/features/chat/trace/answerer";
import {
  authoritativeResearchReport,
  isConfirmedResearchFollowup,
  researchFollowupStatus,
} from "@/lib/deep-research-report";

const MathAnimatorViewer = dynamic(
  () => import("@/components/math-animator/MathAnimatorViewer"),
  { ssr: false },
);
const MasteryQuestionCard = dynamic(
  () => import("@/components/chat/home/MasteryQuestionCard"), { ssr: false },
);
const MasterySourcePresentation = dynamic(
  () => import("@/components/chat/home/MasterySourcePresentation").then(module => module.MasterySourcePresentation),
  { ssr: false },
);
const MasterySourcePages = dynamic(
  () => import("@/components/chat/home/MasterySourcePresentation").then(module => module.MasterySourcePages),
  { ssr: false },
);
const MasteryHandoffCards = dynamic(
  () => import("@/components/chat/home/MasteryHandoffCard").then(module => module.MasteryHandoffCards),
  { ssr: false },
);
const RagSourceFigures = dynamic(
  () => import("@/components/chat/RagSourceFigures").then((module) => module.RagSourceFigures),
  { ssr: false },
);
const QuizViewer = dynamic(() => import("@/components/quiz/QuizViewer"), {
  ssr: false,
});

const ResearchOutlineEditor = dynamic(
  () => import("@/components/research/ResearchOutlineEditor"),
  { ssr: false },
);
const VisualizationViewer = dynamic(
  () => import("@/components/visualize/VisualizationViewer"),
  { ssr: false },
);
const VideoLessonViewer = dynamic(
  () => import("@/components/video-lesson/VideoLessonViewer"),
  { ssr: false },
);


interface ChatMessageItem {
  id?: number;
  role: "user" | "assistant" | "system";
  content: string;
  capability?: string;
  events?: StreamEvent[];
  trace?: MessageTraceMetadata;
  attachments?: MessageAttachment[];
  requestSnapshot?: MessageRequestSnapshot;
  parentMessageId?: number | null;
  /** The server never accepted this submission (#1594) — rendered as an
   *  unsent message, not an ordinary sent one. */
  failedSubmission?: boolean;
  failedSubmissionNeedsReview?: boolean;
  orphanedFailedTurn?: OrphanedFailedTurn;
}

interface NotebookReferenceGroup {
  notebookId: string;
  notebookName: string;
  count: number;
}

/**
 * 学生端是否展示模型的探索轨迹（思考、工具调用、过程话术）。
 *
 * 2026-11-27 真机：轨迹里出现"我先确认工作区""图片里没有地质图，我不能
 * 凭空猜测"，而同一轮的答案是对的——两段话互相矛盾，学生会以为讲错了。
 * K12 产品默认隐藏；调成 true 只用于开发排查。
 */
const SHOW_MODEL_PROCESS = false;

const MODE_BADGE_LABELS: Record<string, string> = {
  chat: "Chat",
  ask_questions: "Ask Questions",
  deep_solve: "Deep Solve",
  deep_question: "Quiz Generation",
  deep_research: "Deep Research",
  math_animator: "Math Animator",
  video_lesson: "Video Lesson",
  visualize: "Visualize",
  mastery_path: "Mastery Path",
  immersive_reading: "Immersive Reading",
};

// Returns the i18n key (and a sensible fallback) for the capability badge
// shown above the user's message. Callers must run `t(...)` on the result.
// Exported so the turn navigator's hover card labels a turn with exactly
// the same wording the bubble carries.
//
// A capability with no entry is title-cased rather than printed raw: an
// unlisted mode used to surface its internal id ("immersive_reading") in the
// conversation, which reads as a bug to everyone who sees it.
/**
 * What a run of working-out actually contains, for the memo below.
 *
 * Prose is identified by its length rather than its text because a streamed
 * segment only ever grows; a run of steps by how many events it holds.
 *
 * ``settled`` says a turn has moved on to writing its answer, and then only
 * the shape matters. The region a turn is working in stays open in the event
 * stream and keeps absorbing everything that arrives, so a finished run of
 * steps went on counting the answer's own deltas — 3300 events for a trace
 * drawing two rows — and reported itself as changed on every one of them.
 * Nothing below the answer can alter the working-out above it: a new round
 * would take the answer back into the process, which moves the shape.
 */
/**
 * The width of an ActivityRow's mark column: the 15px dot cell, the 10px gap
 * after it, and the 2px the stack insets itself by. Pulling a row left by
 * this lands its text on the same edge as the prose around it.
 */
const ROW_GUTTER = 27;

function processContentKey(
  segments: MessageSegment[],
  settled: boolean,
): string {
  return segments
    .map((seg) =>
      seg.kind === "ask_user"
        ? `q${seg.key}:${JSON.stringify(seg.data)}`
        : settled
          ? seg.key
          : seg.kind === "text"
            ? `t${seg.key}:${seg.text.length}`
            : seg.kind === "trace"
              ? `r${seg.key}:${seg.events.length}`
              : seg.key,
    )
    .join("|");
}

/**
 * Prose and the steps it introduced, in the order they were written.
 *
 * Spacing is owned here rather than left to each piece. Markdown carries a
 * bottom margin and the trace rows carried only a top one, so a row sat 24px
 * below the sentence that introduced it and flush against the one that
 * followed — reading as a heading for the next paragraph instead of as the
 * step between them. Both margins are stripped and one gap governs the whole
 * column, so the rhythm is even whichever way you read it.
 *
 * Alignment is owned here too, for the same reason. A trace row carries its
 * own mark column, so its text started {@link ROW_GUTTER}px right of the
 * prose above it and the column had four left edges inside 42px — the rule,
 * the prose, the dots, the row text. Read down it, every other line stepped
 * sideways. The rows are pulled back by exactly that gutter instead, which
 * leaves two edges: one content edge that prose and steps share, and the
 * dots hanging in the margin beside it, which is what a bullet gutter is.
 *
 * Memoized on what it holds rather than on the props it is handed.
 * ``messageSegments`` is rebuilt from scratch on every streamed delta, so the
 * working-out — which stops changing the moment a turn starts writing its
 * answer — arrived as a brand-new element tree on every frame of that answer.
 * React cannot skip a subtree whose elements it has never seen, so the whole
 * trace re-rendered for the answer's full length: profiled over one 35s turn,
 * 2905 renders costing 10.3s, none of which changed a pixel.
 *
 * ``events`` is deliberately left out of the comparison. It is read only to
 * verify reading-material locators, and anything that could verify one is a
 * tool call — which lands in a run of steps and moves the key on its own.
 */
const ProcessBody = memo(
  function ProcessBody({
    segments,
    events,
    language,
    isStreaming,
    readingMaterialId,
    readingMaterialRevision,
  }: {
    segments: MessageSegment[];
    events: StreamEvent[];
    /** The turn has moved on to its answer, so this run is finished. */
    settled: boolean;
    language?: string;
    isStreaming?: boolean;
    readingMaterialId?: string;
    readingMaterialRevision?: number;
  }) {
    return (
      <div
        className="flex flex-col gap-3"
        // The padding is the content edge — where prose starts and where a
        // row's text is pulled back to. Wide enough to hold the dots.
        style={{ paddingLeft: ROW_GUTTER }}
      >
        {segments.map((seg) =>
          seg.kind === "text" ? (
            <div key={seg.key} className="[&_.md-renderer>*:last-child]:mb-0">
              <AssistantResponse
                content={seg.text}
                language={language}
                isStreaming={isStreaming}
                readingMaterialId={readingMaterialId}
                readingMaterialRevision={readingMaterialRevision}
                events={events}
              />
            </div>
          ) : seg.kind === "trace" ? (
            <div
              key={seg.key}
              className="[&>div]:mb-0"
              style={{ marginLeft: -ROW_GUTTER }}
            >
              <TraceFlow events={seg.events} isStreaming={isStreaming} />
            </div>
          ) : seg.kind === "ask_user" && seg.data.resolved ? (
            <AskUserOptions
              key={seg.key}
              data={seg.data}
              onSubmit={() => false}
            />
          ) : null,
        )}
      </div>
    );
  },
  (a, b) =>
    a.language === b.language &&
    a.isStreaming === b.isStreaming &&
    a.settled === b.settled &&
    a.readingMaterialId === b.readingMaterialId &&
    a.readingMaterialRevision === b.readingMaterialRevision &&
    processContentKey(a.segments, a.settled) ===
      processContentKey(b.segments, b.settled),
);

/**
 * A run of working-out that folds itself away.
 *
 * Used for the runs that follow a card — the leading run rides in the
 * message's activity header instead, which is already a disclosure and
 * already pinned at the top, so the common turn shows one line of chrome
 * rather than two.
 */
function ProcessFold({
  segments,
  settled,
  children,
}: {
  segments: MessageSegment[];
  /** The turn has moved on: fold by default, and say what is inside. */
  settled: boolean;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const [userOpen, setUserOpen] = useState<boolean | null>(null);
  const open = userOpen ?? !settled;
  const toolCalls = countProcessToolCalls(segments);

  return (
    <div className="mb-3">
      {/* Same shape as the activity header this fold echoes: the label first,
          the caret after it. The header has an orb holding the left column,
          so a leading caret here would make the two controls read as two
          different kinds of thing. */}
      <button
        type="button"
        onClick={() => setUserOpen(!open)}
        aria-expanded={open}
        className="group/act flex items-center gap-2 text-left text-[12px] font-medium text-[var(--muted-foreground)]/55 transition-colors hover:text-[var(--foreground)]"
      >
        {toolCalls > 0
          ? t("{{count}} tool calls", { count: toolCalls })
          : t("Working notes")}
        <FoldCaret open={open} />
      </button>
      <ActivityFold open={open}>
        <div className="pt-1">{children}</div>
      </ActivityFold>
    </div>
  );
}

/**
 * What the learner sent while this turn was working, where the turn read it.
 *
 * Drawn as the learner's own bubble, only smaller, so the reply reads as one
 * conversation: the work above was done before it arrived, and everything
 * below was written knowing it.
 */
function SentMidTurn({ messages }: { messages: string[] }) {
  const { t } = useTranslation();
  return (
    <div data-sent-mid-turn="true" className="my-3 flex flex-col items-end gap-1">
      <span className="pr-1 text-[11px] text-[var(--muted-foreground)]">
        {t("You, while it worked")}
      </span>
      {messages.map((text, index) => (
        <div
          key={index}
          dir="auto"
          className="max-w-[85%] whitespace-pre-wrap rounded-2xl bg-[var(--secondary)] px-3.5 py-2 text-[13.5px] leading-relaxed text-[var(--foreground)]"
        >
          <LearningText size={13.5}>{text}</LearningText>
        </div>
      ))}
    </div>
  );
}

/**
 * One row of the assistant message: a run of working-out, a card, or answer
 * prose. Cards and the answer stand on their own; a process run is what the
 * turn did before either of them and folds away once the turn has settled.
 */
type MessageBlock =
  | { kind: "process"; key: string; segments: MessageSegment[] }
  | { kind: "card"; key: string; segment: MessageSegment }
  | { kind: "answer"; key: string; segment: MessageSegment };

/**
 * Split a message into its blocks.
 *
 * A mastery question ends its turn, so the prose introducing it is teaching,
 * not commentary awaiting a later answer. Keep learner-facing text since the
 * previous card outside the fold even when tool work separates its parts.
 * Reasoning and tool payloads are trace segments and still fold normally.
 * Answered clarifications belong to the same process as the
 * work before and after them; only pending cards stand outside the fold.
 */
function buildMessageBlocks(
  segments: MessageSegment[],
  answerStart: number,
  isMastery: boolean,
): MessageBlock[] {
  const teaching = new Set<number>();
  const preserveTeachingBefore = (index: number) => {
    let before = index - 1;
    while (before >= 0 && segments[before].kind === "trace") before -= 1;
    // Later tool work cannot demote an already-written lesson into working
    // notes in a Mastery turn. Ordinary chat preserves only the immediate
    // introduction to its question, keeping earlier exploration folded.
    while (before >= 0) {
      const preceding = segments[before];
      if (preceding.kind === "text") teaching.add(before);
      else if (!isMastery || preceding.kind !== "trace") break;
      before -= 1;
    }
  };
  segments.forEach((segment, index) => {
    if (segment.kind === "mastery_question") preserveTeachingBefore(index);
  });
  // Keep Mastery teaching/feedback visible before an assessment arrives and
  // when a turn ends with bookkeeping without posing an assessment at all.
  if (isMastery) preserveTeachingBefore(segments.length);
  const blocks: MessageBlock[] = [];
  let run: MessageSegment[] = [];
  const flush = () => {
    if (!run.length) return;
    blocks.push({ kind: "process", key: `p-${run[0].key}`, segments: run });
    run = [];
  };
  segments.slice(0, answerStart).forEach((segment, index) => {
    if (
      (segment.kind === "ask_user" && !segment.data.resolved) ||
      segment.kind === "mastery_question" ||
      // A presented lesson page is part of the lesson, not working-out.
      segment.kind === "source_view" ||
      // The learner's own words are conversation, not working-out to fold.
      segment.kind === "user_input"
    ) {
      flush();
      blocks.push({ kind: "card", key: segment.key, segment });
      return;
    }
    if (teaching.has(index)) {
      flush();
      blocks.push({ kind: "answer", key: segment.key, segment });
      return;
    }
    run.push(segment);
  });
  flush();
  segments.slice(answerStart).forEach((segment) => {
    blocks.push({ kind: "answer", key: segment.key, segment });
  });
  return blocks;
}

/**
 * How many steps a run of working-out took, for the line that names it.
 *
 * Steps only. Counting the paragraphs of commentary alongside them read as a
 * measure of how much was said rather than how much was done, which is the
 * thing a reader is deciding whether to open.
 */
function countProcessToolCalls(segments: MessageSegment[]): number {
  let toolCalls = 0;
  for (const segment of segments) {
    if (segment.kind !== "trace") continue;
    for (const event of segment.events) {
      if (event.type === "tool_call") toolCalls += 1;
    }
  }
  return toolCalls;
}

export function getModeBadgeLabel(capability?: string | null): string {
  if (!capability) return MODE_BADGE_LABELS.chat;
  const known = MODE_BADGE_LABELS[capability];
  if (known) return known;
  return capability
    .split("_")
    .filter(Boolean)
    .map((word) => word[0].toUpperCase() + word.slice(1))
    .join(" ");
}

function imageSrcForAttachment(attachment: MessageAttachment): string | null {
  if (attachment.url) {
    if (
      attachment.url.startsWith("http") ||
      attachment.url.startsWith("blob:") ||
      attachment.url.startsWith("data:")
    ) {
      return attachment.url;
    }
    return apiUrl(attachment.url);
  }

  const base64 = attachment.base64?.trim();
  if (!base64) return null;
  if (base64.startsWith("data:")) return base64;
  return `data:${attachment.mime_type || "image/png"};base64,${base64}`;
}

/** Format a byte count for a file card subtitle (e.g. "14 KB"). */
function formatFileSize(bytes?: number): string {
  if (!bytes || bytes <= 0) return "";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${unit === 0 ? value : value.toFixed(1)} ${units[unit]}`;
}

/** "LinKey_Introduction.pdf" → "LinKey Introduction" — the card title
 * reads like a document name; the extension already shows in the subtitle. */
function humanizeFilename(filename: string): string {
  const stem = filename.replace(/\.[A-Za-z0-9]{1,8}$/, "");
  return (
    stem
      .replace(/[_-]+/g, " ")
      .replace(/\s{2,}/g, " ")
      .trim() || filename
  );
}

/**
 * Files the assistant produced this turn (exec/code/media artifacts),
 * rendered as openable cards under the message — click to open in the Viewer
 * side panel, same path as user uploads. Sources: persisted ``generated``
 * attachments on the message (durable) merged with artifacts from streamed
 * tool_result events (live, while the turn is still running), deduped by URL.
 *
 * An image the reply already embeds with ``![](...)`` is drawn there, so its
 * card is left out; showing both reads as the figure appearing twice.
 */
export function GeneratedFileCards({
  attachments,
  events,
  content,
  onOpen,
}: {
  attachments: MessageAttachment[];
  events?: StreamEvent[];
  /** The reply text, used to tell which images are already shown inline. */
  content?: string;
  onOpen?: (attachment: MessageAttachment) => void;
}) {
  const { t } = useTranslation();
  const files = useMemo(() => {
    const merged = mergeGeneratedFiles(attachments, events);
    if (!content) return merged;
    const unlinked = new Set(unlinkedGeneratedFiles(content, merged, { imagesOnly: true }));
    return merged.filter(
      (file) => !file.mime_type?.startsWith("image/") || unlinked.has(file),
    );
  }, [attachments, events, content]);
  if (!files.length) return null;
  return (
    <div className="mt-3 flex flex-col gap-2">
      {files.map((a, i) => {
        const filename = a.filename || t("File");
        const key = a.workspace_item_id || a.id || a.url || `gen-${i}`;
        const mime = a.mime_type || "";
        const mediaSrc = imageSrcForAttachment(a);
        const caption = a.caption?.trim() || "";

        // Generated media renders inline; other MIME types use a file card.
        if (mime.startsWith("image/") && mediaSrc) {
          return (
            <div key={key} className="w-full max-w-[min(520px,90%)]">
              <button
                type="button"
                onClick={onOpen ? () => onOpen(a) : undefined}
                className="group block w-full overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)] text-left shadow-sm transition hover:border-[var(--border)]"
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={mediaSrc}
                  alt={filename}
                  loading="lazy"
                  className="block max-h-[360px] w-full bg-[var(--background)] object-contain"
                />
                <span className="flex items-center justify-between gap-2 px-3 py-2">
                  <span className="min-w-0">
                    <span className="block truncate text-[12.5px] font-medium text-[var(--foreground)]">
                      {a.title || humanizeFilename(filename)}
                    </span>
                    {caption ? (
                      <span className="block truncate text-[11px] text-[var(--muted-foreground)]">
                        {caption}
                      </span>
                    ) : null}
                  </span>
                  <span className="shrink-0 text-[11px] text-[var(--muted-foreground)] transition group-hover:text-[var(--foreground)]">
                    {t("Open")}
                  </span>
                </span>
              </button>
              {supportsGeneratedOutputActions(a) ? (
                <GeneratedOutputFileActions url={a.url || ""} />
              ) : null}
            </div>
          );
        }

        if (mime.startsWith("video/") && mediaSrc) {
          return (
            <div
              key={key}
              className="w-full max-w-[min(520px,90%)] overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)] shadow-sm"
            >
              <video
                src={mediaSrc}
                controls
                preload="metadata"
                className="block max-h-[360px] w-full bg-black"
              />
              <button
                type="button"
                onClick={onOpen ? () => onOpen(a) : undefined}
                className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left transition hover:bg-[var(--muted)]/30"
              >
                <span className="min-w-0">
                  <span className="block truncate text-[12.5px] font-medium text-[var(--foreground)]">
                    {a.title || humanizeFilename(filename)}
                  </span>
                  {caption ? (
                    <span className="block truncate text-[11px] text-[var(--muted-foreground)]">
                      {caption}
                    </span>
                  ) : null}
                </span>
                <span className="shrink-0 text-[11px] text-[var(--muted-foreground)]">
                  {t("Open")}
                </span>
              </button>
              {supportsGeneratedOutputActions(a) ? (
                <GeneratedOutputFileActions url={a.url || ""} />
              ) : null}
            </div>
          );
        }

        const spec = docIconFor(filename);
        const Icon = spec.Icon;
        const size = formatFileSize(a.size_bytes);
        return (
          <div key={key} className="w-full max-w-[min(520px,90%)]">
            <button
              type="button"
              onClick={onOpen ? () => onOpen(a) : undefined}
              className="group flex w-full items-center gap-3 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2.5 text-left shadow-sm transition hover:border-[var(--border)] hover:bg-[var(--muted)]/30"
            >
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--background)]">
                <Icon className={`h-[18px] w-[18px] ${spec.tint}`} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-medium text-[var(--foreground)]">
                  {a.title || humanizeFilename(filename)}
                </span>
                <span className="block text-[11px] text-[var(--muted-foreground)]">
                  {caption || spec.label}
                  {size ? ` · ${size}` : ""}
                </span>
              </span>
              <span className="shrink-0 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[11.5px] font-medium text-[var(--foreground)] transition group-hover:bg-[var(--muted)]/40">
                {t("Open")}
              </span>
            </button>
            {supportsGeneratedOutputActions(a) ? (
              <GeneratedOutputFileActions url={a.url || ""} />
            ) : null}
          </div>
        );
      })}
    </div>
  );
}

export const AssistantMessage = memo(function AssistantMessage({
  msg,
  isStreaming,
  tutorMode = false,
  outlineStatus,
  sessionId,
  language,
  onConfirmOutline,
  onSubmitUserReply,
  onAnswerMasteryQuestion,
  onSkipMasteryQuestion,
  onChallengeMasteryQuestion,
  researchRequestSnapshot,
  onTraceToggle,
  onRetryVideoLesson,
  onSwapVisualization,
  illustrationSource,
  masteryGrades,
  masterySkips,
  masteryAnswerRejections,
  onPreviewAttachment,
}: {
  msg: {
    id?: number;
    content: string;
    capability?: string;
    events?: StreamEvent[];
    trace?: MessageTraceMetadata;
  };
  isStreaming?: boolean;
  /** 学生壳挂载时隐藏通向旧页的消息卡片（同 ChatMessageList.tutorMode）。 */
  tutorMode?: boolean;
  /**
   * Every mastery verdict in the conversation, by question id. Collected once
   * for the whole list because a question answered in the composer is graded a
   * turn later than it was posed, and its card should still show the answer.
   */
  masteryGrades?: Map<string, MasteryGradeResult>;
  /** Every question the learner dropped, by id — collected the same way and
   *  for the same reason: the skip lands on a later turn than the card. */
  masterySkips?: Set<string>;
  masteryAnswerRejections?: Map<string, MasteryAnswerRejection>;
  outlineStatus?: "editing" | "researching" | "done" | "failed";
  sessionId?: string | null;
  language?: string;
  researchRequestSnapshot?: MessageRequestSnapshot | null;
  /** Notified when a persisted trace is opened or collapsed. Takes the id so
   *  the list can hand one callback to every row — see ``handleTraceToggle``. */
  onTraceToggle?: (messageId: number, open: boolean) => void;
  onConfirmOutline?: (
    outline: Array<{ title: string; overview: string }>,
    topic: string,
    researchConfig?: Record<string, unknown> | null,
    requestSnapshot?: MessageRequestSnapshot | null,
  ) => void;
  /**
   * Submit a reply for a turn that is paused on ``ask_user``. Wired
   * through from the page so the card's option-buttons / free-text
   * input can deliver the user's selection back to the backend over
   * the unified WebSocket. Triggers a same-turn resume (no new user
   * bubble). Accepts either a flat string (legacy single-question) or
   * a structured object with per-question ``answers`` (v2 path).
   */
  onSubmitUserReply?: (
    reply:
      | string
      | {
          text?: string;
          answers?: Array<{ questionId: string; text: string }>;
        },
  ) => void | boolean | Promise<void | boolean>;
  /**
   * Answer a mastery question card. Unlike ``onSubmitUserReply`` this does
   * NOT resume a paused turn — posing a mastery question ends its turn, so
   * the answer starts the next one, exactly as typing it would. That is what
   * keeps the learner free to answer, ask something else, or come back later.
   */
  onAnswerMasteryQuestion?: (answer: {
    questionId: string;
    text: string;
    answers?: Array<{ questionId: string; text: string }>;
  }) => void | boolean | Promise<void | boolean>;
  /** Drop a question the learner does not want to answer. Same turn-starting
   *  shape as answering it, because the engine holds one open question per
   *  path: without this the tutor's next question is this same one again. */
  onSkipMasteryQuestion?: (
    questionId: string,
  ) => void | boolean | Promise<void | boolean>;
  onChallengeMasteryQuestion?: (questionId: string) => void | boolean | Promise<void | boolean>;
  /** Retry a failed video-lesson turn from its progress card. */
  onRetryVideoLesson?: () => void;
  /** Re-run the same question with an explicit visualizer (“换一种讲法”). */
  onSwapVisualization?: (renderMode: string, feedback?: string) => void;
  /** 原题裁图：画图结果里的“生成教材插图”用它做 Seedream 图生图参考。 */
  illustrationSource?: string;
  /** Open a retrieved source figure in the attachment previewer. */
  onPreviewAttachment?: (attachment: MessageAttachment) => void;
}) {
  const { t } = useTranslation();
  const hintMode = useHintMode(sessionId);
  const events = useMemo(() => msg.events ?? [], [msg.events]);
  const readingMaterialId = researchRequestSnapshot?.readingMaterialId;
  const readingMaterialRevision =
    researchRequestSnapshot?.readingMaterialRevision;
  const resultEvent = useMemo(
    () => msg.events?.find((event) => event.type === "result") ?? null,
    [msg.events],
  );

  const outlinePreview = useMemo(() => {
    if (msg.capability !== "deep_research" || !resultEvent) return null;
    const meta = resultEvent.metadata as Record<string, unknown> | undefined;
    if (!meta?.outline_preview) return null;
    return {
      sub_topics: (meta.sub_topics ?? []) as Array<{
        title: string;
        overview: string;
      }>,
      topic: String(meta.topic ?? ""),
      research_config: (meta.research_config ?? null) as Record<
        string,
        unknown
      > | null,
    };
  }, [msg.capability, resultEvent]);

  const quizQuestions = useMemo(() => {
    if (msg.capability !== "deep_question") return null;
    // Once the final result event lands, it's authoritative — it carries
    // the canonical summary.results[]. Until then, accumulate questions
    // from the live ``quiz_question_emitted`` content events so the
    // QuizViewer can render each card the moment it's generated.
    if (resultEvent) return extractQuizQuestions(resultEvent.metadata);
    return extractStreamingQuizQuestions(msg.events ?? []);
  }, [msg.capability, msg.events, resultEvent]);

  // Turn identity for the quiz card. Derived from the streamed events, not
  // just the final result event — during generation the result hasn't landed
  // yet, and a null turn id would let the QuizViewer fall back to
  // session-wide notebook state from a previous quiz (issue #677).
  const quizTurnId = useMemo(() => {
    if (msg.capability !== "deep_question") return null;
    return extractQuizTurnId(msg.events);
  }, [msg.capability, msg.events]);

  const mathAnimatorResult = useMemo(() => {
    if (msg.capability !== "math_animator" || !resultEvent) return null;
    return extractMathAnimatorResult(resultEvent.metadata);
  }, [msg.capability, resultEvent]);

  const visualizeResult = useMemo(() => {
    if (msg.capability !== "visualize") return null;
    const fromEvent = resultEvent
      ? extractVisualizeResult(resultEvent.metadata)
      : null;
    return fromEvent || visualizeResultFromContent(msg.content);
  }, [msg.capability, msg.content, resultEvent]);

  const isVideoLesson = useMemo(
    () =>
      msg.capability === "video_lesson" ||
      events.some((event) => event.source === "video_lesson"),
    [msg.capability, events],
  );

  const videoLessonResult = useMemo(() => {
    // A one-turn capability or a resumed turn may still have the composer's
    // chat label. The capability that emitted the result is authoritative.
    // Ignore earlier intermediate results that do not carry a playable page.
    for (let index = events.length - 1; index >= 0; index -= 1) {
      const event = events[index];
      if (event.type !== "result" ||
          (event.source !== "video_lesson" && msg.capability !== "video_lesson")) continue;
      const lesson = extractVideoLessonResult(event.metadata);
      if (lesson) return lesson;
    }
    return null;
  }, [msg.capability, events]);

  // Detect the ``ask_user`` terminator payload: when the assistant turn
  // ended via the ``ask_user`` tool, this is the question the user is
  // expected to answer next. Render option chips below the message.
  const askUserPayload = useMemo(
    () => extractAskUserPayload(msg.events, { streaming: isStreaming }),
    [msg.events, isStreaming],
  );
  // A graded mastery question travels on the same pause channel as a
  // clarifying one: the study card that renders it shows the objective, the
  // attempt and the verdict, none of which the generic card has anywhere to
  // put.
  //
  // Only the last one is read here, for the surfaces that pin a single card
  // below the body. The default surface renders a card per segment instead —
  // a turn resumes on this same message after every answer, so working one
  // objective leaves a run of questions, and each card must show the question
  // it actually asked.
  const latestMasteryQuestion = useMemo(
    () => extractMasteryQuestion(msg.events),
    [msg.events],
  );
  // ``false`` — never a silent no-op — so a card with nowhere to send its
  // answer reopens instead of spinning forever. See ``submitUserReply``.
  const submitReply = useCallback(
    (reply: {
      text?: string;
      answers?: Array<{ questionId: string; text: string }>;
    }) => (onSubmitUserReply ? onSubmitUserReply(reply) : false),
    [onSubmitUserReply],
  );
  // The card is answered by sending the next message, so "already answered"
  // cannot come from a resolved pause any more — the turn that posed it is
  // long over. The verdict is the durable signal, and it survives a reload.
  const renderMasteryCard = useCallback(
    (question: MasteryQuestion) => {
      const grade = masteryGrades?.get(question.questionId) ?? null;
      return (
        <MasteryQuestionCard
          question={question}
          grade={grade}
          answered={Boolean(grade) && grade?.complete !== false && grade?.final !== false}
          skipped={masterySkips?.has(question.questionId) ?? false}
          submittedAnswer={grade?.learnerAnswer ?? ""}
          rejectionKey={!grade || grade.complete === false || grade.final === false ? masteryAnswerRejections?.get(question.questionId)?.retryKey : undefined}
          onSubmit={({ text, answers }) =>
            onAnswerMasteryQuestion
              ? onAnswerMasteryQuestion({
                  questionId: question.questionId,
                  text: String(text ?? ""),
                  ...(question.questionType === "group" ? { answers } : {}),
                })
              : false
          }
          onSkip={onSkipMasteryQuestion}
          onChallenge={onChallengeMasteryQuestion}
        />
      );
    },
    [
      masteryGrades,
      masterySkips,
      masteryAnswerRejections,
      onAnswerMasteryQuestion,
      onSkipMasteryQuestion,
  onChallengeMasteryQuestion,
    ],
  );
  // Set by ``request_credential`` when a configuration step needs a secret the
  // assistant must not handle itself.
  const setupCredential = useMemo(
    () => extractSetupCredential(msg.events),
    [msg.events],
  );

  const partnerDraft = useMemo(
    () => extractPartnerDraft(msg.events),
    [msg.events],
  );

  const creationDraft = useMemo(
    () => extractCreationDraft(msg.events),
    [msg.events],
  );


  // Set by the mastery navigation tools when the learner asked to be taken
  // back to something they are studying. The offer carries a
  // destination, a reason, an editable opening line — for the surface that
  // actually teaches it.
  const masteryHandoffs = useMemo(
    () => extractMasteryHandoffs(msg.events),
    [msg.events],
  );

  const body = msg.content;

  // Interleaved segments for the default chat surface: the message is laid
  // out in the order it was written — what LinKey said it was about to do,
  // the work it then did, what it found, and so on down to the closing answer.
  // Only walked when this message will actually render through the default
  // branch (the research / quiz / animator / visualize branches have their own
  // layout and pin their cards elsewhere).
  const useInlineSegments =
    !outlinePreview &&
    !mathAnimatorResult &&
    !visualizeResult &&
    !videoLessonResult &&
    !(quizQuestions && quizQuestions.length > 0);
  const messageSegments = useMemo(
    () =>
      useInlineSegments
        ? extractMessageSegments(msg.events, msg.content, {
            streaming: isStreaming,
          })
        : [],
    [useInlineSegments, msg.events, msg.content, isStreaming],
  );
  // Pages already drawn at the tool call that presented them; the fallback
  // below only stacks the ones this layout had no place for.
  const placedSourcePages = useMemo(() => {
    const urls = new Set<string>();
    if (!useInlineSegments) return urls;
    for (const seg of messageSegments) {
      if (seg.kind === "source_view") seg.pages.forEach(page => urls.add(page.preview_url));
    }
    return urls;
  }, [useInlineSegments, messageSegments]);
  // Either card kind: a clarifying ask_user, or a posed mastery question.
  const hasInlineCards =
    useInlineSegments &&
    messageSegments.some(
      (seg) => seg.kind === "ask_user" || seg.kind === "mastery_question",
    );
  // Lay the body out from the segments whenever there is more to place than
  // one run of prose. A message with nothing but text gets the plain body
  // branch below, which is the same thing with less machinery.
  const useSegmentLayout =
    useInlineSegments && messageSegments.some((seg) => seg.kind !== "text");
  // Every trace row now renders inline, where the work happened. The header
  // block keeps its status line and nothing else — leaving rows up there too
  // would show each step twice.
  const headerTraceEvents = useMemo(
    () =>
      useSegmentLayout ? leadingTraceEvents(events, messageSegments) : undefined,
    [useSegmentLayout, messageSegments, events],
  );

  // Where the working-out stops and the answer starts.
  //
  // Everything a turn writes is worth watching while it works, and almost
  // none of it is worth re-reading afterwards. So the two are separate
  // layers: the process stays open and streams live, then folds itself into
  // one line the moment the turn settles into its closing answer.
  //
  // The boundary is the trailing run of prose — the text after the last step —
  // and it is structural, not timed: whatever is being written right now is
  // always placed as the answer, from its first character.
  // Teaching before a mastery question is also answer prose; the block
  // builder preserves it separately because that card ends the turn.
  //
  // Waiting for the terminal round before promoting it is what an earlier cut
  // did, and it meant the closing answer streamed INSIDE the collapsible
  // process and jumped out of it once finished. That leaks a question the
  // reader should never have been asked to hold — "is this the answer yet?" —
  // and it is a question we cannot answer at that point anyway: a round only
  // reveals whether it called tools after its prose is complete.
  //
  // Placing it optimistically inverts which case pays. Commentary is demoted
  // into the process when its round turns out to have called a tool, and that
  // costs one 14px slide at the exact moment the tool row appears below it —
  // motion that reads as the two being grouped. The answer, which is the text
  // the reader actually came for, never moves at all.
  const answerStart = useMemo(() => {
    let idx = messageSegments.length;
    while (idx > 0 && messageSegments[idx - 1].kind === "text") idx -= 1;
    return idx;
  }, [messageSegments]);
  // A turn that has started writing its answer is no longer changing the
  // working-out above it, which is what lets that whole subtree stop
  // re-deriving itself on every delta. Structural, like the boundary: if a new
  // round starts, the answer goes back into the process and this goes false.
  const processSettled = answerStart < messageSegments.length;
  // Separately again: whether the working-out folds itself away. This is the
  // one thing that does need the terminal-round signal, since it is the claim
  // that there is no more work coming at all.
  const settledIntoAnswer = !isStreaming || hasSettledFinalRound(events);
  // Pending questions stay outside the disclosure so they remain answerable.
  // Once answered, a clarification joins the surrounding process so resumed
  // work continues under the original activity header.
  const messageBlocks = useMemo(
    () => buildMessageBlocks(messageSegments, answerStart, msg.capability === "mastery_path"),
    [messageSegments, answerStart, msg.capability],
  );
  // The leading run rides in the activity header, which is already pinned at
  // the top and already is a disclosure — giving it the process keeps the
  // message to ONE line of chrome instead of a status line plus a fold.
  // Only the segment layout hands its process to the header; a message with
  // nothing but prose renders through the plain body branch below, which would
  // otherwise draw the same opening sentence a second time.
  const headerProcess =
    useSegmentLayout && messageBlocks[0]?.kind === "process"
      ? messageBlocks[0]
      : null;
  const bodyBlocks = headerProcess ? messageBlocks.slice(1) : messageBlocks;

  const renderSegments = useCallback(
    (segments: MessageSegment[]) => (
      <ProcessBody
        segments={segments}
        events={events}
        settled={processSettled}
        language={language}
        isStreaming={isStreaming}
        readingMaterialId={readingMaterialId}
        readingMaterialRevision={readingMaterialRevision}
      />
    ),
    [
      language,
      isStreaming,
      readingMaterialId,
      readingMaterialRevision,
      events,
      processSettled,
    ],
  );
  const headerProcessSummary = useMemo(() => {
    if (!headerProcess) return undefined;
    const toolCalls = countProcessToolCalls(headerProcess.segments);
    return toolCalls > 0
      ? t("{{count}} tool calls", { count: toolCalls })
      : undefined;
  }, [headerProcess, t]);

  // A turn handed to a partner or an agent is theirs: the header shows them.
  const answerer = useMemo(() => answererOf(events), [events]);

  const researchInProgress =
    outlineStatus === "researching" ||
    outlineStatus === "done" ||
    outlineStatus === "failed";
  const showResearchBody =
    Boolean(outlinePreview) && researchInProgress && Boolean(msg.content);

  return (
    <>
      {isVideoLesson && !videoLessonResult ? (
        <VideoLessonProgress
          events={events}
          isStreaming={Boolean(isStreaming)}
          onRetry={onRetryVideoLesson}
        />
      ) : null}
      {/* Activity block pinned to the TOP: the status header
          ("LinKey Exploring… · 8s" → "LinKey responded. · 10s") with
          the exploring trace nested beneath it — expanded while LinKey is
          still working, collapsed once it settles into the final answer. */}
      <AssistantActivity
        events={events}
        answerer={answerer}
        // 2026-11-27：学生端不展示模型的探索轨迹/过程话术。轨迹里会出现
        // "我先确认工作区""图片里没有图，不能猜"这类自我盘问，和最终答案
        // 互相矛盾。保留头部的状态与用时（"已完成 · 13s"），细节不展开。
        traceEvents={SHOW_MODEL_PROCESS ? headerTraceEvents : []}
        isStreaming={isStreaming}
        content={msg.content}
        // ``events`` is a preview of a persisted turn — the events marking
        // where it began are not in it — so the header times the turn from
        // this span instead of from what survived the preview.
        traceBounds={msg.trace}
        // The settled preview drops ``thinking``, which for a round that
        // called no tools is the whole trace. Say that the server still holds
        // it, so the header stays openable and the click can fetch it.
        hasStoredTrace={
          SHOW_MODEL_PROCESS &&
          Boolean(
            msg.trace?.turn_id &&
              (msg.trace?.truncated ||
                (msg.trace?.total ?? 0) > (msg.events?.length ?? 0)),
          )
        }
        className="mb-3"
        onTraceToggle={
          msg.id != null && msg.trace?.turn_id
            ? (open) => onTraceToggle?.(msg.id as number, open)
            : undefined
        }
        // The turn's working-out, folded behind this same header. One line of
        // chrome does both jobs: it says what is happening while the turn runs
        // and, once it settles, what it did on the way to the answer.
        processContent={
          SHOW_MODEL_PROCESS && headerProcess
            ? renderSegments(headerProcess.segments)
            : undefined
        }
        processSummary={SHOW_MODEL_PROCESS ? headerProcessSummary : undefined}
      />
      {outlinePreview && outlinePreview.sub_topics.length > 0 ? (
        <>
          {/* Layout for the merged research bubble:
                1. trace rows (above, via TraceFlow)
                2. ask_user Q&A summary (collapsible once research starts)
                3. Outline editor (auto-collapses once locked)
                4. Final report body (only after research is underway)
              The Q&A intentionally sits ABOVE the outline so the user
              sees the path that produced the outline before the outline
              itself. */}
          {askUserPayload ? (
            <AskUserOptions
              data={askUserPayload}
              onSubmit={submitReply}
              collapsible={researchInProgress}
              defaultCollapsed={researchInProgress}
            />
          ) : null}
          <ResearchOutlineEditor
            outline={outlinePreview.sub_topics}
            topic={outlinePreview.topic}
            onConfirm={(items) =>
              onConfirmOutline?.(
                items,
                outlinePreview.topic,
                outlinePreview.research_config,
                researchRequestSnapshot,
              )
            }
            status={outlineStatus}
          />
          {showResearchBody ? (
            <AssistantResponse
              content={msg.content}
              language={language}
              isStreaming={isStreaming}
              readingMaterialId={readingMaterialId}
              readingMaterialRevision={readingMaterialRevision}
              events={events}
            />
          ) : null}
        </>
      ) : mathAnimatorResult ? (
        <MathAnimatorViewer result={mathAnimatorResult} />
      ) : visualizeResult ? (
        <VisualizationViewer
          result={visualizeResult}
          hideAnswer={hintMode}
          onSwapVisualization={onSwapVisualization}
          illustrationSource={illustrationSource}
        />
      ) : videoLessonResult ? (
        <>
          <VideoLessonViewer result={videoLessonResult} />
          {msg.content ? (
            <AssistantResponse
              content={msg.content}
              language={language}
              isStreaming={isStreaming}
              readingMaterialId={readingMaterialId}
              readingMaterialRevision={readingMaterialRevision}
              events={events}
            />
          ) : null}
        </>
      ) : quizQuestions && quizQuestions.length > 0 ? (
        <>
          {/* The quiz preface (the "I researched X, now let me quiz you on Y"
              sentence the user watched stream in) rides along ABOVE the quiz
              card. Without this, the streamed text
              vanishes from the bubble the moment the first card appears
              because the branch above is mutually exclusive with
              <AssistantResponse>. The body is already free of the
              per-question markdown — the pipeline trims that out of
              ``msg.content`` since the QuizViewer renders the cards
              themselves. */}
          {msg.content ? (
            <AssistantResponse
              content={msg.content}
              language={language}
              isStreaming={isStreaming}
              readingMaterialId={readingMaterialId}
              readingMaterialRevision={readingMaterialRevision}
              events={events}
            />
          ) : null}
          <QuizViewer
            questions={quizQuestions}
            sessionId={sessionId}
            turnId={quizTurnId}
            language={language}
          />
        </>
      ) : useSegmentLayout ? (
        // Default chat surface. The working-out (prose interleaved with the
        // steps it introduced) is one layer, folded once the turn settles; the
        // closing answer is the other and always stands plain. Pending cards
        // stay outside the process until the user answers them.
        bodyBlocks.map((block) =>
          block.kind === "process" ? (
            <ProcessFold
              key={block.key}
              segments={block.segments}
              settled={settledIntoAnswer}
            >
              {renderSegments(block.segments)}
            </ProcessFold>
          ) : block.kind === "card" ? (
            block.segment.kind === "mastery_question" ? (
              <div key={block.key}>
                {renderMasteryCard(block.segment.question)}
              </div>
            ) : block.segment.kind === "source_view" ? (
              <MasterySourcePages key={block.key} pages={block.segment.pages} />
            ) : block.segment.kind === "ask_user" ? (
              <AskUserOptions
                key={block.key}
                data={block.segment.data}
                onSubmit={submitReply}
              />
            ) : block.segment.kind === "user_input" ? (
              <SentMidTurn key={block.key} messages={block.segment.messages} />
            ) : null
          ) : block.segment.kind === "text" ? (
            <AssistantResponse
              key={block.key}
              content={block.segment.text}
              language={language}
              isStreaming={isStreaming}
              readingMaterialId={readingMaterialId}
              readingMaterialRevision={readingMaterialRevision}
              events={events}
            />
          ) : null,
        )
      ) : (
        <AssistantResponse
          content={body}
          language={language}
          isStreaming={isStreaming}
          readingMaterialId={readingMaterialId}
          readingMaterialRevision={readingMaterialRevision}
          events={events}
        />
      )}
      <RagSourceStrip events={events} />
      <RagSourceFigures events={events} onOpen={onPreviewAttachment} />
      {events.some(event => event.type === "sources" &&
        Array.isArray(event.metadata.sources) && event.metadata.sources.some(source =>
          source && typeof source === "object" &&
          (source.presentation === "teaching" || source.presentation === "reveal"))) &&
        <MasterySourcePresentation events={events} placed={placedSourcePages} />}
      {/* Non-default branches (quiz, math animator, visualize) keep the
          card below the body. The default branch inlines it via
          ``messageSegments``; the research branch renders its own card
          above the outline editor — both skip this fallback. */}
      {!outlinePreview && !hasInlineCards && latestMasteryQuestion
        ? renderMasteryCard(latestMasteryQuestion)
        : null}
      {!outlinePreview &&
      !hasInlineCards &&
      !latestMasteryQuestion &&
      askUserPayload ? (
        <AskUserOptions data={askUserPayload} onSubmit={submitReply} />
      ) : null}
      {/* Credential hand-off sits below whichever body branch rendered: it
          supplements the answer ("here's where to paste the key") rather than
          replacing it, and applies to every branch. */}
      {setupCredential ? <SetupCredentialCard data={setupCredential} /> : null}
      {/* tutorMode（学生壳）隐藏通向旧页的卡片：PartnerDraftCard →
          /partners/:id、CreationDraftCard → /space/skills、/space/personas。
          学生流程不会产生这些事件，这里是双保险（middleware 整组封之外）。 */}
      {!tutorMode && partnerDraft ? <PartnerDraftCard data={partnerDraft} /> : null}
      {!tutorMode && creationDraft ? <CreationDraftCard data={creationDraft} /> : null}
      {masteryHandoffs.length > 0 && <MasteryHandoffCards handoffs={masteryHandoffs} />}
    </>
  );
});

AssistantMessage.displayName = "AssistantMessage";

// Claude-style icon-only message action: a quiet 15px glyph with the label
// in an instant tooltip, brightening on hover.
export function RoughActionButton({
  icon: Icon,
  label,
  onClick,
  disabled,
}: {
  icon: LucideIcon;
  label: string;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <Tooltip label={label} side="top">
      <button
        type="button"
        onClick={onClick}
        disabled={disabled}
        aria-label={label}
        className="inline-flex items-center justify-center rounded-md p-1 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/50 hover:text-[var(--foreground)] disabled:cursor-not-allowed disabled:opacity-35"
      >
        <Icon size={15} strokeWidth={1.5} />
      </button>
    </Tooltip>
  );
}

/**
 * ``Promise<void>`` and not ``void | Promise<void>``: this button reports
 * success to the user, so it needs a handler that can tell it about failure.
 * A synchronously-void handler has no way to, which is how a swallowed
 * clipboard error came to be rendered as 已复制.
 */
type CopyHandler = (content: string) => Promise<void>;

export function CopyActionButton({
  content,
  onCopy,
}: {
  content: string;
  onCopy: CopyHandler;
}) {
  const { t } = useTranslation();
  const [outcome, setOutcome] = useState<"idle" | "copied" | "failed">("idle");
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, []);

  const handleClick = useCallback(() => {
    const settle = (next: "copied" | "failed") => {
      setOutcome(next);
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => setOutcome("idle"), 1600);
    };
    // `Promise.resolve().then(() => onCopy(...))` rather than
    // `Promise.resolve(onCopy(...))`: the latter runs the handler outside the
    // chain, so a *synchronous* throw — which is exactly what reading
    // `navigator.clipboard.writeText` on an insecure origin does — escapes it.
    void Promise.resolve()
      .then(() => onCopy(content))
      .then(
        () => settle("copied"),
        () => settle("failed"),
      );
  }, [content, onCopy]);

  const label =
    outcome === "copied"
      ? t("Copied")
      : outcome === "failed"
        ? t("Could not copy")
        : t("Copy");

  return (
    <Tooltip label={label} side="top">
      <button
        type="button"
        onClick={handleClick}
        aria-live="polite"
        aria-label={label}
        className={`inline-flex items-center justify-center rounded-md p-1 transition-colors ${
          outcome === "copied"
            ? "text-[var(--primary)]"
            : outcome === "failed"
              ? "text-[var(--destructive)]"
              : "text-[var(--muted-foreground)] hover:bg-[var(--muted)]/50 hover:text-[var(--foreground)]"
        }`}
      >
        {outcome === "copied" ? (
          <Check size={15} strokeWidth={2} />
        ) : outcome === "failed" ? (
          <X size={15} strokeWidth={2} />
        ) : (
          <Copy size={15} strokeWidth={1.5} />
        )}
      </button>
    </Tooltip>
  );
}


function SlowSolveNotice() {
  const [show,setShow]=useState(false);
  useEffect(()=>{
    const id=window.setTimeout(()=>setShow(true),30000);
    return ()=>window.clearTimeout(id);
  },[]);
  return show ? <p role="status" className="mt-2 text-xs text-[var(--muted-foreground)]">
    这道题用时较长，无需重复发送。想中断本次讲解，可点「停止生成」。
  </p> : null;
}

type VerifyState =
  | { kind: "idle" }
  | { kind: "loading" }
  | {
      kind: "done";
      consistent: boolean;
      ambiguous: boolean;
      confidence: "high" | "medium" | "low";
      checks: Array<{ name?: string; status?: string; detail?: string }>;
      message: string;
      referenceAnswer: string;
      explanation: string;
      /** 交叉验证没有给出可用确认：可转家长/老师人工确认。 */
      needsReview?: boolean;
      models?: string[];
    };

// Chat records are immutable. Cache the image hash so a streaming answer does
// not rescan every earlier photograph on each render.
const attachmentHashes = new WeakMap<MessageAttachment, string>();
function attachmentKey(image: MessageAttachment): string {
  const cached = attachmentHashes.get(image);
  if (cached) return cached;
  const data = image.base64 || image.url || "";
  let hash = 2166136261;
  for (let i = 0; i < data.length; i++) hash = Math.imul(hash ^ data.charCodeAt(i), 16777619);
  const key = data.length + "-" + (hash >>> 0).toString(36);
  attachmentHashes.set(image, key);
  return key;
}

function verifyCacheKey(question: string, solution: string, images: MessageAttachment[]): string {
  let hash = 5381;
  const text = JSON.stringify([getActiveChildId(), question, solution,
    images.map(attachmentKey)]);
  for (let i = 0; i < text.length; i += 1) {
    hash = ((hash << 5) + hash + text.charCodeAt(i)) | 0;
  }
  return `linkey.verify.v2.${(hash >>> 0).toString(36)}.${text.length}`;
}

/**
 * 解法独立验证卡（2026-11-13）：deep_solve 回复后一键"换条独立路径重解比对"。
 * 学生没法自己判断系统解法对不对——这是把 grading 三重验证借到解题收尾。
 * 验证端点不带原解法上下文重解，避免"顺着错的走"；一致给绿勾、分歧明示两结果。
 */
function VerifySolutionButton({
  cacheKey,
  question,
  solution,
  auto = false,
}: {
  cacheKey: string;
  question: string;
  solution: string;
  /** 本轮刚完成的 deep_solve 回复：自动跑一次，不额外消耗历史消息。 */
  auto?: boolean;
}) {
  const { t } = useTranslation();
  const [state, setState] = useState<VerifyState>({ kind: "idle" });
  const [requestState, setRequestState] = useState<{
    kind: "idle" | "sending" | "sent" | "resolved" | "error";
    message?: string;
    verdict?: "correct" | "incorrect" | "unsure";
    comment?: string;
  }>({ kind: "idle" });
  const autoTriedRef = useRef(false);
  const requestKey = `linkey.verify.request.${cacheKey}`;

  const run = useCallback(async () => {
    if (state.kind === "loading") return;
    setState({ kind: "loading" });
    try {
      const { verifySolution } = await import("@/lib/homework-api");
      const res = await verifySolution({
        question_text: question,
        solution_text: solution,
        child_id: getActiveChildId(),
      });
      if (!res.ok) {
        setState({ kind: "done", consistent: false, ambiguous: true, confidence: "low", checks: [], message: res.error || t("Verification failed."), referenceAnswer: "", explanation: "" });
        return;
      }
      const next: VerifyState = {
        kind: "done",
        consistent: !!res.consistent,
        ambiguous: !!res.ambiguous,
        confidence: res.confidence || (res.consistent ? "medium" : "low"),
        checks: res.checks || [],
        message: res.message || "",
        referenceAnswer: res.reference_answer || "",
        explanation: res.explanation || "",
        needsReview: !!res.needs_review,
        models: res.models || [],
      };
      setState(next);
      try {
        localStorage.setItem(cacheKey, JSON.stringify({ ...next, at: Date.now() }));
      } catch {
        /* 存储满时不缓存，不影响展示 */
      }
      if (res.verification_request_id) {
        try {
          localStorage.setItem(requestKey, res.verification_request_id);
        } catch {
          /* ignore */
        }
        setRequestState({ kind: "sent" });
      }
    } catch {
      setState({ kind: "done", consistent: false, ambiguous: true, confidence: "low", checks: [], message: t("Verification failed."), referenceAnswer: "", explanation: "" });
    }
  }, [cacheKey, question, requestKey, solution, state.kind, t]);

  // 自动校验只覆盖“本轮刚完成”的 deep_solve 回复：打开旧会话不重跑历史，
  // 避免一次进页就把几十条历史解法全部再烧一遍模型。
  useEffect(() => {
    if (!auto || autoTriedRef.current) return;
    if (solution.trim().length < 40 || question.trim().length < 4) return;
    autoTriedRef.current = true;
    try {
      const raw = localStorage.getItem(cacheKey);
      if (raw) {
        const cached = JSON.parse(raw) as VerifyState & { at?: number };
        if (cached?.kind === "done" && (!cached.at || Date.now() - cached.at < 7 * 86400000)) {
          setState(cached);
          return;
        }
      }
    } catch {
      /* 坏缓存直接重跑 */
    }
    void run();
  }, [auto, cacheKey, question, run, solution]);

  // 孩子提交后重新打开这条回复：回读家长定夺，闭环不让孩子一直等。
  useEffect(() => {
    let cancelled = false;
    const id = (() => {
      try {
        return localStorage.getItem(requestKey);
      } catch {
        return null;
      }
    })();
    if (!id) return;
    void import("@/lib/verification-api")
      .then(({ fetchVerificationRequest }) => fetchVerificationRequest(id))
      .then((res) => {
        if (cancelled || !res.ok || !res.request) return;
        const item = res.request;
        if (item.status === "pending") {
          setRequestState({ kind: "sent" });
          return;
        }
        setRequestState({
          kind: "resolved",
          verdict: item.status,
          comment: item.parent_comment,
        });
      })
      .catch(() => {
        /* 状态回读失败不影响验证卡本身 */
      });
    return () => {
      cancelled = true;
    };
  }, [requestKey]);

  const submitToParent = async () => {
    if (state.kind !== "done" || requestState.kind === "sending") return;
    setRequestState({ kind: "sending" });
    try {
      const { submitVerificationRequest } = await import("@/lib/verification-api");
      const res = await submitVerificationRequest({
        question_text: question,
        solution_text: solution,
        reference_answer: state.referenceAnswer,
        confidence: state.confidence,
        reason: state.message,
        models: state.models || [],
      });
      if (!res.ok) {
        setRequestState({ kind: "error", message: res.message || "提交失败，请稍后再试" });
        return;
      }
      if (res.request?.id) {
        try {
          localStorage.setItem(requestKey, res.request.id);
        } catch {
          /* localStorage 满时仍显示已提交，刷新后丢状态但不影响队列 */
        }
      }
      setRequestState({ kind: "sent" });
    } catch {
      setRequestState({ kind: "error", message: "提交失败，请稍后再试" });
    }
  };

  // “验证模型没给出可用答案”不等于“原解法很可疑”。没有独立答案、
  // 也没有任何一项判 fail/differ 时，用中性措辞，不吓学生。
  const verificationInconclusive =
    state.kind === "done" &&
    !state.referenceAnswer &&
    !state.checks.some(
      (check) =>
        check.name !== "tiebreak" &&
        (check.status === "fail" || check.status === "differ"),
    );

  return (
    <>
      <button type="button" disabled={state.kind === "loading"} onClick={() => void run()}
        title={t("Verify solution")}
        className="order-1 inline-flex h-8 items-center gap-1 rounded-lg px-2 text-xs text-[var(--muted-foreground)] hover:bg-[var(--muted)] disabled:opacity-60">
        <ShieldCheck size={14} />验算
      </button>
      {state.kind !== "idle" ? (
        <div
          className={`order-6 w-full basis-full rounded-lg border p-2.5 text-[12.5px] ${
            state.kind === "loading"
              ? "border-[var(--border)] text-[var(--muted-foreground)]"
              : state.kind === "done" && verificationInconclusive
                ? "border-[var(--border)] bg-[var(--muted)]/[0.04] text-[var(--muted-foreground)]"
                : state.kind === "done" && state.consistent && !state.ambiguous && state.confidence === "high"
                ? "border-emerald-500/40 bg-emerald-500/[0.06] text-emerald-700 dark:text-emerald-400"
                : state.kind === "done"
                  ? "border-amber-500/40 bg-amber-500/[0.06] text-amber-700 dark:text-amber-400"
                  : "border-[var(--border)]"
          }`}
        >
          {state.kind === "loading" ? (
            <span className="flex items-center gap-2">
              <Loader2 size={13} className="animate-spin" />
              {t("Independently re-solving to verify…")}
            </span>
          ) : (
            <>
              <p className="font-medium">
                {state.kind === "done"
                  ? verificationInconclusive
                    ? t("Verification inconclusive")
                    : state.message
                  : ""}
              </p>
              {state.kind === "done" && verificationInconclusive ? (
                <p className="mt-1 text-[var(--muted-foreground)]">
                  {t("The independent model returned no usable answer; the explanation above can still be checked against the original figure.")}
                </p>
              ) : null}
              {state.kind === "done" ? (
                <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--muted-foreground)]">
                  <span className="rounded-full border border-current/20 px-1.5 py-0.5">
                    {verificationInconclusive
                      ? t("Inconclusive")
                      : state.confidence === "high" ? "高置信" : state.confidence === "medium" ? "中置信" : "低置信"}
                  </span>
                  {state.checks.map((c, i) => (
                    <span key={`${c.name || "check"}-${i}`} className="rounded-full bg-current/5 px-1.5 py-0.5">
                      {c.name === "answer_consistency" ? "答案一致性" : c.name === "arithmetic" ? "算术校验" : c.name === "subject" ? "学科校验" : c.name === "cross_model" ? "双模型" : c.name === "steps" ? "步骤比对" : c.name === "tiebreak" ? "仲裁模型" : c.name === "solution" ? "原解法" : c.name}：
                      {c.status === "pass" ? (c.name === "solution" ? "正确" : "通过") : c.status === "fail" ? (c.name === "cross_model" ? "不一致" : c.name === "steps" ? "有差异" : c.name === "tiebreak" ? "未统一" : c.name === "solution" ? "有误" : "未通过") : c.status === "differ" ? "有差异" : "不适用"}
                    </span>
                  ))}
                </div>
              ) : null}
              {state.kind === "done" && state.referenceAnswer ? (
                <p className="mt-1 text-[var(--muted-foreground)]">
                  {t("Independent answer")}：{state.referenceAnswer}
                </p>
              ) : null}
              {state.kind === "done" && state.explanation ? (
                <p className="mt-1 text-[var(--muted-foreground)]">{state.explanation}</p>
              ) : null}
              {state.kind === "done" && !verificationInconclusive && (state.needsReview || state.confidence !== "high") ? (
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  {requestState.kind === "sent" ? (
                    <span className="inline-flex items-center gap-1 rounded-full border border-current/20 px-2 py-1 text-[11.5px]">
                      <Loader2 size={12} className="animate-spin" />
                      已提交家长/老师确认，等待处理
                    </span>
                  ) : requestState.kind === "resolved" ? (
                    <span className="inline-flex flex-wrap items-center gap-1 rounded-full border border-current/20 px-2 py-1 text-[11.5px]">
                      {requestState.verdict === "correct" ? (
                        <>
                          <Check size={12} /> 家长已确认解法可信
                        </>
                      ) : requestState.verdict === "incorrect" ? (
                        <>
                          <X size={12} /> 家长已标记解法有误，请对照检查
                        </>
                      ) : (
                        <>
                          <AlertCircle size={12} /> 家长也看不懂，建议问老师
                        </>
                      )}
                      {requestState.comment ? (
                        <span className="text-[10.5px] opacity-80">（{requestState.comment}）</span>
                      ) : null}
                    </span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => void submitToParent()}
                      disabled={requestState.kind === "sending"}
                      className="inline-flex items-center gap-1 rounded-full border border-current/25 px-2 py-1 text-[11.5px] font-medium transition-colors hover:bg-current/10 disabled:opacity-50"
                    >
                      <UsersRound size={12} />
                      {requestState.kind === "sending" ? "提交中…" : "请家长/老师确认"}
                    </button>
                  )}
                  {requestState.kind === "error" ? (
                    <span className="text-[11px] text-[var(--destructive)]">{requestState.message}</span>
                  ) : null}
                </div>
              ) : null}
            </>
          )}
        </div>
      ) : null}
    </>
  );
}

/**
 * 对话讲完后的两个下一步：动画再讲一遍 / 生成动画课件。
 *
 * 以前这些入口在输入框的模式切换里（Visualize / Video Lesson），学生讲完
 * 才发现想换一种方式，还得退回拍题/画布重问。这里把入口放在讲解回复自己
 * 身上：点一下就在同一会话里发一条一次性轮次，题目原图和上文都在。
 */
function FollowupPillButton({
  icon: Icon,
  label,
  tooltip,
  disabled,
  onClick,
}: {
  icon: LucideIcon;
  label: string;
  tooltip: string;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <Tooltip label={tooltip} side="top">
      <button
        type="button"
        onClick={onClick}
        disabled={disabled}
        className="inline-flex h-8 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--primary)]/8 hover:text-[var(--primary)] disabled:cursor-not-allowed disabled:opacity-40"
      >
        <Icon size={14} strokeWidth={1.9} className="text-[var(--primary)]" />
        {label}
      </button>
    </Tooltip>
  );
}


function BranchNavigator({
  info,
  onSwitch,
}: {
  info: SiblingInfo;
  onSwitch: (childId: number) => void;
}) {
  const { t } = useTranslation();
  const prevIdx = info.index - 2; // 0-based prev index
  const nextIdx = info.index; // 0-based next index
  const prevId = prevIdx >= 0 ? info.siblingIds[prevIdx] : null;
  const nextId =
    nextIdx < info.siblingIds.length ? info.siblingIds[nextIdx] : null;
  return (
    <div className="inline-flex items-center gap-0.5 text-[10.5px] text-[var(--muted-foreground)]">
      <button
        type="button"
        onClick={() => prevId !== null && onSwitch(prevId)}
        disabled={prevId === null}
        aria-label={t("Previous branch")}
        className="rounded p-0.5 transition-colors hover:text-[var(--foreground)] disabled:cursor-not-allowed disabled:opacity-30"
      >
        <ChevronLeft size={12} strokeWidth={1.8} />
      </button>
      <span className="select-none tabular-nums">
        {info.index} / {info.total}
      </span>
      <button
        type="button"
        onClick={() => nextId !== null && onSwitch(nextId)}
        disabled={nextId === null}
        aria-label={t("Next branch")}
        className="rounded p-0.5 transition-colors hover:text-[var(--foreground)] disabled:cursor-not-allowed disabled:opacity-30"
      >
        <ChevronRight size={12} strokeWidth={1.8} />
      </button>
    </div>
  );
}

function DeleteTurnButton({ onDelete }: { onDelete: () => void }) {
  const { t } = useTranslation();
  const [confirm, setConfirm] = useState(false);
  if (!confirm) {
    return (
      <RoughActionButton
        icon={Trash2}
        label={t("Delete")}
        onClick={() => setConfirm(true)}
      />
    );
  }
  return (
    <div className="inline-flex items-center gap-1.5 text-[11px]">
      <span className="text-[var(--muted-foreground)]">
        {t("Delete this turn?")}
      </span>
      <button
        type="button"
        onClick={() => {
          onDelete();
          setConfirm(false);
        }}
        className="rounded-md px-1.5 py-0.5 font-medium text-[var(--destructive)] hover:bg-[var(--destructive)]/10"
      >
        {t("Delete")}
      </button>
      <button
        type="button"
        onClick={() => setConfirm(false)}
        className="rounded-md px-1.5 py-0.5 font-medium text-[var(--muted-foreground)] hover:bg-[var(--muted)]/40"
      >
        {t("Cancel")}
      </button>
    </div>
  );
}

/**
 * 解题/画图/动画/视频交接时，模型需要一段带格式要求的提示词，但学生
 * 不该在对话里看到它。气泡只显示最后“题目：”后面的真题面；完整提示词
 * 仍保存在消息里供模型使用。
 */
function visibleUserContent(msg: ChatMessageItem): string {
  const capability = msg.capability;
  if (
    capability !== "deep_solve" &&
    capability !== "visualize" &&
    capability !== "math_animator" &&
    capability !== "video_lesson"
  ) {
    return withoutGuidedPrompt(msg.content);
  }
  if (msg.attachments?.some(a=>a.type==="image")) {
    const record=questionRecord(msg.content,msg.attachments);
    if(record.wrapped) return record.text;
  }
  return visibleQuestionText(msg.content);
}

export const UserMessage = memo(function UserMessage({
  msg,
  index,
  onPreviewAttachment,
  onCopy,
  onEdit,
  onDiscardFailedSubmission,
  onRetryFailedSubmission,
  editDisabled,
  siblingInfo,
  onSwitchBranch,
  availableKbNames,
  kbDisplayNames,
  showModeBadge,
  onOpenConsultation,
}: {
  msg: ChatMessageItem;
  index: number;
  onPreviewAttachment?: (attachment: MessageAttachment) => void;
  onCopy?: CopyHandler;
  onEdit?: (messageId: number, newContent: string) => void | boolean | Promise<void | boolean>;
  onDiscardFailedSubmission?: (messageId: number) => boolean | Promise<boolean>;
  onRetryFailedSubmission?: (messageId: number) => boolean | Promise<boolean>;
  editDisabled?: boolean;
  siblingInfo?: SiblingInfo;
  onSwitchBranch?: (parentMessageId: number | null, childId: number) => void;
  /** Names of KBs confirmed to exist. Omitted when the KB list is unavailable. */
  availableKbNames?: Set<string>;
  /** Qualified KB ref -> display name from the selection catalog; the chip
   *  label falls back to the raw ref when no entry matches. */
  kbDisplayNames?: Record<string, string>;
  /** Label the bubble with its capability. A single-capability surface
   *  already names the mode in its own chrome. */
  showModeBadge?: boolean;
  onOpenConsultation?: () => void;
}) {
  const { t } = useTranslation();
  const visibleContent = visibleUserContent(msg);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(visibleContent);
  const [discarding, setDiscarding] = useState(false);
  const [discardFailed, setDiscardFailed] = useState(false);
  const [submittingEdit, setSubmittingEdit] = useState(false);
  const [editFailed, setEditFailed] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const { isComposingRef, onCompositionStart, onCompositionEnd } =
    useImeComposing();
  // Connected subagents ride in knowledge_bases (same selection path) but are
  // agents, not KBs — this maps a selected name to its backend kind so the
  // reference chip can badge it with the agent's brand icon.
  const agentKinds = useConnectedAgentKinds();
  const consultation = useConsultationReference(msg.requestSnapshot?.config);
  // ``msg.id`` can be a negative client-side sentinel for optimistic
  // (just-sent, not yet reconciled with the server) rows. We still allow
  // the Edit button to surface — ``editMessage`` in the context handles
  // the optimistic case by triggering a session reload to resolve the
  // real id before submitting the branch.
  const [replacementAvailable, setReplacementAvailable] = useState(false);
  const needsReplacement = Boolean(msg.failedSubmission && onEdit);
  useEffect(() => {
    if (!needsReplacement) return;
    let active = true;
    void supportsSubmissionReplacement().then(value => {
      if (active) setReplacementAvailable(value);
    });
    return () => { active = false; };
  }, [needsReplacement]);
  if (msg.content.startsWith("[Quiz Performance]")) return null;
  const canEdit =
    Boolean(onEdit) && typeof msg.id === "number" && !editDisabled && (!msg.failedSubmission || replacementAvailable);
  const discardDraft = async () => {
    if (!onDiscardFailedSubmission || typeof msg.id !== "number" || editDisabled || discarding) return;
    setDiscarding(true);
    setDiscardFailed(false);
    try {
      if (!await onDiscardFailedSubmission(msg.id)) setDiscardFailed(true);
    } catch {
      setDiscardFailed(true);
    } finally {
      setDiscarding(false);
    }
  };
  const startEdit = () => {
    if (!canEdit) return;
    setDraft(visibleContent);
    setEditing(true);
  };
  const cancelEdit = () => {
    setEditing(false);
    setDraft(visibleContent);
  };
  const submitEdit = async () => {
    if (submittingEdit) return;
    const trimmed = draft.trim();
    if (!trimmed || trimmed === msg.content) {
      cancelEdit();
      return;
    }
    if (typeof msg.id !== "number") return;
    setSubmittingEdit(true);
    setEditFailed(false);
    try {
      if (await onEdit?.(msg.id, trimmed) === false) setEditFailed(true);
      else setEditing(false);
    } catch {
      setEditFailed(true);
    } finally {
      setSubmittingEdit(false);
    }
  };

  // Everything this turn carried — file attachments plus the request
  // snapshot's Space references — rendered as one collapsed tree under
  // the bubble (the sent-message mirror of the composer's tree).
  const snap = msg.requestSnapshot;
  const handedTo = parseAnswerBy(snap?.config?.answer_by);
  const refTreeItems: ContextTreeItem[] = [
    ...(consultation ? [{
      key: `${consultation.kind}-${consultation.id}`,
      icon: consultation.kind === "partner_group" ? UsersRound : UserRound,
      kind: t(consultation.kind === "partner_group" ? "Organize partner discussion" : "Ask partner"),
      label: consultation.name,
      onClick: onOpenConsultation,
    }] : []),
    ...(msg.attachments ?? []).filter((a) => !isQuoteAttachment(a)).map((a, ai): ContextTreeItem => {
      const filename = a.filename || t("Attachment");
      const spec = docIconFor(filename);
      const src = a.type === "image" ? imageSrcForAttachment(a) : null;
      return {
        key: `att-${ai}`,
        icon: spec.Icon,
        kind: spec.label,
        label: filename,
        thumbnailUrl: src ?? undefined,
        onClick: onPreviewAttachment ? () => onPreviewAttachment(a) : undefined,
      };
    }),
    ...(snap?.knowledgeBases ?? [])
      .filter(
        (name) =>
          !availableKbNames || availableKbNames.has(name) || agentKinds[name],
      )
      .map((name): ContextTreeItem => {
        const agentKind = agentKinds[name];
        if (agentKind) {
          return {
            key: `agent-${name}`,
            // Brand SVG marks share the lucide call signature (size/strokeWidth/
            // className); cast bridges the structural-variance gap.
            icon: (agentGlyph(agentKind) ?? Bot) as unknown as LucideIcon,
            kind: t("Ask subagent"),
            label: name,
            onClick: onOpenConsultation,
          };
        }
        return {
          key: `kb-${name}`,
          icon: Database,
          kind: t("Knowledge"),
          label: kbDisplayNames?.[name] ?? name,
        };
      }),
    ...(snap?.bookReferences ?? []).map((ref): ContextTreeItem => ({
      key: `book-${ref.book_id}`,
      icon: BookOpen,
      kind: t("Book"),
      label: `${ref.page_ids.length} ${t("chapters")}`,
    })),
    ...(snap?.readingReferences ?? []).map((ref): ContextTreeItem => ({
      key: `reading-${ref.material_id}-r${ref.revision}`,
      icon: BookMarked,
      kind: t("Reading"),
      label: `${ref.locators.length} ${t("reading sections")}`,
    })),
    ...(snap?.notebookReferences ?? []).map((ref): ContextTreeItem => ({
      key: `nb-${ref.notebook_id}`,
      icon: BookOpen,
      kind: t("Notebook"),
      label: `${ref.record_ids.length} ${t("records")}`,
    })),
    // Imported agent conversations are folded into the same history_references
    // payload but carry the `imported_` id prefix — split them back out so they
    // read as "My Agents" rather than "Chat History" (mirrors the composer).
    ...(snap?.historyReferences ?? [])
      .filter((sid) => !sid.startsWith("imported_"))
      .map((sid): ContextTreeItem => ({
        key: `hist-${sid}`,
        icon: MessageSquare,
        kind: t("Chat History"),
        label: "",
      })),
    ...(snap?.historyReferences ?? [])
      .filter((sid) => sid.startsWith("imported_"))
      .map((sid): ContextTreeItem => ({
        key: `agent-${sid}`,
        icon: Bot,
        kind: t("My Agents"),
        label: "",
      })),
    ...(snap?.questionNotebookReferences?.length
      ? [
          {
            key: "qb",
            icon: ClipboardList,
            kind: t("Question Bank"),
            label: `${snap.questionNotebookReferences.length} ${t("items")}`,
          } satisfies ContextTreeItem,
        ]
      : []),
    ...(snap?.persona
      ? [
          {
            key: "persona",
            icon: UserRound,
            kind: t("Persona"),
            label: snap.persona,
          } satisfies ContextTreeItem,
        ]
      : []),
    ...(snap?.memoryReferences ?? []).map((file): ContextTreeItem => ({
      key: `mem-${file}`,
      icon: Brain,
      kind: t("Memory"),
      label: file === "summary" ? t("Summary") : t("Profile"),
    })),
  ];

  return (
    <div key={`${msg.role}-${index}`} className="group flex justify-end">
      {/* ``data-turn-key`` is the scroll target the turn navigator jumps
          to; ``data-turn-bubble`` is what it flashes on arrival. Both keys
          come from ``turnAnchorKey`` so the rail and the transcript can
          never disagree about which bubble a tick means. */}
      <div
        data-turn-key={turnAnchorKey(msg, index)}
        className="flex max-w-[75%] flex-col items-end gap-1.5"
      >
        {handedTo ? (
          <HandedToBadge kind={handedTo.kind} id={handedTo.id} agentKind={agentKinds[handedTo.id]} />
        ) : showModeBadge ? (
          <div className="flex justify-end pr-1">
            <span className="text-[10px] tracking-wide text-[var(--muted-foreground)]">
              {t(getModeBadgeLabel(msg.capability))}
            </span>
          </div>
        ) : null}
        {editing ? (
          <div className="w-[min(620px,75vw)] rounded-2xl border border-[var(--primary)]/40 bg-[var(--secondary)] px-3 py-2.5 text-[14px] leading-relaxed text-[var(--foreground)] shadow-sm">
            <textarea
              autoFocus
              value={draft}
              disabled={submittingEdit}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  e.preventDefault();
                  cancelEdit();
                } else if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                  e.preventDefault();
                  submitEdit();
                } else if (shouldSubmitOnEnter(e, isComposingRef.current)) {
                  e.preventDefault();
                  submitEdit();
                }
              }}
              onCompositionStart={onCompositionStart}
              onCompositionEnd={onCompositionEnd}
              rows={Math.min(8, Math.max(2, draft.split("\n").length))}
              className="w-full resize-none border-0 bg-transparent text-[14px] leading-relaxed text-[var(--foreground)] outline-none focus:outline-none"
            />
            <div className="mt-1 flex items-center justify-between gap-2">
              <span className="text-[10.5px] text-[var(--muted-foreground)]/80">
                {t("Use the arrows below to switch between branches.")}
              </span>
              <div className="flex shrink-0 items-center gap-1.5">
                <button
                  type="button"
                  onClick={cancelEdit}
                  disabled={submittingEdit}
                  className="rounded-md px-2 py-0.5 text-[11px] font-medium text-[var(--muted-foreground)] hover:bg-[var(--muted)]/40"
                >
                  {t("Cancel")}
                </button>
                <button
                  type="button"
                  onClick={submitEdit}
                  disabled={submittingEdit || !draft.trim() || draft.trim() === visibleContent.trim()}
                  className="rounded-md bg-[var(--primary)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--primary-foreground)] hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {t("Send")}
                </button>
              </div>
            </div>
            {editFailed && <p role="alert" className="text-xs text-[var(--destructive)]">{t("The edit could not be sent. Your draft is still here; please retry.")}</p>}
          </div>
        ) : (
          <div
            data-turn-bubble="true"
            className="rounded-2xl bg-[var(--secondary)] px-4 py-2.5 text-[14px] leading-relaxed text-[var(--foreground)] shadow-sm"
          >
            {snap?.readingSelection ? (
              <ReadingPassageQuote
                quote={snap.readingSelection.quote}
                href={
                  snap.readingMaterialId && snap.readingSelection.locator
                    ? readingPassageHref(
                        snap.readingMaterialId,
                        snap.readingSelection.locator,
                        snap.readingMaterialRevision,
                      )
                    : undefined
                }
              />
            ) : null}
            {(msg.attachments ?? []).filter(isQuoteAttachment).map((a, qi) => (
              <div
                key={`quote-${qi}`}
                className={`mb-1.5 line-clamp-3 whitespace-pre-line ${QUOTE_RULE_CLASS}`}
              >
                <RichInlineMarkdown content={quoteText(a)} />
              </div>
            ))}
            <div dir="auto" className="whitespace-pre-wrap">
              {hasMarkdownMath(visibleContent) ? (
                <RichInlineMarkdown content={visibleContent} />
              ) : (
                <LearningText size={14}>{visibleContent}</LearningText>
              )}
            </div>
          </div>
        )}
        {/* Recovery records are local to this browser. Keep their actions
            visible so an old pending submission can be resolved in place. */}
        {!editing && msg.failedSubmission ? (
          <div
            data-unsent="true"
            className="flex items-center gap-1 pr-1 text-[11px] font-medium text-[var(--destructive)]"
          >
            <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
            {t("Not sent")}
            {onRetryFailedSubmission && !msg.failedSubmissionNeedsReview && typeof msg.id === "number" && (
              <button type="button" disabled={editDisabled || retrying} onClick={async () => {
                if (retrying || typeof msg.id !== "number") return;
                setRetrying(true);
                try { await onRetryFailedSubmission(msg.id); } finally { setRetrying(false); }
              }} className="ml-2 rounded-md px-2 py-1 disabled:opacity-40">{t("Retry")}</button>
            )}
            {onDiscardFailedSubmission && typeof msg.id === "number" && msg.id < 0 && (
              <button type="button" onClick={() => void discardDraft()} disabled={editDisabled || discarding}
                className="ml-2 rounded-md px-2 py-1 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/50 disabled:cursor-not-allowed disabled:opacity-40">
                {discarding ? t("Discarding…") : t("Discard unsent draft")}
              </button>
            )}
          </div>
        ) : null}
        {discardFailed && <p role="alert" className="max-w-full text-right text-xs text-[var(--destructive)]">
          {t("This draft could not be discarded. Please retry or copy it before leaving.")}
        </p>}
        {!editing && refTreeItems.length > 0 && (
          <div className="pr-1">
            <ContextReferenceTree
              items={refTreeItems}
              direction="down"
              align="right"
              summaryNoun={t("attachments")}
            />
          </div>
        )}
        {/* Branch navigation is the only way back to the pre-edit branch
            after an edit forks the transcript (#1410): it stays on this
            action row, outside the hover reveal that gates Copy/Edit, so
            the way back to history is visible without hovering. */}
        {!editing && (onCopy || canEdit || siblingInfo) && visibleContent && (
          <div className="flex h-7 items-center justify-end gap-1">
            {siblingInfo && siblingInfo.total > 1 && (
              <BranchNavigator
                info={siblingInfo}
                onSwitch={(childId) =>
                  onSwitchBranch?.(siblingInfo.parentId, childId)
                }
              />
            )}
            {(onCopy || canEdit) && (
              <div className="flex items-center gap-1 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
                {onCopy && (
                  <CopyActionButton content={visibleContent} onCopy={onCopy} />
                )}
                {canEdit && (
                  <RoughActionButton
                    icon={Pencil}
                    label={t("Edit")}
                    onClick={startEdit}
                  />
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
});

UserMessage.displayName = "UserMessage";

/**
 * The passage a reading question was asked about, at the top of its bubble.
 *
 * A link, not a label: it is written in the reader's citation form, so the
 * reader's own capture-phase handler scrolls the document back to it.
 */
function ReadingPassageQuote({ quote, href }: { quote: string; href?: string }) {
  const { t } = useTranslation();
  const className = `mb-1.5 block ${QUOTE_RULE_CLASS}`;
  const text = <span className="line-clamp-3">{quote}</span>;
  return href ? (
    <a
      href={href}
      aria-label={`${t("Go to this passage")}: ${quote}`}
      className={`${className} transition-colors hover:text-[var(--foreground)]`}
    >
      {text}
    </a>
  ) : (
    <div className={className}>{text}</div>
  );
}

// 这些消息本身不是题目：点“再讲/看答案/再提示一步”后要回溯到更早的原题。
const META_FOLLOWUP =
  /^(请给出最终答案|请把这道题再讲一遍|先说说我想到|我算出来了|没看懂|直接看答案|再提示一步|请再提示|再讲细一点|换个讲法)/;

/** 学生作答（如 "x = 4" / "选 B"）而非题目本身：用于从提示多轮里找回原题。 */
function looksLikeStudentAttempt(raw: string): boolean {
  const text = visibleQuestionText(raw).trim();
  if (!text || text.length > 80) return false;
  if (/题目\s*[:：]/.test(text)) return false;
  if (/[?？]/.test(text)) return false;
  if (/^(?:解方程|计算|化简|求|已知|若|如图|下列|一个|某|关于|为什么|请)/.test(text)) {
    return false;
  }
  if (/^[A-Da-d][.．、)]?$/.test(text)) return true;
  if (/^(?:选|答|答案|所以|因此|我算出来|我觉得|应该是|最后)/.test(text)) return true;
  if (/[=＝<>≤≥]/.test(text) && text.length <= 40) return true;
  if (text.length <= 16 && !/[\u4e00-\u9fff]{4,}/.test(text)) return true;
  return false;
}

export const ChatMessageList = memo(function ChatMessageList({
  messages,
  isStreaming,
  tutorMode = false,
  sessionId,
  language,
  onCopyAssistantMessage,
  onRegenerateMessage,
  canResendLastTurn = false,
  onResendLastTurn,
  onRetryTurn,
  onExplainAgainAnimated,
  onGenerateVideoLesson,
  onCheckVisualization,
  onConfirmOutline,
  onPreviewAttachment,
  onOpenConsultation,
  onDeleteTurn,
  onDiscardFailedSubmission,
  onRetryFailedSubmission,
  selectedBranches,
  onEditMessage,
  onSwitchBranch,
  availableKbNames,
  kbDisplayNames,
  onSubmitUserReply,
  onAnswerMasteryQuestion,
  onSkipMasteryQuestion,
  onChallengeMasteryQuestion,
  showModeBadge = true,
  onLoadMessageTrace,
  onReleaseMessageTrace,
  assistantActions,
  compactActions = false,
  showAnswerFeedback = false,
  threadsByMessageId,
  onOpenThread,
  onDeleteThread,
  onDetachThread,
}: {
  messages: ChatMessageItem[];
  isStreaming: boolean;
  /** 学生壳（/tutor/*）挂载时为 true：隐藏通向旧页的消息卡片
   *  （PartnerDraftCard →/partners/:id、CreationDraftCard →/space/skills 等）。
   *  网络层已有 middleware 整组封锁，这里是 UI 层双保险。 */
  tutorMode?: boolean;
  sessionId?: string | null;
  language?: string;
  onCopyAssistantMessage: CopyHandler;
  onRegenerateMessage: () => void;
  /** True when the last turn failed (not cancelled) and streaming has
   *  stopped. Drives the Resend affordance on the trailing assistant. */
  canResendLastTurn?: boolean;
  onResendLastTurn?: () => void;
  /** Take a finished turn back into the composer to edit and send again. */
  onRetryTurn?: (userMessage: ChatMessageItem) => void;
  /** LinkTutor：对话讲解后，用动画（visualize）把同一道题再讲一遍。
   *  只在讲题页面传入；同一会话里作为一次性能力轮次发送。 */
  onExplainAgainAnimated?: (
    question: string,
    attachments: MessageAttachment[],
    /** “换一种讲法”指定的渲染器；不传则用用户默认偏好 */
    renderMode?: string,
    /** 运行时失败记录（如 GeoGebra 未生效命令），重跑时交给模型修正 */
    feedback?: string,
  ) => void;
  /** LinkTutor：对话讲解后，继续生成一段动画课件（video_lesson）。 */
  onGenerateVideoLesson?: (
    question: string,
    attachments: MessageAttachment[],
  ) => void;
  /** LinkTutor：画图讲的结论可能算错，一键交给讲题链路重新算并核对。 */
  onCheckVisualization?: (
    question: string,
    attachments: MessageAttachment[],
  ) => void;
  onConfirmOutline?: (
    outline: Array<{ title: string; overview: string }>,
    topic: string,
    researchConfig?: Record<string, unknown> | null,
    requestSnapshot?: MessageRequestSnapshot | null,
  ) => void;
  onPreviewAttachment?: (attachment: MessageAttachment) => void;
  onOpenConsultation?: (events: StreamEvent[]) => void;
  onDeleteTurn?: (messageId: number) => void;
  onDiscardFailedSubmission?: (messageId: number) => boolean | Promise<boolean>;
  onRetryFailedSubmission?: (messageId: number) => boolean | Promise<boolean>;
  /** Edit-branching: selected sibling at each branch point. */
  selectedBranches?: Record<string, number>;
  onEditMessage?: (messageId: number, newContent: string) => void | boolean | Promise<void | boolean>;
  onSwitchBranch?: (parentMessageId: number | null, childId: number) => void;
  /**
   * Deliver an ``ask_user`` reply back to the backend so the agentic
   * loop resumes on the same turn. Forwarded into each
   * ``AssistantMessage`` so the card UI rendered alongside the paused
   * assistant bubble can submit selections / free-form text. Accepts
   * either a string (legacy) or a structured object with per-question
   * ``answers`` (v2).
   */
  onSubmitUserReply?: (
    reply:
      | string
      | {
          text?: string;
          answers?: Array<{ questionId: string; text: string }>;
        },
  ) => void | boolean | Promise<void | boolean>;
  /**
   * Answer a mastery question card by starting the next turn (see
   * ``AssistantMessage``). Separate from ``onSubmitUserReply`` because these
   * cards outlive their turn by design.
   */
  onAnswerMasteryQuestion?: (answer: {
    questionId: string;
    text: string;
    answers?: Array<{ questionId: string; text: string }>;
  }) => void | boolean | Promise<void | boolean>;
  /** Drop a question instead of answering it; also starts a turn. */
  onSkipMasteryQuestion?: (
    questionId: string,
  ) => void | boolean | Promise<void | boolean>;
  onChallengeMasteryQuestion?: (questionId: string) => void | boolean | Promise<void | boolean>;
  /** Names of KBs confirmed to exist. Omitted when the KB list is unavailable. */
  availableKbNames?: Set<string>;
  /** Qualified KB ref -> display name, from the same catalog the composer
   *  resolves against. Snapshots store the ref; only the chip label should
   *  show the human-readable name (falls back to the ref when unmapped). */
  kbDisplayNames?: Record<string, string>;
  /** Label each user bubble with its capability. Off on surfaces that run a
   *  single capability and already name it in its own chrome. */
  showModeBadge?: boolean;
  onLoadMessageTrace?: (messageId: number) => Promise<void>;
  onReleaseMessageTrace?: (messageId: number) => void;
  /** A surface's own actions on a finished reply, after the shared ones —
   *  the note companion's "add to the page" lives here. */
  assistantActions?: (message: ChatMessageItem) => ReactNode;
  /** A narrow side surface keeps only copy, regenerate and its own actions:
   *  read-aloud, delete and the usage line belong to the full chat. */
  compactActions?: boolean;
  /** LinkTutor: show “讲得对 / 讲错了 / 没看懂” under a finished answer. */
  showAnswerFeedback?: boolean;
  /** Little Tutor threads opened from a message, keyed by that message id
   *  (``String(message.id)`` so SQLite and PocketBase ids group alike).
   *  Omitted where the surface has no message-level thread entry point. */
  threadsByMessageId?: ReadonlyMap<string, SessionSummary[]>;
  onOpenThread?: (thread: SessionSummary) => void;
  onDeleteThread?: (thread: SessionSummary) => Promise<void>;
  /** Detach a thread from this message without deleting its conversation. */
  onDetachThread?: (thread: SessionSummary) => Promise<void>;
}) {
  const { t } = useTranslation();
  const featureFlags = useFeatureFlags();
  const hintMode = useHintMode(sessionId);
  const hintTopic = hintMode ? currentHintTopic(sessionId ?? undefined) : "";
  // 消息尾部的复制/朗读/倍速/删除是低频操作；收进“更多”，
  // 默认只留验证、换一种讲法这类学习动作。
  const [moreActionsId, setMoreActionsId] = useState<number | null>(null);
  // One lookup for both bubbles; the map is memoized by the chat page, so a
  // message without threads costs a miss and no render branch.
  const threadsForMessage = (messageId?: number) =>
    messageId != null && threadsByMessageId
      ? threadsByMessageId.get(String(messageId))
      : undefined;
  // Visible path: when no branching has happened the result is identical
  // to the input. After an edit, sibling branches are filtered out so the
  // UI shows exactly one continuous thread, with arrow nav exposed on the
  // user message where branching diverges.
  const { messages: visibleMessages, siblingsByMessageId } = useMemo(
    () => buildVisiblePath(messages, selectedBranches),
    [messages, selectedBranches],
  );

  // Deep-research two-turn merge.
  //
  // The capability runs in two BE turns: turn-1 emits rephrase +
  // decompose + an outline-preview result; turn-2 (after the user
  // confirms the outline) emits the research blocks + the final
  // report. The user wants both turns to live in ONE assistant
  // bubble so the rephrase trace, the Q&A summary, the (collapsed)
  // outline editor, and the research / reporting traces are all
  // visually contiguous instead of split across two bubbles.
  //
  // For each parent (outline-preview) msg with a followup
  // deep_research msg, we synthesise a merged msg with:
  //
  // * events  — parent.events ++ followup.events (preserving order
  //   so TraceFlow's call_id grouping keeps working).
  // * content — followup.content (the report). The parent's
  //   rephrase preface is already represented inside the trace card,
  //   so concatenating again would duplicate it above the report.
  //
  // The followup is dropped from the visible row list so only the
  // merged bubble renders.
  // One callback for every row rather than a closure per row per render.
  // ``AssistantMessage`` is memoized, and a fresh function defeats that
  // outright: every message in the conversation re-rendered on every streamed
  // delta of the turn at the bottom.
  const handleTraceToggle = useCallback(
    (messageId: number, open: boolean) => {
      if (open) {
        void onLoadMessageTrace?.(messageId);
      } else {
        onReleaseMessageTrace?.(messageId);
      }
    },
    [onLoadMessageTrace, onReleaseMessageTrace],
  );

  const deepResearchMergeMap = useMemo(() => {
    const map = new Map<
      number,
      { mergedEvents: StreamEvent[]; mergedContent: string }
    >();
    const followupIndices = new Set<number>();
    for (let i = 0; i < visibleMessages.length; i++) {
      const msg = visibleMessages[i];
      if (msg.role !== "assistant" || msg.capability !== "deep_research")
        continue;
      const resultEv = msg.events?.find((e) => e.type === "result");
      const meta = resultEv?.metadata as Record<string, unknown> | undefined;
      if (!meta?.outline_preview) continue;
      const nextResearchAssistantIdx = visibleMessages
        .slice(i + 1)
        .findIndex(
          (m) => m.role === "assistant" && m.capability === "deep_research",
        );
      if (nextResearchAssistantIdx === -1) continue;
      const absoluteFollowupIdx = i + 1 + nextResearchAssistantIdx;
      const followup = visibleMessages[absoluteFollowupIdx];
      if (!isConfirmedResearchFollowup(followup.events)) continue;
      const mergedEvents = [...(msg.events ?? []), ...(followup.events ?? [])];
      const mergedContent = authoritativeResearchReport(
        followup.events,
        followup.content || msg.content,
      );
      map.set(i, { mergedEvents, mergedContent });
      followupIndices.add(absoluteFollowupIdx);
    }
    return { mergedByParent: map, followupIndices };
  }, [visibleMessages]);

  // One pass for the whole conversation: a question posed in one turn can be
  // graded in a later one, and the card that asked it shows the verdict.
  const masteryGrades = useMemo(
    () => collectMasteryGrades(visibleMessages),
    [visibleMessages],
  );
  const masterySkips = useMemo(
    () => collectMasterySkips(visibleMessages),
    [visibleMessages],
  );
  const masteryAnswerRejections = useMemo(
    () => collectMasteryAnswerRejections(visibleMessages),
    [visibleMessages],
  );

  const outlineStatusByIndex = useMemo(() => {
    const map = new Map<
      number,
      "editing" | "researching" | "done" | "failed"
    >();
    for (let i = 0; i < visibleMessages.length; i++) {
      const msg = visibleMessages[i];
      if (msg.role !== "assistant" || msg.capability !== "deep_research")
        continue;
      const resultEv = msg.events?.find((e) => e.type === "result");
      const meta = resultEv?.metadata as Record<string, unknown> | undefined;
      if (!meta?.outline_preview) continue;
      const followup = visibleMessages
        .slice(i + 1)
        .find(
          (m) => m.role === "assistant" && m.capability === "deep_research",
        );
      if (followup && isConfirmedResearchFollowup(followup.events)) {
        map.set(i, researchFollowupStatus(followup.events));
      } else {
        // The first deep_research turn only plans/rephrases/decomposes and
        // returns an outline preview. While that turn is still flushing
        // post-result events, the outline must already be editable; only the
        // hidden follow-up turn created by "Start Research" means research is
        // actually underway.
        map.set(i, "editing");
      }
    }
    return map;
  }, [visibleMessages]);

  const solutionNodes = useRef(new Map<number, HTMLDivElement>());
  const messageRows = useMemo(() => {
    let preceding: ChatMessageItem | null = null;
    // System messages are backend grounding (e.g. quiz follow-up context) and
    // must never be rendered as a chat bubble. Filter them out defensively in
    // addition to the hydration-time filter in UnifiedChatContext.
    return visibleMessages
      .map((msg, index) => ({ msg, originalIndex: index }))
      .filter(({ msg, originalIndex }) => {
        if (msg.role === "system") return false;
        // Drop deep_research followup msgs — their events were merged
        // into the parent (outline-preview) bubble.
        if (deepResearchMergeMap.followupIndices.has(originalIndex))
          return false;
        return true;
      })
      .map(({ msg, originalIndex }) => {
        // Splice in the merged event stream when this row owns a
        // deep_research two-turn pair.
        const merged = deepResearchMergeMap.mergedByParent.get(originalIndex);
        const effectiveMsg: ChatMessageItem = merged
          ? {
              ...msg,
              events: merged.mergedEvents,
              content: merged.mergedContent,
            }
          : msg;
        if (effectiveMsg.role === "user") {
          preceding = effectiveMsg;
          return {
            msg: effectiveMsg,
            originalIndex,
            pairedUserMessage: null as ChatMessageItem | null,
          };
        }
        const pairedUserMessage = preceding;
        return { msg: effectiveMsg, originalIndex, pairedUserMessage };
      });
  }, [visibleMessages, deepResearchMergeMap]);

  const lookupHistory = useMemo(
    () => isStreaming ? null : indexSolutions(messageRows), [isStreaming, messageRows],
  );
  const usageByRow = useMemo(() => {
    const totals = cumulativeMessageUsage(messageRows.map(row => row.msg));
    return new Map(messageRows.map((row, index) => [row.originalIndex, totals[index]]));
  }, [messageRows]);

  const lastRenderedAssistantIndex = useMemo(() => {
    for (let idx = messageRows.length - 1; idx >= 0; idx -= 1) {
      if (messageRows[idx].msg.role === "assistant")
        return messageRows[idx].originalIndex;
    }
    return -1;
  }, [messageRows]);

  // Auto-play (when enabled) must fire only for a reply that JUST finished
  // generating — never when loading history. We capture the last-assistant
  // index at the moment streaming flips off; the matching speaker button
  // plays once. Switching sessions clears the marker. Uses the "adjust state
  // during render" pattern (state-vs-prop comparison, like the API-key reset
  // in ServiceConfigEditor) — both branches are conditional and bounded.
  const [prevStreaming, setPrevStreaming] = useState(isStreaming);
  const [prevSession, setPrevSession] = useState(sessionId);
  const [freshlyCompletedIndex, setFreshlyCompletedIndex] = useState<
    number | null
  >(null);
  if (prevSession !== sessionId) {
    setPrevSession(sessionId);
    setPrevStreaming(false);
    setFreshlyCompletedIndex(null);
  } else if (prevStreaming !== isStreaming) {
    setPrevStreaming(isStreaming);
    if (!isStreaming && lastRenderedAssistantIndex >= 0) {
      setFreshlyCompletedIndex(lastRenderedAssistantIndex);
    }
  }

  const { rate: voiceRate, setRate: setVoiceRate } = useVoicePlaybackRate(
    sessionId ? JSON.stringify([activeWorkspaceId(), sessionId]) : undefined,
  );

  return (
    <>
      {messageRows.map(({ msg, originalIndex, pairedUserMessage }, rowIndex) => {
        const i = originalIndex;
        if (msg.role === "user") {
          const sib =
            msg.id !== undefined ? siblingsByMessageId.get(msg.id) : undefined;
          const reply = messageRows[rowIndex + 1]?.msg;
          const orphanedFailure =
            reply?.role === "assistant" && reply.parentMessageId === msg.id
              ? null
              : msg.orphanedFailedTurn;
          const consultationEvents = reply?.role === "assistant"
            ? (reply.events ?? []).filter(event => event.metadata?.trace_kind === "subagent_event")
            : [];
          return (
            <div
              key={`${msg.role}-${i}`}
              className="w-full"
              data-chat-message-id={msg.id}
              data-chat-message-role={msg.role}
            >
              <UserMessage
                msg={msg}
                index={i}
                onPreviewAttachment={onPreviewAttachment}
                onCopy={onCopyAssistantMessage}
                onEdit={onEditMessage}
                onDiscardFailedSubmission={onDiscardFailedSubmission}
                onRetryFailedSubmission={onRetryFailedSubmission}
                editDisabled={isStreaming}
                siblingInfo={sib}
                onSwitchBranch={onSwitchBranch}
                availableKbNames={availableKbNames}
                kbDisplayNames={kbDisplayNames}
                showModeBadge={showModeBadge}
                onOpenConsultation={consultationEvents.length && onOpenConsultation
                  ? () => onOpenConsultation(consultationEvents)
                  : undefined}
              />
              {orphanedFailure ? (
                <div
                  role="alert"
                  data-orphaned-failed-turn={orphanedFailure.turn_id}
                  className="mt-3 flex w-full max-w-[min(520px,90%)] items-center gap-2 rounded-xl border border-[var(--destructive)]/30 bg-[var(--destructive)]/5 px-3 py-2"
                >
                  <AlertCircle className="h-4 w-4 shrink-0 text-[var(--destructive)]" />
                  <span className="min-w-0 flex-1 text-[12px] leading-[1.5] text-[var(--foreground)]">
                    {orphanedFailure.error || t("The turn was interrupted.")}
                  </span>
                  {!isStreaming && rowIndex === messageRows.length - 1 &&
                    canResendLastTurn && orphanedFailure.retryable && onResendLastTurn ? (
                    <button
                      type="button"
                      onClick={onResendLastTurn}
                      className="shrink-0 rounded-md px-2 py-1 text-[11.5px] font-medium text-[var(--destructive)] hover:bg-[var(--destructive)]/10"
                    >
                      {t("Retry")}
                    </button>
                  ) : null}
                </div>
              ) : null}
              {(() => {
                const threads = threadsForMessage(msg.id);
                return threads?.length && onOpenThread && onDeleteThread ? (
                  <MessageThreadMarker
                    threads={threads}
                    align="right"
                    onOpen={onOpenThread}
                    onDelete={onDeleteThread}
                    onDetach={onDetachThread}
                  />
                ) : null;
              })()}
            </div>
          );
        }

        const isActiveAssistant =
          isStreaming && i === lastRenderedAssistantIndex;
        const msgDone = !isActiveAssistant;
        const showActions = msgDone && hasVisibleMarkdownContent(msg.content);
        const events = msg.events ?? [];
        const terminalError = [...events].reverse().find(
          (event) => event.type === "error" && Boolean(event.metadata?.turn_terminal),
        ) ?? (!hasVisibleMarkdownContent(msg.content)
          ? [...events].reverse().find((event) => event.type === "error")
          : undefined);
        const stopped = terminalError?.metadata?.status === "cancelled" ||
          events.some((event) => event.type === "done" && event.metadata?.status === "cancelled");
        const emptyResponse = !hasVisibleMarkdownContent(msg.content) &&
          !msg.attachments?.length &&
          !events.some((event) => ["result", "tool_call", "tool_result", "wait_for_input"].includes(event.type));
        const terminalErrorRetryable = Boolean(
          (terminalError?.metadata as { retryable?: boolean } | undefined)
            ?.retryable,
        );
        const isLastAssistant = i === lastRenderedAssistantIndex;
        const showRegenerate =
          !isStreaming &&
          isLastAssistant &&
          Boolean(pairedUserMessage) &&
          (!pairedUserMessage?.capability ||
            pairedUserMessage?.capability === "chat") &&
          (showActions || terminalErrorRetryable);
        const showResend =
          !isStreaming &&
          isLastAssistant &&
          canResendLastTurn &&
          Boolean(pairedUserMessage?.requestSnapshot) &&
          Boolean(onResendLastTurn);
        // Retry takes a turn the server has saved: its new attempt is a
        // sibling of this one, under the same parent.
        const retryTarget =
          onRetryTurn &&
          (showRegenerate || showResend) &&
          pairedUserMessage?.id != null &&
          pairedUserMessage.id > 0 &&
          !pairedUserMessage.failedSubmission
            ? pairedUserMessage
            : null;
        const deletableTurnUserId =
          msgDone && pairedUserMessage?.id != null && onDeleteTurn
            ? pairedUserMessage.id
            : null;
        const showDelete = deletableTurnUserId != null;

        const costSummary = msgDone ? messageUsage(msg.events) : null;

        // 讲解完成后的再讲入口：普通对话（chat/空）和 deep_solve 都可能是
        // 学生在问题；visualize / video_lesson 自己的回复不再叠一个入口。
        const questionOf = (content: string) => visibleQuestionText(content);
        let followupSource = pairedUserMessage;
        let followupQuestion =
          typeof pairedUserMessage?.content === "string"
            ? pairedUserMessage.content
            : null;
        // 找原题时的候选范围：只回溯到当前配对的用户消息之前（不含它自己）。
        let pairedUserIndex = -1;
        for (let j = originalIndex - 1; j >= 0; j -= 1) {
          if (visibleMessages[j] === pairedUserMessage) {
            pairedUserIndex = j;
            break;
          }
        }
        const findEarlierProblem = (opts: {
          skipAttempts: boolean;
          topicOnly?: boolean;
        }): { previous: ChatMessageItem; candidate: string } | null => {
          const validTopic =
            hintTopic && hintTopic !== "pending" && hintTopic !== "general"
              ? hintTopic
              : "";
          let earliestAttempt: { previous: ChatMessageItem; candidate: string } | null = null;
          for (let j = pairedUserIndex - 1; j >= 0; j -= 1) {
            const previous = visibleMessages[j];
            if (previous?.role !== "user" || typeof previous.content !== "string") {
              continue;
            }
            const raw = previous.content;
            if (META_FOLLOWUP.test(raw)) continue;
            const candidate = questionOf(raw);
            if (!candidate) continue;
            if (
              validTopic &&
              (problemKey(candidate) === validTopic || problemKey(raw) === validTopic)
            ) {
              return { previous, candidate };
            }
            if (opts.topicOnly) continue;
            if (opts.skipAttempts && looksLikeStudentAttempt(candidate)) {
              earliestAttempt = { previous, candidate };
              continue;
            }
            return { previous, candidate };
          }
          return opts.skipAttempts ? earliestAttempt : null;
        };
        // “直接看答案 / 再讲细一点”这类轮次本身不是题目；从更早的用户消息
        // 里找回原题，连同原图一起交给画图/视频，否则会去画那句指令。
        // “先讲思路”里学生答了 "x = 4" 后点画图/生成课件，paired 是作答，
        // 同样要从更早的用户消息找回原题（2026-12-14 真机复现）。
        if (followupQuestion && !pairedUserMessage?.attachments?.some(a=>a.type==="image")) {
          const pairedBare = questionOf(followupQuestion);
          const pairedIsMeta = META_FOLLOWUP.test(followupQuestion);
          const validTopic =
            hintTopic && hintTopic !== "pending" && hintTopic !== "general"
              ? hintTopic
              : "";
          const pairedMatchesTopic = Boolean(
            validTopic &&
              (problemKey(pairedBare) === validTopic ||
                problemKey(followupQuestion) === validTopic),
          );
          const pairedIsAttempt =
            looksLikeStudentAttempt(followupQuestion) &&
            (pairedIsMeta || (hintMode && !pairedMatchesTopic));
          if (pairedIsMeta || pairedIsAttempt) {
            const found = findEarlierProblem({ skipAttempts: true });
            if (found) {
              followupSource = found.previous;
              followupQuestion = found.candidate;
            }
          } else if (hintMode && !pairedMatchesTopic && validTopic) {
            const found = findEarlierProblem({
              skipAttempts: false,
              topicOnly: true,
            });
            if (found) {
              followupSource = found.previous;
              followupQuestion = found.candidate;
            }
          }
        }
        const followupAttachments = (followupSource?.attachments ?? []).filter(
          (attachment) =>
            attachment.type === "image" &&
            Boolean(attachment.base64 || attachment.url),
        );
        if(followupAttachments.length && followupSource) followupQuestion=followupSource.content;
        const photoOnly = !followupQuestion?.trim() && followupAttachments.length > 0;
        if (photoOnly) {
          followupQuestion = "请根据所附原题图片讲解";
        }
        const verificationKey = !photoOnly && msg.capability === "deep_solve" && msgDone
          ? verifyCacheKey(followupQuestion || pairedUserMessage?.content || "", msg.content, followupAttachments)
          : "";
        const showFollowupActions =
          showActions &&
          !compactActions &&
          followupQuestion !== null &&
          (!msg.capability ||
            msg.capability === "chat" ||
            // 画图讲之后也应能直接换“画图讲 / 生成课件”，否则用户要退回
            // 题目列表重新点一次（2026-12-07 真机测试）。
            msg.capability === "visualize" ||
            msg.capability === "deep_solve");

        // Look at the last three completed exchanges only while video is being made.
        // Jump to the existing viewer; never copy or execute its HTML in a second frame.
        const waitingForVideo = isActiveAssistant && !compactActions && pairedUserMessage &&
          featureFlags.problemVideoLessonUi &&
          (msg.capability === "video_lesson" || events.some(e => e.source === "video_lesson")) &&
          !events.some(e => e.type === "error" || e.type === "done" ||
            (e.type === "result" && extractVideoLessonResult(e.metadata)));
        const existingDiagram = waitingForVideo && pairedUserMessage
          ? indexSolutions(messageRows.slice(Math.max(0,rowIndex-7),rowIndex-1)
              .filter(row=>row.msg.capability === "visualize"))(
                pairedUserMessage.content, pairedUserMessage.attachments ?? [], i,
                pairedUserMessage.requestSnapshot).visualize
          : undefined;
        const prior = showActions && !compactActions && followupSource && lookupHistory &&
          (showFollowupActions || msg.capability === "video_lesson")
          ? lookupHistory(followupSource.content, followupSource.attachments ?? [], i, followupSource.requestSnapshot) : {};
        const jump = (at: number) => {
          const target = solutionNodes.current.get(at);
          target?.focus({preventScroll:true});
          target?.scrollIntoView?.({block:"start", behavior:"auto"});
        };

        return (
          <div
            key={`${msg.role}-${i}`}
            className="w-full"
            tabIndex={-1}
            ref={node => {
              if (node) solutionNodes.current.set(i, node);
              else solutionNodes.current.delete(i);
            }}
            data-chat-message-id={msg.id}
            data-chat-message-role={msg.role}
          >
            {existingDiagram != null && (
              <button type="button" onClick={()=>jump(existingDiagram)}
                className="mb-2 rounded-full border px-3 py-2 text-sm text-[var(--lt-blue)]">
                等待时回看本题的画图解题
              </button>
            )}
            <InlineFileCardProvider
              attachments={msg.attachments ?? []}
              events={msg.events}
              onOpen={onPreviewAttachment}
            >
              <AssistantMessage
                msg={msg}
                isStreaming={isActiveAssistant}
                tutorMode={tutorMode}
                outlineStatus={outlineStatusByIndex.get(i)}
                sessionId={sessionId}
                language={language}
                onConfirmOutline={onConfirmOutline}
                onSubmitUserReply={onSubmitUserReply}
                onAnswerMasteryQuestion={onAnswerMasteryQuestion}
                onSkipMasteryQuestion={onSkipMasteryQuestion}
                onChallengeMasteryQuestion={onChallengeMasteryQuestion}
                researchRequestSnapshot={
                  pairedUserMessage?.requestSnapshot ?? null
                }
                onTraceToggle={handleTraceToggle}
                masteryGrades={masteryGrades}
                masterySkips={masterySkips}
                masteryAnswerRejections={masteryAnswerRejections}
                onRetryVideoLesson={showRegenerate ? onRegenerateMessage : undefined}
                onPreviewAttachment={onPreviewAttachment}
                illustrationSource={
                  followupAttachments[0]
                    ? imageSrcForAttachment(followupAttachments[0]) ?? undefined
                    : undefined
                }
                onSwapVisualization={
                  onExplainAgainAnimated && followupQuestion
                    ? (mode: string, feedback?: string) =>
                        onExplainAgainAnimated(
                          followupQuestion as string,
                          followupAttachments,
                          mode,
                          feedback,
                        )
                    : undefined
                }
              />
            </InlineFileCardProvider>
            {isActiveAssistant && tutorMode && !hasVisibleMarkdownContent(msg.content) &&
              pairedUserMessage?.capability === "deep_solve" && <SlowSolveNotice />}
            <GeneratedFileCards
              attachments={msg.attachments ?? []}
              events={msg.events}
              content={msg.content}
              onOpen={onPreviewAttachment}
            />
            {(() => {
              // A turn that died (LLM/provider failure, interruption) ends
              // with a turn_terminal error event. Surface it as an error
              // card with an inline retry instead of leaving a bare trace.
              if (isActiveAssistant) return null;
              if (stopped) return (
                <div role="status" className="mt-3 flex items-center gap-2 text-sm text-[var(--muted-foreground)]">
                  <Square className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{t("Stopped")}</span>
                </div>
              );
              if (!terminalError && !emptyResponse) return null;
              return (
                <div role="alert" className="mt-3 flex w-full max-w-[min(520px,90%)] items-center gap-2 rounded-xl border border-[var(--destructive)]/30 bg-[var(--destructive)]/5 px-3 py-2">
                  <AlertCircle className="h-4 w-4 shrink-0 text-[var(--destructive)]" />
                  <span className="min-w-0 flex-1 text-[12px] leading-[1.5] text-[var(--foreground)]">
                    {terminalError?.content || (terminalError
                      ? t("The turn was interrupted.")
                      : t("No response was generated. Please try again."))}
                  </span>
                  {showRegenerate ? (
                    <button
                      type="button"
                      onClick={() => onRegenerateMessage()}
                      className="shrink-0 rounded-md px-2 py-1 text-[11.5px] font-medium text-[var(--destructive)] hover:bg-[var(--destructive)]/10"
                    >
                      {t("Retry")}
                    </button>
                  ) : null}
                  {showResend && !showRegenerate ? (
                    <button
                      type="button"
                      onClick={() => onResendLastTurn?.()}
                      className="shrink-0 rounded-md px-2 py-1 text-[11.5px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                    >
                      {t("Resend")}
                    </button>
                  ) : null}
                </div>
              );
            })()}
            {(showActions || costSummary || showDelete) && (
              <div className="mt-3 flex flex-wrap items-center gap-2">
                {(showActions || showDelete) && (
                  <div className="contents">
                    <button
                      type="button"
                      onClick={() =>
                        setMoreActionsId(moreActionsId === i ? null : i)
                      }
                      aria-expanded={moreActionsId === i} className="order-2 rounded-md px-2 py-1 text-[11.5px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/50 hover:text-[var(--foreground)]"
                    >
                      {moreActionsId === i ? t("Collapse") : t("More") + " ▾"}
                    </button>
                    {moreActionsId === i ? (
                      <div className="order-4 flex basis-full flex-wrap items-center gap-2">
                        {showActions && (
                          <CopyActionButton
                            content={msg.content}
                            onCopy={onCopyAssistantMessage}
                          />
                        )}
                        {showActions && !compactActions && (
                          <>
                            <PlayAudioButton
                              playbackRate={voiceRate}
                              content={msg.content}
                              conversationKey={sessionId ?? undefined}
                              autoPlayFresh={
                                isLastAssistant && freshlyCompletedIndex === i
                              }
                            />
                            {i === lastRenderedAssistantIndex && (
                              <select
                                aria-label={t("Playback speed")}
                                className="rounded bg-transparent px-1 text-xs text-[var(--muted-foreground)]"
                                value={voiceRate}
                                onChange={(event) => setVoiceRate(Number(event.target.value))}
                              >
                                {VOICE_PLAYBACK_RATES.map((rate) => (
                                  <option key={rate} value={rate}>{rate}×</option>
                                ))}
                              </select>
                            )}
                          </>
                        )}
                        {showDelete && !compactActions && (
                          <DeleteTurnButton
                            onDelete={() => onDeleteTurn?.(deletableTurnUserId)}
                          />
                        )}
                      </div>
                    ) : null}
                    {/* One way to try a turn again. Where the surface can
                        take the turn back into its composer, Retry does that
                        and the learner edits before sending; elsewhere it
                        reruns the turn as it was. Regenerate and Resend were
                        two identical icons offered side by side. */}
                    {(!stopped && (terminalError || emptyResponse) && (showRegenerate || showResend)) ? null : retryTarget ? (
                      <RoughActionButton
                        icon={RotateCcw}
                        label={t("Retry")}
                        onClick={() => onRetryTurn?.(retryTarget)}
                      />
                    ) : showActions && showRegenerate ? (
                      <RoughActionButton
                        icon={RefreshCcw}
                        label={t("Regenerate")}
                        onClick={() => onRegenerateMessage()}
                      />
                    ) : showResend ? (
                      <RoughActionButton
                        icon={RefreshCcw}
                        label={t("Resend")}
                        onClick={() => onResendLastTurn?.()}
                      />
                    ) : null}
                    {showActions && assistantActions?.(msg)}
                    {([["deep_solve","对话解题"],["visualize","画图解题"],["video_lesson","视频解题"]] as const)
                      .map(([mode, label]) => {
                        const at = prior[mode];
                        if (at == null || (mode === "video_lesson" && !featureFlags.problemVideoLessonUi)) return null;
                        return <button key={mode} type="button" onClick={() => jump(at)}
                          title="跳转到本次会话已有的解题记录，不会重新生成"
                          className="rounded-full border px-3 py-1 text-xs text-[var(--lt-blue)]">
                          回看{label}
                        </button>;
                      })}
                    {/* 解法独立验证卡：deep_solve 回复专属（P2-1，2026-11-13） */}
                    {showActions && !compactActions && verificationKey && typeof pairedUserMessage?.content === "string" ? (
                      <VerifySolutionButton
                        key={verificationKey}
                        cacheKey={verificationKey}
                        question={followupQuestion || pairedUserMessage.content}
                        solution={msg.content}
                        auto={isLastAssistant && freshlyCompletedIndex === i}
                      />
                    ) : null}
                    {/* 画图讲的结论由同一轮模型生成，复杂计算可能算错；
                        一键交给讲题链路重算，避免学生把错结论当答案。 */}
                    {showFollowupActions &&
                    followupQuestion &&
                    msg.capability === "visualize" &&
                    onCheckVisualization ? (
                      <FollowupPillButton
                        icon={ShieldCheck}
                        label="核对答案"
                        tooltip="用讲题链路重新算一遍"
                        disabled={isStreaming}
                        onClick={() =>
                          onCheckVisualization(followupQuestion, followupAttachments)
                        }
                      />
                    ) : null}
                    {/* 对话讲完的下一步：同一会话里换一种方式再讲。
                        画图讲走一次性 visualize（render_mode=auto，按题型/图形
                        对象自动路由）、生成课件走 video_lesson。两者都只对这一轮生效，不改变会话原本的
                        模式。「动画再讲」（math_animator）已于 2026-12-12
                        下线，见 web/lib/solve-modes.ts 的决策注释。 */}
                    {showFollowupActions && followupQuestion && onExplainAgainAnimated ? (
                      <FollowupPillButton
                        icon={Shapes}
                        label={prior.visualize != null ? "重新生成画图解题" : "画图解题"}
                        tooltip="用图示把这道题再讲一遍"
                        disabled={isStreaming}
                        onClick={() =>
                          onExplainAgainAnimated(
                            followupQuestion,
                            followupAttachments,
                            "auto",
                          )
                        }
                      />
                    ) : null}
                    {featureFlags.problemVideoLessonUi && showFollowupActions && followupQuestion && onGenerateVideoLesson ? (
                      <FollowupPillButton
                        icon={Clapperboard}
                        label={prior.video_lesson != null ? "重新生成视频解题" : "视频解题"}
                        tooltip="生成分步讲解课件，复杂题目可能需要几分钟"
                        disabled={isStreaming}
                        onClick={() =>
                          onGenerateVideoLesson(followupQuestion, followupAttachments)
                        }
                      />
                    ) : null}
                  </div>
                )}
                {/* 解题后的关联微课推荐（2026-12-03）：讲完这道题，如果该知识点
                    已有内置微课，尾部给"相关微课"入口秒开。零 token 本地归类，
                    未命中不渲染。只挂最后一条完成的助手消息，历史回看不请求。 */}
                {showFollowupActions &&
                !isStreaming &&
                isLastAssistant &&
                followupQuestion &&
                (!msg.capability ||
                  msg.capability === "chat" ||
                  msg.capability === "deep_solve") ? (
                  <SolveTeachingActions
                    key={tutorMode ? getActiveChildId() : undefined}
                    lessonId={tutorMode && !terminalError && !stopped && sessionId && msg.id != null
                      ? "lesson-" + encodeURIComponent(JSON.stringify([sessionId, msg.id])).replaceAll("_", "__").replaceAll("%", "_p") : undefined}
                    photoOnly={photoOnly}
                    draw={onExplainAgainAnimated && !isStreaming ? (q) => onExplainAgainAnimated(q, followupAttachments, "auto") : undefined}
                    movie={featureFlags.problemVideoLessonUi && onGenerateVideoLesson && !isStreaming ? (q) => onGenerateVideoLesson(q, followupAttachments) : undefined}
                    question={visibleQuestionText(followupQuestion) || followupQuestion}
                    solution={msg.content}
                  />
                ) : null}
                {(featureFlags.knowledgeMicroLessons || featureFlags.problemVideoLessonUi) && showFollowupActions && !isStreaming && isLastAssistant && followupQuestion ? (
                  <RelatedLessonCard question={followupQuestion} />
                ) : null}
                {costSummary && !compactActions && (
                  // The room left beside the actions is what the usage pill
                  // measures itself against (see UsageFooter).
                  <div className="order-3 flex min-w-0 flex-1 justify-end pl-2 [container-type:inline-size]">
                    <UsageFooter turn={costSummary} session={usageByRow.get(i) ?? costSummary} />
                  </div>
                )}
              </div>
            )}
            {moreActionsId === i && showActions && showAnswerFeedback && !compactActions ? (
              <AnswerFeedback
                sessionId={sessionId}
                messageId={msg.id}
                turnId={msg.trace?.turn_id}
                capability={msg.capability}
                question={
                  typeof pairedUserMessage?.content === "string"
                    ? visibleQuestionText(pairedUserMessage.content)
                    : ""
                }
                answer={msg.content}
              />
            ) : null}
            {(() => {
              const threads = threadsForMessage(msg.id);
              return threads?.length && onOpenThread && onDeleteThread ? (
                <MessageThreadMarker
                  threads={threads}
                  align="left"
                  onOpen={onOpenThread}
                  onDelete={onDeleteThread}
                  onDetach={onDetachThread}
                />
              ) : null;
            })()}
          </div>
        );
      })}
    </>
  );
});

ChatMessageList.displayName = "ChatMessageList";

/** Above a message handed to someone: their mark and "Handed to <name>". */
function HandedToBadge({
  kind,
  id,
  agentKind,
}: {
  kind: "partner" | "subagent";
  id: string;
  agentKind?: string;
}) {
  const { t } = useTranslation();
  const partner = usePartner(kind === "partner" ? id : null);
  const name = partner?.name ?? id;
  return (
    <div className="flex items-center justify-end gap-1.5 pr-1 text-[11px] text-[var(--muted-foreground)]">
      <AnswererMark answerer={{ kind, id, name, agent: agentKind }} size={14} />
      <span>{t("trace.answerer.handedTo", { name })}</span>
    </div>
  );
}

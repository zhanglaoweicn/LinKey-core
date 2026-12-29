"use client";

import { Fragment, memo, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";

import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import AnswerStepRail from "@/components/common/AnswerStepRail";
import { normalizeMathMarkup } from "@/lib/latex-normalize";
import { extractAnswerSteps } from "@/lib/answer-steps";
import { extractAnswer } from "@/lib/answer-extract";
import { useReading } from "@/context/ReadingContext";
import type { StreamEvent } from "@/features/chat/model/protocol";
import {
  hasVisibleMarkdownContent,
  repairChineseEmphasis,
  repairMalformedStrongEmphasis,
  stripArtifactAnnotations,
} from "@/lib/markdown-display";
import {
  linkifyLocatorCitations,
  verifiedReadingLocators,
} from "@/lib/reading-citations";
import { linkifyMediaTimestamps } from "@/lib/reading-media-citations";
import { parseModelThinkingSegments } from "@/lib/think-segments";
import { useSmoothStreamText } from "@/hooks/useSmoothStreamText";

interface AssistantResponseProps {
  content: string;
  className?: string;
  /**
   * When true, the renderer drives the visible text through a rAF
   * typewriter (``useSmoothStreamText``) so the markdown grows at a
   * steady, frame-aligned pace even when the upstream LLM emits
   * uneven chunks. Pass ``false`` for completed turns and any non-
   * streaming surface — the hook short-circuits to a pass-through
   * in that case.
   */
  isStreaming?: boolean;
  readingMaterialId?: string;
  readingMaterialRevision?: number;
  events?: StreamEvent[];
  language?: string;
}

function AssistantResponseImpl({
  content,
  className = "text-[16px] leading-[1.75]",
  isStreaming = false,
  readingMaterialId,
  readingMaterialRevision,
  events,
  language,
}: AssistantResponseProps) {
  const displayContent = useSmoothStreamText(content, isStreaming);
  // A locator becomes interactive only when this turn's persisted reading-tool
  // events prove it belongs to the material that was open for the turn. The
  // currently open material is used only for an extra range check; it never
  // supplies identity for a historical answer.
  const { material } = useReading();
  const verifiedLocators = useMemo(
    () =>
      verifiedReadingLocators(
        events,
        readingMaterialId,
        readingMaterialRevision,
      ),
    [events, readingMaterialId, readingMaterialRevision],
  );
  const citedContent = useMemo(() => {
    if (
      material?.unit === "segment" &&
      (!readingMaterialId || material.material_id === readingMaterialId) &&
      (!readingMaterialRevision ||
        material.revision === readingMaterialRevision)
    ) {
      return linkifyMediaTimestamps(displayContent);
    }
    return readingMaterialId && verifiedLocators.size > 0
      ? linkifyLocatorCitations(displayContent, {
          materialId: readingMaterialId,
          materialRevision: readingMaterialRevision,
          allowedLocators: verifiedLocators,
          ...(material?.material_id === readingMaterialId &&
          (!readingMaterialRevision ||
            material.revision === readingMaterialRevision)
            ? { maxLocator: material.unit_count }
            : {}),
        })
      : displayContent;
  }, [
    displayContent,
    material,
    readingMaterialId,
    readingMaterialRevision,
    verifiedLocators,
  ]);
  const segments = useMemo(
    () => parseModelThinkingSegments(stripArtifactAnnotations(citedContent)),
    [citedContent],
  );
  const bodyRef = useRef<HTMLDivElement>(null);
  const plainText = useMemo(
    () =>
      segments
        .filter((segment) => segment.kind !== "think")
        .map((segment) => segment.content)
        .join("\n\n"),
    [segments],
  );
  // 答案前置（2026-11-27）：模型习惯把"答案："写在最后，学生要翻全文才看得到。
  // 说完之后抽出来做一张卡，正文默认折叠。流式过程中不抽——半截的
  // "答案："可能正是"答案：____"。
  const answer = useMemo(
    () => (isStreaming ? null : extractAnswer(plainText)),
    [isStreaming, plainText],
  );
  // null = 用默认：短讲解展开，长讲解先折叠。
  // 刚流式看完的这一条不折叠——学生可能正读到一半，说完就收起来会像"答案消失"。
  // 重新打开对话（历史消息）才按长度折叠。
  //
  // 状态用 state 承载而不是 ref：渲染期读写 ref 在并发渲染下会读到别的帧，
  // 这里用 React 允许的"渲染期按 props 调整 state"（同一次渲染内立即重跑）。
  const [sawStreaming, setSawStreaming] = useState(isStreaming);
  if (isStreaming && !sawStreaming) setSawStreaming(true);
  const [bodyOpenOverride, setBodyOpenOverride] = useState<boolean | null>(null);
  const bodyOpen =
    bodyOpenOverride ??
    (!answer || answer.body.length < 420 || sawStreaming);

  // 只对"已说完"的讲解抽步骤：流式过程中半截的编号列表会误判。
  const steps = useMemo(() => {
    if (isStreaming) return [];
    return extractAnswerSteps(answer ? answer.body : plainText);
  }, [isStreaming, answer, plainText]);
  // 逐步看：一次只揭示一步，避免长讲解一次倒完；换讲解自动退出。
  const [revealStep, setRevealStep] = useState<number | null>(null);
  const [revealStepsRef, setRevealStepsRef] = useState(steps);
  if (revealStepsRef !== steps) {
    setRevealStepsRef(steps);
    setRevealStep(null);
  }

  // Decide whether the message has anything worth rendering. We consider both
  // ordinary markdown segments and model-thinking blocks: a turn that only
  // ever produced a <think> scratchpad should still render the collapsed card
  // instead of dropping the assistant bubble entirely.
  // 2026-11-27：模型思考（<think>）不展示给学生。它常出现"图片里没有图，
  // 我不能凭空猜测"这类与最终答案矛盾的过程话；学生要的是讲解本身。
  const hasRenderableSegment = useMemo(() => {
    return segments.some(
      (segment) =>
        segment.kind !== "think" && hasVisibleMarkdownContent(segment.content),
    );
  }, [segments]);

  if (!hasRenderableSegment && !answer) return null;

  const renderMarkdown = (content: string, key: string) => {
    const repairedContent = isStreaming
      ? repairMalformedStrongEmphasis(content)
      : repairChineseEmphasis(
          repairMalformedStrongEmphasis(content),
          language,
        );
    if (!hasVisibleMarkdownContent(repairedContent)) return null;
    return (
      <MarkdownRenderer
        key={key}
        content={repairedContent}
        variant="prose"
        learningTextSize={16}
        className="text-[var(--foreground)]"
      />
    );
  };

  // role="article" lets screen-reader users locate each assistant turn as a
  // structured landmark. aria-live="polite" + aria-atomic="false" announces
  // streamed-in content as the user pauses, without re-reading the whole
  // bubble each token. Together this is the minimal pattern that turns a
  // silent stream into an audible one.
  return (
    <div
      role="article"
      aria-live="polite"
      aria-atomic="false"
      className={className}
    >
      {answer ? (
        <>
          <div className="mb-2.5 flex flex-wrap items-baseline gap-x-2.5 gap-y-1 rounded-xl border border-[var(--lt-coral)]/30 bg-[var(--lt-coral)]/[0.07] px-3.5 py-2.5">
            <span className="text-[10.5px] font-medium tracking-wide text-[var(--lt-coral)]">
              答案
            </span>
            <span className="text-[17px] font-semibold leading-snug text-[var(--lt-ink)]">
              <RichInlineMarkdown content={normalizeMathMarkup(answer.answer)} />
            </span>
          </div>
          {bodyOpen ? (
            <>
              {steps.length >= 2 ? (
                <AnswerStepRail
                  steps={steps}
                  containerRef={bodyRef}
                  revealStep={revealStep}
                  onRevealStep={(index) => setRevealStep(index)}
                  onExitReveal={() => setRevealStep(null)}
                />
              ) : null}
              {revealStep !== null && steps.length >= 2 ? (
                (() => {
                  const index = Math.min(Math.max(1, revealStep), steps.length);
                  const step = steps[index - 1];
                  return (
                    <div className="mb-2 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-3.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-[var(--lt-muted)]">
                          <span className="grid h-5 w-5 place-items-center rounded-full bg-[var(--lt-coral)]/[0.12] text-[11px] text-[var(--lt-coral)]">
                            {index}
                          </span>
                          逐步看 · 第 {index} / {steps.length} 步
                        </span>
                        <button
                          type="button"
                          onClick={() => setRevealStep(null)}
                          className="rounded-full border border-[var(--lt-line)] px-2.5 py-0.5 text-[11px] text-[var(--lt-muted)] transition-colors hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)]"
                        >
                          看完整过程
                        </button>
                      </div>
                      <div className="mt-2.5 text-[14.5px] leading-relaxed text-[var(--lt-ink)]">
                        <RichInlineMarkdown content={step.text} />
                      </div>
                      <div className="mt-3 flex items-center justify-between gap-2 border-t border-dashed border-[var(--lt-line)] pt-2.5">
                        <button
                          type="button"
                          disabled={index <= 1}
                          onClick={() => setRevealStep(index - 1)}
                          className="rounded-lg border border-[var(--lt-line)] px-2.5 py-1 text-[11.5px] text-[var(--lt-ink-2)] transition-colors hover:bg-[var(--lt-surface-2)] disabled:opacity-40"
                        >
                          上一步
                        </button>
                        {index < steps.length ? (
                          <button
                            type="button"
                            onClick={() => setRevealStep(index + 1)}
                            className="rounded-lg bg-[var(--lt-coral)] px-3 py-1.5 text-[12px] font-medium text-white"
                          >
                            下一步
                          </button>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setRevealStep(null)}
                            className="rounded-lg bg-[var(--lt-coral)] px-3 py-1.5 text-[12px] font-medium text-white"
                          >
                            看答案与完整过程
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })()
              ) : (
                <>
                  <div ref={bodyRef}>{renderMarkdown(answer.body, "body")}</div>
                  {answer.body.trim() ? (
                    <button
                      type="button"
                      onClick={() => setBodyOpenOverride(false)}
                      className="mt-1 inline-flex items-center gap-1 rounded-full border border-[var(--lt-line)] px-2.5 py-0.5 text-[11px] text-[var(--lt-muted)] transition-colors hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)]"
                    >
                      收起过程 <ChevronUp size={12} />
                    </button>
                  ) : null}
                </>
              )}
            </>
          ) : (
            <button
              type="button"
              onClick={() => setBodyOpenOverride(true)}
              className="inline-flex items-center gap-1 rounded-full border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-3 py-1 text-[11.5px] text-[var(--lt-ink-2)] transition-colors hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)]"
            >
              看完整过程{steps.length >= 2 ? ` · ${steps.length} 步` : ""}
              <ChevronDown size={12} />
            </button>
          )}
        </>
      ) : (
        <div ref={bodyRef}>
          {segments.map((segment, index) => {
            if (segment.kind === "think") {
              return null;
            }
            return (
              <Fragment key={`text-${index}`}>
                {renderMarkdown(segment.content, `text-${index}`)}
              </Fragment>
            );
          })}
        </div>
      )}
    </div>
  );
}

// Memoize so completed messages don't re-parse markdown when an
// unrelated streaming sibling updates the parent — the streaming
// message gets a fresh ``msg.content`` per delta and re-renders
// naturally, but every other bubble keeps its previous render output.
const AssistantResponse = memo(AssistantResponseImpl);
AssistantResponse.displayName = "AssistantResponse";
export default AssistantResponse;

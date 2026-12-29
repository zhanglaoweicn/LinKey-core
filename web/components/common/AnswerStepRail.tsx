"use client";
/**
 * 讲解的步骤条（2026-11-26 step 协议）。
 *
 * 一条讲解如果有编号步骤，就在正文上方给一排「第 N 步」：
 * - 点某一步 → 滚到正文对应的位置（按标题前缀在容器里定位）；
 * - 「问第 N 步」→ 把步骤上下文塞进输入框，只讲这一步。
 *
 * 定位不依赖 markdown 渲染器加 id：容器里找第一个以标题前缀开头的块。
 */

import { useState, type RefObject } from "react";
import { ListOrdered, MessageCircleQuestion } from "lucide-react";

import type { AnswerStep } from "@/lib/answer-steps";

export const COMPOSER_PREFILL_EVENT = "linkey:composer-prefill";

function scrollToStep(container: HTMLElement | null, step: AnswerStep) {
  if (!container) return;
  const anchor = step.anchor.replace(/\s+/g, "");
  if (!anchor) return;
  const nodes = Array.from(container.querySelectorAll<HTMLElement>("p, li, h1, h2, h3, h4, td"));
  const hit = nodes.find((node) => (node.textContent || "").replace(/\s+/g, "").slice(0, 24).includes(anchor));
  hit?.scrollIntoView({ block: "center", behavior: "smooth" });
}

export default function AnswerStepRail({
  steps,
  containerRef,
  revealStep,
  onRevealStep,
  onExitReveal,
}: {
  steps: AnswerStep[];
  containerRef: RefObject<HTMLElement | null>;
  /** 逐步看模式当前揭示的步骤；null/undefined 表示完整正文模式 */
  revealStep?: number | null;
  onRevealStep?: (index: number) => void;
  onExitReveal?: () => void;
}) {
  const [active, setActive] = useState(1);
  // 换了一条讲解（steps 变成新数组）就回到第 1 步。用渲染期“按 props 调整
  // state”，避免 effect 里 setState 触发一轮多余的级联渲染。
  const [railSteps, setRailSteps] = useState(steps);
  if (railSteps !== steps) {
    setRailSteps(steps);
    setActive(1);
  }

  if (steps.length < 2) return null;
  const revealing = typeof revealStep === "number";
  const current = revealing
    ? steps.find((step) => step.index === revealStep) ?? steps[0]
    : steps.find((step) => step.index === active) ?? steps[0];

  const ask = () => {
    const text =
      `这道题的第 ${current.index} 步「${current.title}」我没看懂。` +
      "请只讲这一步：为什么这样做、和上一步怎么接、最容易错在哪；不要从头讲整道题。";
    window.dispatchEvent(new CustomEvent(COMPOSER_PREFILL_EVENT, { detail: text }));
  };

  return (
    <div data-lk-step={current.index} data-lk-anchor={current.anchor} className="mb-2.5 flex flex-wrap items-center gap-1.5 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-2.5 py-2">
      <span className="inline-flex items-center gap-1 text-[10.5px] font-medium tracking-wide text-[var(--lt-muted)]">
        <ListOrdered size={11} /> 步骤
      </span>
      {steps.map((step) => {
        const isActive = step.index === current.index;
        return (
          <button
            key={step.index}
            type="button"
            title={step.title}
            aria-pressed={isActive}
            onClick={() => {
              if (revealing && onRevealStep) {
                onRevealStep(step.index);
                return;
              }
              setActive(step.index);
              scrollToStep(containerRef.current, step);
            }}
            className={`rounded-full px-2 py-0.5 text-[11px] transition-colors ${
              isActive
                ? "bg-[var(--lt-coral)] text-white"
                : "bg-[var(--lt-surface)] text-[var(--lt-ink-2)] hover:bg-white"
            }`}
          >
            第 {step.index} 步
          </button>
        );
      })}
      {onRevealStep && onExitReveal ? (
        revealing ? (
          <button
            type="button"
            onClick={onExitReveal}
            className="ml-auto inline-flex items-center gap-1 rounded-full border border-[var(--lt-line)] px-2 py-0.5 text-[10.5px] text-[var(--lt-muted)] transition-colors hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)]"
          >
            看完整过程
          </button>
        ) : (
          <button
            type="button"
            onClick={() => onRevealStep(1)}
            className="ml-auto inline-flex items-center gap-1 rounded-full border border-[var(--lt-coral)]/35 bg-[var(--lt-coral)]/[0.07] px-2 py-0.5 text-[10.5px] font-medium text-[var(--lt-coral)] transition-colors hover:bg-[var(--lt-coral)]/[0.12]"
          >
            逐步看
          </button>
        )
      ) : null}
      <button
        type="button"
        onClick={ask}
        className={`${onRevealStep && onExitReveal ? "" : "ml-auto "}inline-flex items-center gap-1 rounded-full border border-[var(--lt-line)] px-2 py-0.5 text-[10.5px] text-[var(--lt-muted)] transition-colors hover:border-[var(--lt-coral)]/40 hover:text-[var(--lt-coral)]`}
      >
        <MessageCircleQuestion size={11} /> 没懂第 {current.index} 步
      </button>
    </div>
  );
}

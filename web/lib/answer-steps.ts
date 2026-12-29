/**
 * 从一段讲解 Markdown 里抽出"步骤"（2026-11-26 step 协议）。
 *
 * 为什么不直接让模型输出 steps[]：讲解还在流式渲染，改协议要动提示词、
 * 流式解析和渲染三处；先把"已经是编号列表"的讲解识别出来，零风险拿到
 * 步骤导航与"问这一步"。
 *
 * 规则（保守，宁可不出步骤也不乱切）：
 * - 只认顶格（缩进 ≤3 空格）的 `1.` `1、` `1．` `(1)`，忽略代码块内的行；
 * - 编号必须从 1 开始连续递增，至少 2 步、最多 12 步；
 * - 有多段编号列表时，取"从 1 开始"的那一段里最长的。
 */

export interface AnswerStep {
  index: number;
  /** 去掉 markdown 记号后的标题（截到 60 字） */
  title: string;
  /** 这一步的完整讲解正文（该行去掉编号与加粗记号后）；与 title 相同时是纯标题行 */
  text: string;
  /** 用于在渲染结果里定位这一步的文本前缀 */
  anchor: string;
}

// 兼容三种写法：`1. 标题`、`**1. 标题**`（模型很爱加粗）、`（1）标题`
const STEP_LINE =
  /^\s{0,3}(?:\*\*)?(\d{1,2})\s*[.、．)]\s+(.{2,})$|^\s{0,3}[（(](\d{1,2})[）)]\s*(.{2,})$/;

function cleanTitle(raw: string): string {
  return String(raw || "")
    .replace(/\*\*|__|`/g, "")
    .replace(/^\s+|\s+$/g, "")
    .replace(/\s+/g, " ")
    .slice(0, 60);
}

function cleanText(raw: string): string {
  return String(raw || "")
    .replace(/\*\*|__|`/g, "")
    .replace(/^\s+|\s+$/g, "")
    .replace(/\s+/g, " ");
}

export function extractAnswerSteps(markdown: string): AnswerStep[] {
  const text = String(markdown || "");
  if (!text.trim()) return [];
  const lines = text.split(/\r?\n/);
  let inFence = false;
  const runs: AnswerStep[][] = [];
  let current: AnswerStep[] = [];

  const flush = () => {
    if (current.length >= 2 && current[0].index === 1) runs.push(current);
    current = [];
  };

  for (const line of lines) {
    if (/^\s*(```|~~~)/.test(line)) {
      inFence = !inFence;
      continue;
    }
    if (inFence) continue;
    const m = line.match(STEP_LINE);
    if (!m) continue;
    const rawIndex = Number(m[1] ?? m[3]);
    const body = m[2] ?? m[4] ?? "";
    const title = cleanTitle(body);
    if (!Number.isFinite(rawIndex) || !title) continue;
    const index = rawIndex;
    // text 是这一步的完整讲解（不截断）；纯标题行时与 title 一致。
    const stepText = cleanText(body);
    if (index === current.length + 1) {
      current.push({ index, title, text: stepText, anchor: title.slice(0, 12) });
    } else if (index === 1) {
      flush();
      current = [{ index, title, text: stepText, anchor: title.slice(0, 12) }];
    } else {
      // 编号断了：这一段结束，等下一个从 1 开始的列表
      flush();
    }
  }
  flush();

  if (!runs.length) return [];
  const best = runs.reduce((a, b) => (b.length > a.length ? b : a));
  return best.slice(0, 12);
}

/**
 * 从一段讲解里把"答案"抽出来（2026-11-27 答案前置）。
 *
 * 学生先要的是结论，然后才是过程。模型习惯把 `**答案：C**` 写在最后，
 * 于是 1500 字的正文里最后一句话才是答案。这里把答案行找出来，交给
 * 渲染层做一张答案卡，并把其余正文折叠。
 *
 * 保守规则：只认"答案：…"或独立的"## 答案"标题；`答案：____`（留空模式）
 * 不算，继续显示全文；答案超过 80 字视为叙述而不是结论，也不抽。
 */

export interface ExtractedAnswer {
  /** 答案本身（去掉 markdown 记号，最多 80 字） */
  answer: string;
  /** 去掉答案行之后的正文 */
  body: string;
}

const FENCE = /^\s*(```|~~~)/;
const ANSWER_HEADING = /^\s{0,3}#{1,4}\s*答案\s*$/;
const ANSWER_INLINE =
  /^\s{0,3}(?:#{1,4}\s*)?(?:\*\*|__)?\s*答案\s*[:：]\s*(?:\*\*|__)?\s*(.+?)\s*$/;
const BLANK_ANSWER = /^[_＿\s]+$/;

function plain(text: string): string {
  return String(text || "")
    .replace(/\*\*|__|`/g, "")
    .replace(/^\s+|\s+$/g, "");
}

function usable(candidate: string): boolean {
  return Boolean(candidate) && !BLANK_ANSWER.test(candidate) && candidate.length <= 80;
}

export function extractAnswer(markdown: string): ExtractedAnswer | null {
  const text = String(markdown || "");
  if (!text.trim()) return null;
  const lines = text.split(/\r?\n/);
  let inFence = false;

  const finish = (at: number, endExclusive: number, answer: string): ExtractedAnswer => {
    const body = [...lines.slice(0, at), ...lines.slice(endExclusive)]
      .join("\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
    return { answer, body };
  };

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    if (FENCE.test(line)) {
      inFence = !inFence;
      continue;
    }
    if (inFence) continue;

    if (ANSWER_HEADING.test(line)) {
      let j = i + 1;
      while (j < lines.length && !lines[j].trim()) j += 1;
      if (j >= lines.length) continue;
      const candidate = plain(lines[j]);
      if (!usable(candidate)) continue;
      return finish(i, j + 1, candidate);
    }

    const match = line.match(ANSWER_INLINE);
    if (!match) continue;
    const candidate = plain(match[1]);
    if (!usable(candidate)) continue;
    return finish(i, i + 1, candidate);
  }
  return null;
}

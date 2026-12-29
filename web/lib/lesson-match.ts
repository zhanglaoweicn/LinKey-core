/**
 * 题目 ↔ 已有视频课件的匹配（2026-11-26）。
 *
 * 课件 meta.question 存的是生成时的完整提示词（"请逐步讲解这道题：<题干>"），
 * 和画布里的题干不会逐字相同；用"去提示词前缀 + 去空白标点 + bigram Jaccard"
 * 判断是不是同一道题。阈值取 0.8：同一道题的两次转写通常 >0.9，不同题 <0.5。
 */

export interface LessonLike {
  turn_id: string;
  title?: string;
  question?: string;
}

const PREFIX = /^\s*(?:请|帮我|麻烦)[^\n：:]{0,80}[：:]\s*/;

export function normalizeQuestion(text: string): string {
  let t = String(text || "")
    .replace(PREFIX, "")
    .replace(/\s+/g, "")
    .replace(/[，。；：、（）()【】“”"'’？?！!·…—\-]/g, "")
    .replace(/[\\^${}]+/g, "");
  // 上下标写法不同（x² vs x^2）也能对上
  t = t.replace(/²/g, "2").replace(/³/g, "3").replace(/¹/g, "1");
  return t.toLowerCase();
}

function bigrams(text: string): Set<string> {
  if (text.length < 2) return new Set(text ? [text] : []);
  const out = new Set<string>();
  for (let i = 0; i < text.length - 1; i += 1) out.add(text.slice(i, i + 2));
  return out;
}


/** 只取题干：选项之前的正文。同一道题的选项描述常被转写成不同版本（图/文字），
 *  逐字比选项只会把相似度拉低；题干才是稳定指纹。 */
function questionStem(raw: string): string {
  const text = String(raw || "");
  const cut = text.search(/(?:\n|\s)A\s*[.、．)）]/);
  const stem = cut >= 0 ? text.slice(0, cut) : text;
  return stem;
}

export function questionSimilarity(a: string, b: string): number {
  // 题干太短（"求 x" 这种）时退回全文，避免短串误配
  const stemA = normalizeQuestion(questionStem(a));
  const stemB = normalizeQuestion(questionStem(b));
  const useStem = stemA.length >= 12 && stemB.length >= 12;
  const A = bigrams(useStem ? stemA : normalizeQuestion(a));
  const B = bigrams(useStem ? stemB : normalizeQuestion(b));
  if (!A.size || !B.size) return 0;
  let hit = 0;
  for (const gram of A) if (B.has(gram)) hit += 1;
  return hit / (A.size + B.size - hit);
}

/** 为每道题找最相近的课件（≥0.8 才算命中）；返回 problemKey → turn_id。 */
export function matchLessonsToProblems(
  problems: Array<{ key: string; text: string }>,
  lessons: LessonLike[],
  threshold = 0.8,
): Record<string, string> {
  const out: Record<string, string> = {};
  const pool = lessons.filter((lesson) => lesson.turn_id && lesson.question);
  for (const problem of problems) {
    let best: { turn: string; score: number } | null = null;
    for (const lesson of pool) {
      const score = questionSimilarity(problem.text, String(lesson.question));
      if (!best || score > best.score) best = { turn: lesson.turn_id, score };
    }
    if (best && best.score >= threshold) out[problem.key] = best.turn;
  }
  return out;
}

/** 单题匹配：给一道题的题干，返回最相近课件的 turn_id（≥0.8 才返回）。 */
export function findLessonForQuestion(
  text: string,
  lessons: LessonLike[],
  threshold = 0.8,
): string | null {
  if (!text || !lessons.length) return null;
  let best: { turn: string; score: number } | null = null;
  for (const lesson of lessons) {
    if (!lesson.turn_id || !lesson.question) continue;
    const score = questionSimilarity(text, lesson.question);
    if (!best || score > best.score) best = { turn: lesson.turn_id, score };
  }
  return best && best.score >= threshold ? best.turn : null;
}

/** 通用"找最像的一条"：给题干和候选，返回最相近的候选（≥threshold）。 */
export function bestTextMatch<T>(
  text: string,
  items: T[],
  textOf: (item: T) => string,
  threshold = 0.8,
): T | null {
  if (!text || !items.length) return null;
  let best: { item: T; score: number } | null = null;
  for (const item of items) {
    const candidate = textOf(item);
    if (!candidate) continue;
    const score = questionSimilarity(text, candidate);
    if (!best || score > best.score) best = { item, score };
  }
  return best && best.score >= threshold ? best.item : null;
}

/** 课件 meta.question 里常带着"请把这道题讲成…："这类生成指令；展示时去掉，
 *  只给学生看题目本身。 */
export function questionBody(text: string): string {
  const raw = String(text || "").trim();
  if (!raw) return "";
  const lines = raw.split(/\r?\n/);
  if (
    lines.length > 1 &&
    /[：:]\s*$/.test(lines[0]) &&
    /(请|讲|视频|微课|逐步|讲解)/.test(lines[0])
  ) {
    return lines.slice(1).join("\n").trim();
  }
  return raw;
}

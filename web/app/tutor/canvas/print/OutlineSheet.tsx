"use client";
/**
 * 组卷重排（2026-12-04）
 *
 * 原卷打印是「把照片贴在纸上」——排版完全跟着拍照角度走，一页就是一张图。
 * 这里换一条路：用读题结果**重新排一张卷子**——
 *
 *   一、选择题（每题 3 分）       ← 大题标题按 section 分组
 *   1. 下列各数中最小的是
 *      A. -2   B. 0   C. 2   D. 4
 *   ...
 *   三、解答题
 *   18. 先化简，再求值（12 分）
 *      （按分值留出答题区）
 *
 * 三个关键决定：
 *
 * 1. **分值决定答题区高度**：解答题 1 分 ≈ 4.5mm 书写空间，最少 28mm；
 *    填空题固定 9mm；选择题/判断题不留（答案写在括号里）。
 * 2. **自己分页，不用 CSS 自动分页**：页码要「第 X 页 / 共 N 页」，而 Chrome
 *    至今不支持 `@page` 的 margin box，自动分页拿不到页码。所以先量每块高度，
 *    再按页可用高度贪心装箱——组长、页脚都在装箱里算，不会被挤到下一页。
 * 3. **两级渲染**：先在屏幕外按纸面宽度渲染一遍量高度，再按装箱结果渲染。
 *    量高度和成品同宽（190mm），高度可直接复用，不需要估字号。
 */

import { useLayoutEffect, useMemo, useRef, useState } from "react";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import type { HomeworkPaperProblem } from "@/lib/homework-api";

/** 1 CSS px = 1/96 inch = 25.4/96 mm */
const MM_PER_PX = 25.4 / 96;

/** A4 纵向；组卷一律纵向——重排后排的是内容，不再迁就拍照方向 */
const PAGE_W = 210;
const PAGE_H = 296; // 297 常因亚像素多出一张空白页
const PAD_X = 10;
const PAD_TOP = 9;
const PAD_BOTTOM = 7;
const HEAD_MM = 13; // 卷头 + 考生信息
const FOOT_MM = 7;
const CONTENT_W = PAGE_W - PAD_X * 2;
const CONTENT_H = PAGE_H - PAD_TOP - PAD_BOTTOM - HEAD_MM - FOOT_MM;

type Item = { idx: number; q: HomeworkPaperProblem };

type Group = {
  /** 大题标题（空串 = 未分组，不渲染标题行） */
  section: string;
  kind: string;
  /** 组内每题分值（全组一致时才有；否则 null） */
  perPoints: number | null;
  /** 组内分值合计（分值齐全时才有） */
  totalPoints: number | null;
  items: Item[];
};

type BlockMeta =
  | { key: string; type: "head"; group: Group }
  | { key: string; type: "q"; item: Item; group: Group };

type Block = BlockMeta & { h: number };

const QNO_RE = /^\s*(\d{1,2})\s*[.、．]\s*/;

function stemOf(problem: HomeworkPaperProblem): { no: string; body: string } {
  const raw = String(problem.text || "").trim();
  const m = QNO_RE.exec(raw);
  if (!m) return { no: "", body: raw };
  return { no: m[1], body: raw.slice(m[0].length).trim() };
}

function optionColumns(options: Record<string, string>): string {
  const keys = Object.keys(options);
  const longest = Math.max(0, ...keys.map((k) => String(options[k] || "").length));
  if (keys.length >= 2 && longest <= 10) return "repeat(4, minmax(0, 1fr))";
  if (longest <= 18) return "repeat(2, minmax(0, 1fr))";
  return "1fr";
}

/** 选项按字母排序：切题引擎返回的对象键顺序不保证是 A/B/C/D。 */
function sortedOptions(options: Record<string, string>): [string, string][] {
  return Object.entries(options).sort((a, b) => a[0].localeCompare(b[0]));
}

/** 答题区高度：选择/判断写在括号里，不留；其余按题型/分值给书写空间。 */
function answerMm(kind: string, points: number | null, hasOptions: boolean): number {
  if (hasOptions || kind === "choice" || kind === "judge") return 0;
  const base = kind === "blank" ? 9 : kind === "solve" ? 28 : 15;
  if (!points) return base;
  // 1 分 ≈ 4.5mm；上限 110mm，避免一道 60 分的压轴题把一页吃光
  return Math.min(110, Math.max(base, points * 4.5));
}

/** 题干里已经写了分值（「（12分）」）就不再在右侧重复标一次。 */
const INLINE_POINTS_RE = /[（(]\s*(?:本题|本小题)?\s*\d{1,3}(?:\.\d)?\s*分\s*[)）]/;

function buildGroups(problems: HomeworkPaperProblem[]): Group[] {
  const groups: Group[] = [];
  const index = new Map<string, number>();
  problems.forEach((q, idx) => {
    const name = String(q.section || "").trim();
    const key = name || "\u0000ungrouped";
    let pos = index.get(key);
    if (pos === undefined) {
      pos = groups.length;
      index.set(key, pos);
      groups.push({
        section: name,
        kind: String(q.section_kind || "").trim(),
        perPoints: null,
        totalPoints: null,
        items: [],
      });
    }
    groups[pos].items.push({ idx, q });
  });
  // 分值归纳：全组一致才说「每题 X 分」（解答题各题 10/12 分，说「每题」是错的），
  // 全部有分值就补一个合计。
  for (const g of groups) {
    const pts = g.items.map((it) => it.q.points).filter((v): v is number => typeof v === "number");
    if (pts.length && pts.length === g.items.length) {
      const allSame = pts.every((v) => v === pts[0]);
      g.perPoints = allSame ? pts[0] : null;
      g.totalPoints = allSame ? null : pts.reduce((a, b) => a + b, 0);
    }
  }
  return groups;
}

function QuestionCard({ item, group }: { item: Item; group: Group }) {
  const { no, body } = stemOf(item.q);
  const options = item.q.options || {};
  const hasOptions = Object.keys(options).length >= 2;
  const space = answerMm(group.kind, item.q.points ?? group.perPoints, hasOptions);
  const showPoints = item.q.points != null && !INLINE_POINTS_RE.test(body);
  return (
    <div className="lt-ol-q">
      <div className="flex gap-1">
        {no ? <span className="shrink-0 tabular-nums">{no}.</span> : null}
        <div className="min-w-0 flex-1 [&_.katex]:text-[1.04em]">
          <RichInlineMarkdown content={body} />
        </div>
        {showPoints ? (
          <span className="ml-2 shrink-0 text-[8.5pt] text-[#8a8070]">（{item.q.points} 分）</span>
        ) : null}
      </div>
      {hasOptions ? (
        <div
          className="mt-[1.2mm] grid gap-x-[4mm] gap-y-[0.8mm] pl-[6mm]"
          style={{ gridTemplateColumns: optionColumns(options) }}
        >
          {sortedOptions(options).map(([k, v]) => (
            <div key={k} className="flex gap-1">
              <span className="shrink-0">{k}.</span>
              <span className="min-w-0">
                <RichInlineMarkdown content={String(v)} />
              </span>
            </div>
          ))}
        </div>
      ) : null}
      {space > 0 ? (
        <div
          aria-hidden
          className="mt-[1mm] rounded-[1mm] border border-dashed border-[#ded7c8] print:border-[#e2dccd]"
          style={{ height: `${space}mm` }}
        />
      ) : null}
    </div>
  );
}

function GroupHead({ group }: { group: Group }) {
  return (
    <div className="lt-ol-head">
      <span className="font-semibold">{group.section}</span>
      {group.perPoints ? (
        <span className="ml-[2mm] text-[9pt] font-normal text-[#6b6153]">
          （每题 {group.perPoints} 分）
        </span>
      ) : group.totalPoints ? (
        <span className="ml-[2mm] text-[9pt] font-normal text-[#6b6153]">
          （共 {group.totalPoints} 分）
        </span>
      ) : null}
    </div>
  );
}

export default function OutlineSheet({
  problems,
  paperName,
}: {
  problems: HomeworkPaperProblem[];
  paperName: string;
}) {
  const measureRef = useRef<HTMLDivElement | null>(null);
  const [heights, setHeights] = useState<Record<string, number>>({});

  const groups = useMemo(() => buildGroups(problems), [problems]);

  // 块序固定：组标题 → 组内题目。测量与排版用同一份，key 稳定。
  const blocks = useMemo<BlockMeta[]>(() => {
    const out: BlockMeta[] = [];
    groups.forEach((group, gi) => {
      if (group.section) out.push({ key: `h${gi}`, type: "head", group });
      group.items.forEach((item) => {
        out.push({ key: `q${item.idx}`, type: "q", item, group });
      });
    });
    return out;
  }, [groups]);

  useLayoutEffect(() => {
    const root = measureRef.current;
    if (!root) return;
    const next: Record<string, number> = {};
    root.querySelectorAll<HTMLElement>("[data-bk]").forEach((el) => {
      const key = el.dataset.bk;
      if (!key) return;
      next[key] = el.getBoundingClientRect().height * MM_PER_PX;
    });
    // 量完必须立刻回写：useLayoutEffect 在浏览器绘制前跑，这一跳不会闪。
    // 换成 setTimeout/rAF 反而会先画出「所有题都在第 1 页」的中间态。
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setHeights(next);
  }, [blocks]);

  const pages = useMemo<Block[][] | null>(() => {
    if (!blocks.length) return [];
    if (blocks.some((b) => heights[b.key] == null)) return null;

    const filled: Block[] = blocks.map((b) => ({ ...b, h: heights[b.key] }));
    const out: Block[][] = [];
    let page: Block[] = [];
    let used = 0;

    const push = () => {
      if (page.length) out.push(page);
      page = [];
      used = 0;
    };

    for (let i = 0; i < filled.length; i += 1) {
      const b = filled[i];
      if (b.type === "head") {
        // 组标题不能孤立在页尾：连它后面第一道题一起算高度
        const nextQ = filled.slice(i + 1).find((x) => x.type === "q");
        const reserve = b.h + (nextQ ? nextQ.h : 0);
        if (page.length && used + reserve > CONTENT_H) {
          push();
        }
        page.push(b);
        used += b.h;
        continue;
      }
      // 单块比整页还高（大材料题）：独占一页，超出部分由 min-height 放宽承载
      if (b.h >= CONTENT_H) {
        if (page.length) push();
        page.push(b);
        used = CONTENT_H;
        continue;
      }
      if (used + b.h > CONTENT_H && page.length) {
        push();
      }
      page.push(b);
      used += b.h;
    }
    push();
    return out;
  }, [blocks, heights]);

  const total = pages?.length ?? 0;

  return (
    <>
      {/* 屏幕外量高度：与成品同宽，量到的高度可直接用 */}
      <div
        ref={measureRef}
        aria-hidden
        className="lt-ol-measure"
        style={{ width: `${CONTENT_W}mm` }}
      >
        {blocks.map((b) =>
          b.type === "head" ? (
            <div key={b.key} data-bk={b.key}>
              <GroupHead group={b.group} />
            </div>
          ) : (
            <div key={b.key} data-bk={b.key}>
              <QuestionCard item={b.item} group={b.group} />
            </div>
          ),
        )}
      </div>

      {pages === null ? (
        <div className="lt-print-toolbar mt-6 text-center text-[12px] text-[var(--lt-muted)]">
          正在按题型排版…
        </div>
      ) : null}

      {pages?.map((page, pi) => (
        <section
          key={pi}
          className="lt-ol-sheet mx-auto mb-4 flex flex-col bg-white print:mb-0"
          style={{
            width: `${PAGE_W}mm`,
            minHeight: `${PAGE_H}mm`,
            padding: `${PAD_TOP}mm ${PAD_X}mm ${PAD_BOTTOM}mm`,
            boxSizing: "border-box",
            breakAfter: pi === pages.length - 1 ? "auto" : "page",
          }}
        >
          <div
            className="flex shrink-0 items-baseline justify-between gap-3 border-b border-dashed border-[#d9d2c2] pb-[2mm] text-[9pt] leading-none text-[#5c5347]"
            style={{ height: `${HEAD_MM}mm`, boxSizing: "border-box" }}
          >
            <span className="truncate font-medium">
              {paperName || "练习卷"}
              {pi > 0 ? "（续）" : ""}
            </span>
            {pi === 0 ? (
              <span className="shrink-0 tracking-[0.08em] text-[#6b6153]">
                姓名 <span className="inline-block w-[16mm] border-b border-[#8d8474]" />
                班级 <span className="inline-block w-[12mm] border-b border-[#8d8474]" />
                得分 <span className="inline-block w-[12mm] border-b border-[#8d8474]" />
              </span>
            ) : null}
          </div>

          <div className="lt-ol-body flex-1">
            {page.map((b) =>
              b.type === "head" ? (
                <GroupHead key={b.key} group={b.group} />
              ) : (
                <QuestionCard key={b.key} item={b.item} group={b.group} />
              ),
            )}
          </div>

          <div
            className="shrink-0 pt-[2mm] text-center text-[8.5pt] text-[#8a8070]"
            style={{ height: `${FOOT_MM}mm`, boxSizing: "border-box" }}
          >
            第 {pi + 1} 页 / 共 {total} 页
          </div>
        </section>
      ))}
    </>
  );
}

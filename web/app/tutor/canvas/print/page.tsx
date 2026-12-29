"use client";
/**
 * LinKey · 原卷打印（2026-12-04）
 *
 * 「清空重做 / AI 清理」把整页手写抹掉后，这里把干净卷按 A4 排成纸面：
 * 一页一张、强制分页、工具栏不上纸，Ctrl+P 直接出纸给孩子重做。
 *
 * 取图优先级（与画布、试卷集一致）：
 *   blank_cloud（Seedream AI 清理）→ blank（本地 TELEA）→ image（原卷）
 * 没有清理稿的页会在页头标黄提醒——那页还带着手写，打出来不能当空白卷用。
 *
 * 为什么单独一个路由而不是给画布加 @media print：画布是缩放/拖拽的画布层，
 * 笔迹、题框、工具条全在里面，打印样式一旦失手就会把 UI 打上纸。这里只放
 * 一张张静态图，几何关系简单，出错面小。
 */

import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AlertTriangle, ArrowLeft, Info, Loader2, Printer } from "lucide-react";
import {
  fetchHomeworkSession,
  type HomeworkPaperProblem,
  type HomeworkSessionPage,
} from "@/lib/homework-api";
import OutlineSheet from "./OutlineSheet";

type Source = "clean" | "original";
type Orient = "auto" | "portrait" | "landscape";
/**
 * exam  = 试卷纸面（卷头 + 页码，图贴满可打印区）
 * plain = 原图居中，一寸不加
 * outline = 组卷重排：按大题分组、按分值留答题区，用读题文本重排一张卷子
 */
type Variant = "exam" | "plain" | "outline";

type Sheet = {
  n: number;
  url: string;
  kind: "ai" | "local" | "original";
};

const KIND_LABEL: Record<Sheet["kind"], string> = {
  ai: "AI 清理稿",
  local: "本地清理稿",
  original: "原卷（未清理）",
};

/** 逐页挑图：清理稿优先，缺了才退回原卷。 */
function pickSheet(page: HomeworkSessionPage, source: Source): Sheet | null {
  const n = Number(page.n) || 0;
  if (source === "original") {
    return page.image ? { n, url: page.image, kind: "original" } : null;
  }
  if (page.blank_cloud) return { n, url: page.blank_cloud, kind: "ai" };
  if (page.blank) return { n, url: page.blank, kind: "local" };
  return page.image ? { n, url: page.image, kind: "original" } : null;
}

function PrintView() {
  const params = useSearchParams();
  const sid = params.get("sid") || "";
  const pageParam = Number(params.get("page") || 0) || 0;

  const [pages, setPages] = useState<HomeworkSessionPage[]>([]);
  const [problems, setProblems] = useState<HomeworkPaperProblem[]>([]);
  const [paperName, setPaperName] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [source, setSource] = useState<Source>("clean");
  const [orient, setOrient] = useState<Orient>("auto");
  const [variant, setVariant] = useState<Variant>("exam");
  const [single, setSingle] = useState(pageParam > 0);
  const [ratios, setRatios] = useState<Record<number, number>>({});

  useEffect(() => {
    if (!sid) {
      setError("缺少会话信息，请从画布点「打印」进入。");
      setLoading(false);
      return;
    }
    let alive = true;
    (async () => {
      try {
        const res = await fetchHomeworkSession(sid);
        if (!alive) return;
        if (!res.ok) {
          setError(res.error || "读取试卷失败，请回画布重试。");
          return;
        }
        setPages(res.pages ?? []);
        setProblems(res.problems ?? []);
        setPaperName(res.name || "");
      } catch {
        if (alive) setError("读取试卷失败，请回画布重试；一直失败就重启一下 LinKey。");
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [sid]);

  const allSheets = useMemo(
    () => pages.map((p) => pickSheet(p, source)).filter((s): s is Sheet => !!s),
    [pages, source],
  );

  const sheets = useMemo(
    () => (single && pageParam ? allSheets.filter((s) => s.n === pageParam) : allSheets),
    [allSheets, single, pageParam],
  );

  // 「自动」按第一页的实际宽高比决定纸张方向：试卷多为横向拍摄/对开页，
  // 竖版 A4 会把图压成一条窄带，浪费大半张纸。
  const effectiveOrient: Exclude<Orient, "auto"> = useMemo(() => {
    if (orient !== "auto") return orient;
    const first = sheets[0];
    const ratio = first ? ratios[first.n] : 0;
    return ratio > 1.05 ? "landscape" : "portrait";
  }, [orient, ratios, sheets]);

  // 试卷版式要放卷头/页脚，把页边距收紧 2mm 换回内容高度，净损失只有约 3%
  const printMarginMm = variant === "exam" ? 4 : 6;
  // 可用高度留 3mm 余量（各边）：等于页面可用高度时常在打印里多出一张空白页。
  const availH = (effectiveOrient === "landscape" ? 210 : 297) - printMarginMm * 2 - 6;
  const sheetStyle = { height: `${availH}mm` };

  const dirtyPages = sheets.filter((s) => s.kind === "original").map((s) => s.n);
  const segBtn = (active: boolean) => `lt-btn lt-btn-sm ${active ? "lt-btn-primary" : "lt-btn-soft"}`;

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--lt-muted)]">
        <Loader2 size={16} className="animate-spin" /> 正在准备打印稿…
      </div>
    );
  }

  if (error) {
    return (
      <div className="lt-page lt-page-narrow items-center justify-center">
        <div className="lt-empty w-full max-w-[520px]">
          <div className="text-[14px] font-semibold">打印稿没有准备好</div>
          <p className="max-w-[42ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">{error}</p>
          <Link
            href={sid ? `/tutor/canvas?sid=${encodeURIComponent(sid)}` : "/tutor/canvas"}
            className="lt-btn lt-btn-primary lt-btn-sm mt-1"
          >
            回画布
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="lt-page lt-print-page lt-scroll">
      {/* @page 只能整页生效，按当前方向注入；工具栏不打印（.lt-print-toolbar）。
          组卷重排是纵向 A4、内容自己留边距（页高精确到 296mm），所以 margin:0。 */}
      <style
        dangerouslySetInnerHTML={{
          __html:
            variant === "outline"
              ? "@page{size:A4 portrait;margin:0}"
              : `@page{size:A4 ${effectiveOrient === "landscape" ? "landscape" : "portrait"};margin:${printMarginMm}mm}`,
        }}
      />

      <header className="lt-print-toolbar flex flex-wrap items-end justify-between gap-3">
        <div>
          <Link
            href={sid ? `/tutor/canvas?sid=${encodeURIComponent(sid)}` : "/tutor/canvas"}
            className="lt-link -ml-1 inline-flex items-center gap-1"
          >
            <ArrowLeft size={13} />
            回画布
          </Link>
          <h1 className="lt-h1 mt-1">{paperName || "原卷打印"}</h1>
          <p className="lt-sub">
            {variant === "outline" ? (
              <>
                {problems.length} 题 · 按题型分组。打印时选 A4 纵向，解答题已留出答题区，
                打印后可直接在纸面重做。
              </>
            ) : (
              <>
                {sheets.length} 页 · 一页一张、按 A4{" "}
                {effectiveOrient === "landscape" ? "横向" : "纵向"}排版；
                {variant === "exam" ? "带卷头与页码，" : ""}打印后可直接在纸面重做。
              </>
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {variant !== "outline" ? (
            <div className="flex items-center gap-1">
              <button type="button" onClick={() => setSource("clean")} className={segBtn(source === "clean")}>
                清理稿
              </button>
              <button type="button" onClick={() => setSource("original")} className={segBtn(source === "original")}>
                原卷
              </button>
            </div>
          ) : null}
          <div className="flex items-center gap-1">
            <button type="button" onClick={() => setVariant("exam")} className={segBtn(variant === "exam")}>
              试卷版式
            </button>
            <button type="button" onClick={() => setVariant("plain")} className={segBtn(variant === "plain")}>
              原图居中
            </button>
            <button
              type="button"
              onClick={() => setVariant("outline")}
              className={segBtn(variant === "outline")}
            >
              按题型重排
            </button>
          </div>
          {variant !== "outline" ? (
            <div className="flex items-center gap-1">
              <button type="button" onClick={() => setOrient("auto")} className={segBtn(orient === "auto")}>
                方向自动
              </button>
              <button type="button" onClick={() => setOrient("portrait")} className={segBtn(orient === "portrait")}>
                纵向
              </button>
              <button type="button" onClick={() => setOrient("landscape")} className={segBtn(orient === "landscape")}>
                横向
              </button>
            </div>
          ) : null}
          {pageParam > 0 && variant !== "outline" ? (
            <div className="flex items-center gap-1">
              <button type="button" onClick={() => setSingle(false)} className={segBtn(!single)}>
                全部页
              </button>
              <button type="button" onClick={() => setSingle(true)} className={segBtn(single)}>
                第 {pageParam} 页
              </button>
            </div>
          ) : null}
          <button type="button" onClick={() => window.print()} className="lt-btn lt-btn-primary">
            <Printer size={14} strokeWidth={2} />
            打印
          </button>
        </div>
      </header>

      {variant !== "outline" && dirtyPages.length ? (
        <div className="lt-print-toolbar mt-3 flex items-start gap-2 rounded-xl border border-amber-300/60 bg-amber-50 px-3 py-2 text-[12px] leading-relaxed text-amber-900">
          <AlertTriangle size={14} className="mt-[2px] shrink-0" />
          <span>
            第 {dirtyPages.join("、")} 页还没有清理稿，将按<strong>原卷</strong>打印（纸上仍有手写）。
            回画布点「清空重做」生成干净卷后再来打印。
          </span>
        </div>
      ) : null}

      {variant === "outline" ? (
        problems.length ? (
          <>
            <div className="lt-print-toolbar mt-3 flex items-start gap-2 rounded-xl border border-teal-300/60 bg-teal-50 px-3 py-2 text-[12px] leading-relaxed text-teal-900">
              <Info size={14} className="mt-[2px] shrink-0" />
              <span>
                重排用的是读题结果（{problems.length} 题）。读题不全时这一版会缺题，
                请回画布补齐或重新读题；要保留原卷版式请切「试卷版式」。
              </span>
            </div>
            <div className="mt-4 print:mt-0">
              <OutlineSheet problems={problems} paperName={paperName} />
            </div>
          </>
        ) : (
          <div className="lt-empty mt-6">
            <div className="text-[14px] font-semibold">没有可重排的题目</div>
            <p className="max-w-[44ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">
              这份试卷还没有读题结果（只有原卷图）。回画布重新读题后再来；或者切回
              「试卷版式」直接打原卷。
            </p>
          </div>
        )
      ) : null}

      {variant !== "outline" && sheets.length === 0 ? (
        <div className="lt-empty mt-6">
          <div className="text-[14px] font-semibold">没有可打印的页</div>
          <p className="text-[12px] text-[var(--lt-muted)]">这份试卷还没读题，或页面图已丢失。</p>
        </div>
      ) : null}

      {/* 纸面：每页一块，固定高度 = A4 可用区，强制分页。
          variant=exam 时按试卷纸排版：卷头（卷名 / 姓名班级得分）+ 页脚页码，
          图片占满剩余高度——空白落在页眉页脚上，而不是图周围一圈白。 */}
      {variant !== "outline" ? (
      <div className="mx-auto mt-4 w-full max-w-[900px] print:mt-0 print:max-w-none">
        {sheets.map((sheet, i) => {
          // 页码按整卷算：只打第 2 页时也该是「第 2 页 / 共 3 页」
          const pageNo = allSheets.findIndex((s) => s.n === sheet.n) + 1 || i + 1;
          const pageCount = allSheets.length || sheets.length;
          return (
          <section
            key={sheet.n}
            className="lt-print-sheet mb-4 flex flex-col rounded-xl border border-[var(--lt-line)] bg-white print:mb-0 print:border-0 print:rounded-none"
            style={{
              ...sheetStyle,
              breakAfter: i === sheets.length - 1 ? "auto" : "page",
              breakInside: "avoid",
            }}
          >
            {variant === "exam" ? (
              <div className="flex shrink-0 items-baseline justify-between gap-3 border-b border-dashed border-[#d9d2c2] pb-[3mm] text-[12px] leading-none text-[#5c5347] print:pb-[2mm]">
                <span className="truncate font-medium">
                  {paperName || "原卷重做"}
                  {pageNo > 1 ? "（续）" : ""}
                </span>
                {pageNo === 1 ? (
                  <span className="shrink-0 tracking-[0.08em] text-[#6b6153]">
                    姓名 <span className="inline-block w-[16mm] border-b border-[#8d8474]" />
                    班级 <span className="inline-block w-[12mm] border-b border-[#8d8474]" />
                    得分 <span className="inline-block w-[12mm] border-b border-[#8d8474]" />
                  </span>
                ) : null}
              </div>
            ) : null}
            <div className="flex min-h-0 flex-1 items-center justify-center py-[2mm]">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={sheet.url}
                alt={`第 ${sheet.n} 页（${KIND_LABEL[sheet.kind]}）`}
                className="block max-h-full max-w-full object-contain"
                style={{ maxHeight: "100%" }}
                onLoad={(e) => {
                  const im = e.currentTarget;
                  const ratio = im.naturalWidth / Math.max(1, im.naturalHeight);
                  setRatios((prev) => (prev[sheet.n] ? prev : { ...prev, [sheet.n]: ratio }));
                }}
              />
            </div>
            {variant === "exam" ? (
              <div className="shrink-0 pt-[2mm] text-center text-[11px] text-[#8a8070]">
                第 {pageNo} 页 / 共 {pageCount} 页
              </div>
            ) : null}
          </section>
          );
        })}
      </div>
      ) : null}

      <p className="lt-print-toolbar mt-4 text-center text-[11px] text-[var(--lt-muted)]">
        {variant === "outline"
          ? "组卷是按读题文本重排的：题干以读题结果为准，公式/图形可能缺漏，打印前请对照原卷核一遍。"
          : "AI 清理稿是生成式重画，打印前请核对题号是否连续、题干是否完整。"}
      </p>
    </div>
  );
}

export default function CanvasPrintPage() {
  return (
    <Suspense
      fallback={
        <div className="flex h-full items-center justify-center">
          <Loader2 size={16} className="animate-spin" />
        </div>
      }
    >
      <PrintView />
    </Suspense>
  );
}

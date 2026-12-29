"use client";
/**
 * 题卡/列表里的「原题图」裁片（2026-12-05）。
 *
 * 读题文本会丢图表、装置、上下标和化学式；把原卷裁片放进详情里，
 * 学生不用来回对照原卷，讲题时也能看到同一张图。
 * 默认在题干疑似含图/表时展开，其余折叠；裁图失败就什么都不渲染。
 */

import { useEffect, useState } from "react";
import { ImageIcon } from "lucide-react";

import { cropProblemImage } from "@/lib/problem-crop";

const VISUAL_HINT_RE = /如图|如下图|上图|下表|表中|装置|示意图|电路图|结构图|流程图|表格/;

export default function ProblemCrop({
  image,
  bbox,
  figureBBox,
  text,
  maxSide = 900,
  expanded = false,
  exact = false,
}: {
  image?: string | null;
  bbox?: number[] | null;
  figureBBox?: number[] | null;
  text?: string | null;
  maxSide?: number;
  expanded?: boolean;
  exact?: boolean;
}) {
  const [url, setUrl] = useState("");
  const [open, setOpen] = useState(false);

  const bboxKey = bbox ? bbox.join(",") : "";
  const figureKey = figureBBox ? figureBBox.join(",") : "";

  useEffect(() => {
    let alive = true;
    setUrl("");
    if (!image || !bbox) return;
    setOpen(expanded || Boolean(figureBBox) || VISUAL_HINT_RE.test(text || ""));
    void cropProblemImage(image, bbox, maxSide, figureBBox, exact ? 0 : undefined).then((next) => {
      if (alive) setUrl(next);
    });
    return () => {
      alive = false;
    };
    // bbox 数组每次渲染都是新引用，用平铺后的字符串做依赖。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [image, bboxKey, figureKey, text, maxSide, expanded, exact]);

  if (!url) return null;
  return (
    <div className="mt-2">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="inline-flex items-center gap-1 rounded-full border border-[var(--lt-line)] bg-[var(--lt-surface)] px-2 py-1 text-[10.5px] text-[var(--lt-ink-2)] transition-colors hover:border-[rgba(225,91,56,0.35)] hover:text-[var(--lt-coral)]"
      >
        <ImageIcon size={11} />
        {open ? "收起原题图" : "看原题图（图表/公式）"}
      </button>
      {open ? (
        <img
          src={url}
          alt="原卷题目裁片"
          className="mt-2 max-h-64 w-full object-contain rounded-xl border border-[var(--lt-line-2)] bg-white"
        />
      ) : null}
    </div>
  );
}

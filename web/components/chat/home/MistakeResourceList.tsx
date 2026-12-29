"use client";

/**
 * MistakeResourceList — 资源面板里的「错题本」分节。
 *
 * 列出最近的拍题错题;点选即把题面预填进输入框(与错题本页/今日训练的
 * 讲解入口同一句式)。数据源与错题本页同层(listMistakes),零新后端。
 */

import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";

import { listMistakes, type MistakeEntry } from "@/lib/homework-api";

export function MistakeResourceList({
  onPick,
}: {
  onPick: (questionText: string) => void;
}) {
  const [mistakes, setMistakes] = useState<MistakeEntry[] | null>(null);

  useEffect(() => {
    let alive = true;
    listMistakes()
      .then((list) => {
        if (alive) setMistakes(list.slice(0, 8));
      })
      .catch(() => {
        if (alive) setMistakes([]);
      });
    return () => {
      alive = false;
    };
  }, []);

  if (mistakes === null) {
    return (
      <div className="flex items-center gap-2 px-3 py-3 text-[12px] text-[var(--muted-foreground)]">
        <Loader2 size={13} className="animate-spin" />
        加载错题…
      </div>
    );
  }

  if (!mistakes.length) {
    return (
      <div className="px-3 py-3 text-[12px] leading-relaxed text-[var(--muted-foreground)]">
        错题本还是空的——拍题并讲解后会自动收集错题。
      </div>
    );
  }

  return (
    <ul className="flex flex-col gap-1 px-2 pb-2">
      {mistakes.map((m) => (
        <li key={m.id}>
          <button
            type="button"
            onClick={() => onPick(m.question_text)}
            className="w-full rounded-lg px-2.5 py-2 text-left transition-colors hover:bg-[var(--muted)]/60"
          >
            <span className="flex items-center gap-1.5">
              {m.subject ? (
                <span className="rounded-full bg-[var(--primary)]/10 px-1.5 py-0.5 text-[10.5px] font-medium text-[var(--primary)]">
                  {m.subject}
                </span>
              ) : null}
              {m.structure_title ? (
                <span className="rounded-full bg-[var(--muted)] px-1.5 py-0.5 text-[10.5px] text-[var(--muted-foreground)]">
                  {m.structure_title}
                </span>
              ) : null}
            </span>
            <span className="mt-1 line-clamp-2 block text-[12px] leading-relaxed text-[var(--muted-foreground)]">
              {m.question_text}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

"use client";
/**
 * 全局错误边界（2026-11-17）：此前任一页渲染崩溃直接白屏，学生没有任何
 * 恢复手段。这里提供「重试 / 回首页」两个出口，并保留错误摘要供排查。
 */

import { useEffect } from "react";
import Link from "next/link";
import { Home, RotateCcw } from "lucide-react";

export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("[LinKey] page error:", error);
  }, [error]);

  return (
    <div className="flex h-dvh items-center justify-center bg-[var(--background)] px-6">
      <div className="w-full max-w-[420px] rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 text-center">
        <h1 className="text-[16px] font-semibold text-[var(--foreground)]">页面出了点问题</h1>
        <p className="mt-1.5 text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
          刚才的操作没有被保存。可以先重试；如果一直失败，回首页再进来。
        </p>
        {error?.digest ? (
          <p className="mt-2 text-[11px] text-[var(--muted-foreground)]/70">错误编号：{error.digest}</p>
        ) : null}
        <details className="mt-2 text-left">
          <summary className="cursor-pointer text-[11px] text-[var(--muted-foreground)]">技术信息</summary>
          <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap text-[10.5px] leading-relaxed text-[var(--muted-foreground)]">{error?.message}</pre>
        </details>
        <div className="mt-4 flex items-center justify-center gap-2">
          <button
            type="button"
            onClick={() => reset()}
            className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 py-2 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95"
          >
            <RotateCcw size={13} />
            重试
          </button>
          <Link
            href="/today"
            className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] px-4 py-2 text-[12.5px] text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
          >
            <Home size={13} />
            回首页
          </Link>
        </div>
      </div>
    </div>
  );
}

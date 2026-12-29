"use client";
/**
 * CheckinCard — 学习打卡卡（2026-11-16）。
 *
 * 三个视图共用同一份数据（checkins.json）：
 * - 今日页：可打卡（按钮 → 名言警句展示）
 * - 家长页：只读摘要（compact 模式：不渲染整月网格，只给最近 7 天点阵——
 *   家长不需要逐日日历，需要"最近坚持得怎么样"的一个快照）
 * 内置当月小网格，让"打卡"有日历感而不必侵入 760 行的日程日历组件。
 */

import { useEffect, useState } from "react";
import { Check, Flame, Loader2, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { fetchCheckinStatus, doCheckin, type CheckinStatus } from "@/lib/checkin-api";

function monthGrid(today: string): Array<{ day: number; key: string }> {
  const [y, m] = today.split("-").map(Number);
  const days = new Date(y, m, 0).getDate();
  return Array.from({ length: days }, (_, i) => {
    const d = i + 1;
    return { day: d, key: `${today.slice(0, 7)}-${String(d).padStart(2, "0")}` };
  });
}

/** 最近 7 天（含今天）的打卡点阵，compact 模式用。 */
function lastSeven(today: string): string[] {
  const [y, m, d] = today.split("-").map(Number);
  const base = new Date(y, m - 1, d);
  return Array.from({ length: 7 }, (_, i) => {
    const t = new Date(base);
    t.setDate(base.getDate() - (6 - i));
    return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
  });
}

export default function CheckinCard({
  readOnly = false,
  compact = false,
}: {
  readOnly?: boolean;
  /** 紧凑模式（家长端摘要用）：不渲染整月网格，只给最近 7 天点阵。 */
  compact?: boolean;
}) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<CheckinStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [quote, setQuote] = useState<string>("");

  useEffect(() => {
    let alive = true;
    fetchCheckinStatus()
      .then((s) => {
        if (alive) {
          setStatus(s);
          // 已打卡当天：警句常驻显示（同一天同一句）
          if (s.checked_today && s.today_quote) setQuote(s.today_quote);
        }
      })
      .catch(() => {})
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, []);

  const onCheckin = async () => {
    if (busy || !status || status.checked_today) return;
    setBusy(true);
    try {
      const res = await doCheckin();
      setStatus(res);
      setQuote(res.quote);
    } catch {
      /* 静默：网络抖动不打断 */
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center gap-2 rounded-xl border border-[var(--border)] p-4 text-[12px] text-[var(--muted-foreground)]">
        <Loader2 size={14} className="animate-spin" />
        {t("Loading…")}
      </div>
    );
  }

  const days = status ? monthGrid(status.today) : [];
  const marked = new Set((status?.month_days ?? []).map((d) => d.slice(-2)));
  const firstWeekday = status
    ? new Date(Number(status.today.slice(0, 4)), Number(status.today.slice(5, 7)) - 1, 1).getDay()
    : 0;
  const week = status ? lastSeven(status.today) : [];
  const allMarked = new Set(status?.recent_days ?? []);

  return (
    <div className="rounded-xl border border-[var(--border)] p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[var(--primary)]/12 text-[var(--primary)]">
            <Flame size={18} strokeWidth={1.9} />
          </span>
          <div>
            <div className="text-[14px] font-semibold text-[var(--foreground)]">
              {t("Check-in")}
              {status ? (
                <span className="ml-2 text-[12px] font-normal text-[var(--muted-foreground)]">
                  {t("{{n}}-day streak", { n: status.streak })}
                </span>
              ) : null}
            </div>
            <div className="mt-0.5 text-[11.5px] text-[var(--muted-foreground)]">
              {t("This month {{n}} days", { n: status?.month_days.length ?? 0 })}
            </div>
          </div>
        </div>
        {!readOnly ? (
          status?.checked_today ? (
            // 已打卡 = 完成态，不是"可点但禁用"的主按钮——用成功样式的小徽标，
            // 避免学生误以为还需要点（2026-11-17）。
            <span className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-[var(--primary)]/12 px-3 py-2 text-[12.5px] font-medium text-[var(--primary)]">
              <Check size={14} strokeWidth={2.2} />
              {t("Checked in today")}
            </span>
          ) : (
            <button
              type="button"
              disabled={busy || !status}
              onClick={() => void onCheckin()}
              className="shrink-0 rounded-lg bg-[var(--primary)] px-3.5 py-2 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95 disabled:opacity-45"
            >
              {t("Check in now")}
            </button>
          )
        ) : null}
      </div>

      {quote ? (
        <div className="mt-3 flex items-start gap-2 rounded-lg bg-[var(--primary)]/8 p-3 text-[13px] leading-relaxed text-[var(--foreground)]">
          <Sparkles size={14} className="mt-0.5 shrink-0 text-[var(--primary)]" />
          {quote}
        </div>
      ) : null}

      {compact ? (
        <div className="mt-3 flex items-center gap-2">
          <span className="text-[11.5px] text-[var(--muted-foreground)]">{t("Last 7 days")}</span>
          <div className="flex items-center gap-1.5">
            {week.map((d) => (
              <span
                key={d}
                aria-label={d}
                className={`h-2.5 w-2.5 rounded-full ${
                  allMarked.has(d) ? "bg-[var(--primary)]" : "bg-[var(--border)]"
                }`}
              />
            ))}
          </div>
        </div>
      ) : (
        <div className="mt-3 grid grid-cols-7 gap-1">
          {Array.from({ length: firstWeekday }).map((_, i) => (
            <div key={`pad-${i}`} />
          ))}
          {days.map((d) => {
            const on = marked.has(d.key.slice(-2)) && d.key.startsWith(status!.today.slice(0, 7));
            const isToday = status && d.key === status.today;
            return (
              <div
                key={d.key}
                className={`flex h-6 items-center justify-center rounded-md text-[10.5px] ${
                  on
                    ? "bg-[var(--primary)]/20 font-medium text-[var(--primary)]"
                    : isToday
                      ? "border border-[var(--primary)]/50 text-[var(--muted-foreground)]"
                      : "text-[var(--muted-foreground)]/70"
                }`}
              >
                {d.day}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

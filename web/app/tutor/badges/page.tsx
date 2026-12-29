"use client";
/**
 * LinkTutor · 成长徽章册（2026-11-18）。
 * 只记录行为，不排名、不积分；按本地学习档案隔离。
 */

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Loader2, Medal, RefreshCw, Sparkles } from "lucide-react";
import { fetchBadges, type TutorBadge } from "@/lib/badge-api";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import { BadgeCard, BadgeGlyph, badgeMeta } from "@/components/tutor/TutorBadges";

const FAMILIES: Array<{ id: TutorBadge["family"]; title: string; hint: string }> = [
  { id: "habit", title: "习惯", hint: "把学习变成节奏，而不是冲刺。" },
  { id: "review", title: "回头看", hint: "错题不是收藏，是下一次的得分点。" },
  { id: "method", title: "方法", hint: "不是做得多，而是把方法用稳。" },
];

/** 读取结果连同"属于哪个档案"一起存：换档案时旧数据立刻失效，不再先闪一帧上一个孩子的徽章。 */
type BadgesLoad =
  | { kind: "loading" }
  | { kind: "error" }
  | {
      kind: "ready";
      badges: TutorBadge[];
      earnedCount: number;
      total: number;
      newIds: string[];
      metrics: Record<string, number>;
    };

const NO_BADGES: TutorBadge[] = [];
const NO_METRICS: Record<string, number> = {};
const NO_IDS: string[] = [];

export default function TutorBadgesPage() {
  const { activeProfile } = useTutorProfile();
  const [entry, setEntry] = useState<{ profileId: string; load: BadgesLoad } | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let alive = true;
    const profileId = activeProfile.id;
    fetchBadges()
      .then((res) => {
        if (!alive) return;
        setEntry({
          profileId,
          load: {
            kind: "ready",
            badges: res.badges,
            earnedCount: res.earned_count,
            total: res.total,
            newIds: res.new,
            metrics: res.metrics ?? {},
          },
        });
      })
      .catch(() => {
        // 读不到就明确说读不到；原来静默失败会渲染成"0/0 枚已解锁"，比报错更误导。
        if (!alive) return;
        setEntry({ profileId, load: { kind: "error" } });
      });
    return () => {
      alive = false;
    };
  }, [activeProfile.id, reloadKey]);

  const load: BadgesLoad =
    entry && entry.profileId === activeProfile.id ? entry.load : { kind: "loading" };
  const ready = load.kind === "ready" ? load : null;
  const badges = ready?.badges ?? NO_BADGES;
  const earnedCount = ready?.earnedCount ?? 0;
  const total = ready?.total ?? 0;
  const newIds = ready?.newIds ?? NO_IDS;
  const metrics = ready?.metrics ?? NO_METRICS;

  const nextBadge = useMemo(
    () =>
      badges
        .filter((b) => !b.earned)
        .sort((a, b) => b.current / Math.max(1, b.target) - a.current / Math.max(1, a.target))[0],
    [badges],
  );

  const grouped = useMemo(
    () =>
      FAMILIES.map((family) => ({
        ...family,
        items: badges.filter((b) => b.family === family.id),
      })).filter((family) => family.items.length > 0),
    [badges],
  );

  if (load.kind === "loading") {
    return (
      <div className="lt-page lt-page-narrow lt-scroll">
        <header>
          <p className="lt-eyebrow">成长记录</p>
          <h1 className="lt-h1 mt-1">{activeProfile.name}的徽章册</h1>
          <p className="lt-sub">先看看你已经做到的事。还想试一项？读读徽章下面的小提示，选一件今天能完成的。</p>
        </header>
        <div className="flex flex-1 items-center justify-center gap-2 py-24 text-[13px] text-[var(--lt-muted)]">
          <Loader2 size={16} className="animate-spin" /> 正在整理徽章…
        </div>
      </div>
    );
  }

  if (load.kind === "error") {
    return (
      <div className="lt-page lt-page-narrow lt-scroll items-center justify-center">
        <div className="lt-empty">
          <span className="lt-empty-icon"><Medal size={22} /></span>
          <div>徽章册读取失败</div>
          <p className="text-[12px] text-[var(--lt-muted)]">稍后再试一次；一直失败就重启一下 LinKey。</p>
          <button
            type="button"
            className="lt-btn lt-btn-primary lt-btn-sm mt-1"
            onClick={() => setReloadKey((k) => k + 1)}
          >
            <RefreshCw size={13} /> 重新读取
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="lt-page lt-page-narrow lt-scroll">
      <header>
        <Link href="/tutor" className="lt-link -ml-1 inline-flex items-center gap-1">
          <ArrowLeft size={13} />
          今日
        </Link>
        <p className="lt-eyebrow mt-2">成长记录</p>
        <h1 className="lt-h1 mt-1">{activeProfile.name}的徽章册</h1>
        <p className="lt-sub">先看看你已经做到的事。还想试一项？读读徽章下面的小提示，选一件今天能完成的。</p>
      </header>

      {newIds.length > 0 ? (
        <div className="flex items-center gap-2 rounded-2xl border border-[rgba(221,154,46,0.35)] bg-[rgba(221,154,46,0.08)] px-4 py-3 text-[12.5px] text-[#8a6a24]">
          <Sparkles size={15} />
          新解锁 {newIds.length} 枚徽章，去下面看看。
        </div>
      ) : null}

      <section className="lt-card p-5">
        <div className="flex flex-wrap items-center gap-4">
          <span className="grid h-14 w-14 place-items-center rounded-2xl bg-[rgba(225,91,56,0.1)] text-[var(--lt-coral)]">
            <Medal size={26} strokeWidth={1.8} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex items-baseline gap-2">
              <span className="lt-stat-num !text-[26px]">{earnedCount}</span>
              <span className="text-[12px] text-[var(--lt-muted)]">/ {total} 枚已解锁</span>
            </div>
            <div className="lt-progress mt-2 !h-2" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((earnedCount / Math.max(1, total)) * 100)} aria-label="徽章解锁进度">
              <i style={{ width: `${Math.round((earnedCount / Math.max(1, total)) * 100)}%` }} />
            </div>
            <p className="mt-2 text-[11px] text-[var(--lt-muted)]">
              {nextBadge
                ? `下一枚：${nextBadge.name}，还差 ${Math.max(0, nextBadge.target - nextBadge.current)} ${nextBadge.unit}`
                : "全部解锁了，保持节奏就好。"}
            </p>
          </div>
          {nextBadge ? (
            <div className="flex items-center gap-2">
              <BadgeGlyph badge={nextBadge} size={40} />
              <div className="text-[10.5px] text-[var(--lt-muted)]">{badgeMeta(nextBadge.id).family}</div>
            </div>
          ) : null}
        </div>
      </section>

      <section className="lt-card p-5">
        <div className="flex items-center gap-2 text-[11.5px] font-semibold text-[var(--lt-muted)]">
          <Sparkles size={13} className="text-[var(--lt-coral)]" /> 能力概览
        </div>
        <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            ["错题", metrics.collected ?? 0, "道"],
            ["已过关", metrics.resolved ?? 0, "道"],
            ["相似题练习", metrics.variant_total ?? 0, "道"],
            ["相似题答对", metrics.variant_correct ?? 0, "道"],
          ].map(([label, value, unit]) => (
            <div key={String(label)} className="rounded-xl bg-[var(--lt-surface-2)] px-3 py-2.5">
              <div className="text-[10.5px] text-[var(--lt-muted)]">{label}</div>
              <div className="mt-0.5 flex items-baseline gap-1">
                <span className="lt-stat-num !text-[20px]">{value}</span>
                <span className="text-[10.5px] text-[var(--lt-muted)]">{unit}</span>
              </div>
            </div>
          ))}
        </div>
        <p className="mt-2 text-[10.5px] text-[var(--lt-muted)]">
          只看自己的进步，不排名；相似题指“错一道练一类”的同知识点练习。
        </p>
      </section>

      {grouped.map((family) => (
        <section key={family.id}>
          <div className="lt-section-head">
            <h2 className="lt-section-title">{family.title}</h2>
            <span className="text-[10.5px] text-[var(--lt-muted)]">{family.hint}</span>
          </div>
          <div className="grid gap-2.5 sm:grid-cols-2">
            {family.items.map((badge) => (
              <BadgeCard key={badge.id} badge={badge} />
            ))}
          </div>
        </section>
      ))}

      <p className="pb-4 text-center text-[10.5px] text-[var(--lt-muted)]">
        徽章按本机学习档案记录；换档案会看到对应档案的徽章。
      </p>
    </div>
  );
}

"use client";
/**
 * 成长徽章视觉（2026-11-18）。
 *
 * 品牌一致：每一枚都是本应用的“钥匙”标志，用不同颜色与材质铸成——
 * 陶土、黄铜、银、金、青瓷、珐琅、赤铜、玫瑰金。同一枚钥匙，越走越“成器”。
 * 不做稀有度/积分；未解锁 = 素胚灰模 + 虚线环 + 小锁。
 */

import { useId } from "react";
import { Lock } from "lucide-react";
import type { TutorBadge } from "@/lib/badge-api";

type Material = {
  name: string;
  from: string;
  via: string;
  to: string;
  tintA: string;
  tintB: string;
  rim: string;
  accent: string;
};

const META: Record<string, { family: string; material: Material }> = {
  first_checkin: {
    family: "习惯",
    material: {
      name: "陶土",
      from: "#f2c493",
      via: "#dd9a5f",
      to: "#bd7440",
      tintA: "#fdf1e2",
      tintB: "#f6e2cb",
      rim: "#e3c3a1",
      accent: "#b9743f",
    },
  },
  streak_3: {
    family: "习惯",
    material: {
      name: "黄铜",
      from: "#f8dfa0",
      via: "#d9a845",
      to: "#a9761f",
      tintA: "#fdf3da",
      tintB: "#f6e4bb",
      rim: "#e3c58d",
      accent: "#a9761f",
    },
  },
  streak_7: {
    family: "习惯",
    material: {
      name: "银",
      from: "#fbfdff",
      via: "#cbd4dd",
      to: "#8d9aa7",
      tintA: "#f7f8fa",
      tintB: "#e9edf1",
      rim: "#cfd6dd",
      accent: "#6f7c89",
    },
  },
  month_10: {
    family: "习惯",
    material: {
      name: "金",
      from: "#ffeda8",
      via: "#e9b84b",
      to: "#b07a1c",
      tintA: "#fff5d9",
      tintB: "#f9e8bd",
      rim: "#e5c67f",
      accent: "#a9761f",
    },
  },
  first_mistake: {
    family: "复盘",
    material: {
      name: "青瓷",
      from: "#d8f0e6",
      via: "#93c9b9",
      to: "#4f9584",
      tintA: "#eaf6f1",
      tintB: "#dcefe8",
      rim: "#b6d8cd",
      accent: "#2f8a77",
    },
  },
  first_mastered: {
    family: "方法",
    material: {
      name: "珐琅",
      from: "#ffc0a8",
      via: "#ef7350",
      to: "#c94a2b",
      tintA: "#fff0e9",
      tintB: "#fbe0d5",
      rim: "#eec0ac",
      accent: "#c94a2b",
    },
  },
  mastered_3: {
    family: "方法",
    material: {
      name: "赤铜",
      from: "#f6b995",
      via: "#d07c51",
      to: "#9c4f2e",
      tintA: "#fdf0e7",
      tintB: "#f7e2d3",
      rim: "#e5bfa5",
      accent: "#a9552f",
    },
  },

  variant_first: {
    family: "方法",
    material: {
      name: "青瓷",
      from: "#d8f0e6",
      via: "#93c9b9",
      to: "#4f9584",
      tintA: "#eaf6f1",
      tintB: "#dcefe8",
      rim: "#b6d8cd",
      accent: "#2f8a77",
    },
  },
  variant_6: {
    family: "方法",
    material: {
      name: "金",
      from: "#ffeda8",
      via: "#e9b84b",
      to: "#b07a1c",
      tintA: "#fff5d9",
      tintB: "#f9e8bd",
      rim: "#e5c67f",
      accent: "#a9761f",
    },
  },
  master_streak_2: {
    family: "方法",
    material: {
      name: "玫瑰金",
      from: "#ffd8ca",
      via: "#e8a08b",
      to: "#b96f5e",
      tintA: "#fff1ec",
      tintB: "#fbe2da",
      rim: "#edc5b8",
      accent: "#b96f5e",
    },
  },
};

const LOCKED: Material = {
  name: "素胚",
  from: "#ddd7cb",
  via: "#b8b0a3",
  to: "#8f877a",
  tintA: "#f3efe7",
  tintB: "#e9e3d8",
  rim: "#d5cbbb",
  accent: "#8b8072",
};

/**
 * 钥匙轮廓与高光，从应用 logo 的 alpha 通道描出（24 网格）。
 * 一条主轮廓 + 两个内孔，靠 evenodd 挖空；高光保留 logo 的缎带扭转。
 */
const KEY_PATH =
  "M11.93 5.00L11.45 5.04L11.00 5.12L10.59 5.24L10.15 5.42L9.47 5.83L9.06 6.15L8.74 6.47L8.52 6.73L8.24 7.15L8.04 7.54L7.88 7.94L7.70 8.67L7.66 9.47L7.72 9.97L7.88 10.55L8.08 10.99L8.32 11.39L8.70 11.85L9.02 12.15L9.43 12.47L10.26 13.06L10.25 17.27L10.29 17.59L10.39 17.91L10.51 18.14L10.69 18.39L10.85 18.55L11.14 18.75L11.65 18.95L11.90 18.99L12.24 18.99L12.52 18.95L12.85 18.85L13.26 18.63L13.64 18.26L13.86 17.90L14.00 17.41L14.00 14.22L13.88 13.70L13.76 13.45L13.56 13.15L14.56 12.47L15.09 12.05L15.53 11.59L15.81 11.19L16.05 10.72L16.25 10.10L16.33 9.59L16.33 8.95L16.27 8.52L16.15 8.04L15.87 7.36L15.53 6.81L14.93 6.15L14.58 5.87L14.22 5.62L13.52 5.28L12.70 5.06ZM11.74 14.02L12.15 14.32L12.31 14.49L12.31 16.33L12.53 16.45L12.70 16.61L12.84 16.83L12.91 17.03L12.88 17.45L12.74 17.74L12.53 17.95L12.19 18.09L11.88 18.09L11.69 18.03L11.52 17.93L11.27 17.64L11.17 17.36L11.17 17.04L11.25 16.80L11.46 16.52L11.73 16.35ZM12.20 6.76L12.66 6.84L13.14 7.02L13.60 7.32L13.93 7.66L14.21 8.06L14.39 8.45L14.51 8.93L14.53 9.42L14.49 9.71L14.39 10.01L14.25 10.26L14.07 10.48L13.46 11.01L11.98 11.97L10.55 11.03L10.17 10.73L9.88 10.44L9.66 10.13L9.52 9.79L9.46 9.45L9.46 9.10L9.56 8.58L9.76 8.10L10.00 7.74L10.33 7.38L10.75 7.08L11.16 6.90L11.64 6.78Z";

const HILITE_PATH =
  "M12.32 14.51L12.32 16.33L12.55 16.45L12.69 16.59L12.82 16.77L12.91 16.98L12.93 17.31L12.86 17.54L12.72 17.78L12.56 17.94L12.65 17.96L12.70 18.03L12.79 18.48L12.95 18.78L13.18 18.67L13.42 18.49L13.64 18.24L13.82 17.96L13.98 17.47L13.98 16.49L13.82 16.02L13.44 15.46L13.00 15.02ZM15.51 6.80L15.58 7.22L15.58 7.72L15.50 8.22L15.26 8.91L14.86 9.60L14.61 9.90L13.76 10.79L13.16 11.24L12.02 11.96L13.08 12.67L13.32 12.87L13.55 13.14L14.79 12.29L15.43 11.69L15.87 11.06L16.17 10.35L16.29 9.81L16.33 9.35L16.27 8.58L16.15 8.08L15.97 7.60L15.79 7.23Z";

export function badgeMeta(id: string) {
  const entry = META[id];
  if (!entry) {
    return { family: "成长", color: LOCKED.accent, materialName: LOCKED.name };
  }
  return {
    family: entry.family,
    color: entry.material.accent,
    materialName: entry.material.name,
  };
}

export function BadgeGlyph({
  badge,
  size = 44,
}: {
  badge: TutorBadge;
  size?: number;
}) {
  const rawId = useId();
  const uid = rawId.replace(/[^a-zA-Z0-9_-]/g, "");
  const entry = META[badge.id];
  const mat = badge.earned && entry ? entry.material : LOCKED;

  return (
    <span
      className="relative inline-grid flex-none place-items-center"
      style={{ width: size, height: size }}
    >
      <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
        <defs>
          <radialGradient id={`tint-${uid}`} cx="34%" cy="26%" r="80%">
            <stop offset="0" stopColor={mat.tintA} />
            <stop offset="1" stopColor={mat.tintB} />
          </radialGradient>
          <linearGradient id={`mat-${uid}`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor={mat.from} />
            <stop offset="0.55" stopColor={mat.via} />
            <stop offset="1" stopColor={mat.to} />
          </linearGradient>
          <linearGradient id={`hi-${uid}`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#ffffff" stopOpacity="0.8" />
            <stop offset="0.55" stopColor="#ffffff" stopOpacity="0.2" />
            <stop offset="1" stopColor="#ffffff" stopOpacity="0.46" />
          </linearGradient>
          {/* 高光只落在钥匙实体上，不能糊住锁孔 */}
          <clipPath id={`clip-${uid}`}>
            <path d={KEY_PATH} clipRule="evenodd" />
          </clipPath>
        </defs>

        {/* 章体：浅珐琅底 + 金属边 */}
        <circle
          cx="12"
          cy="12"
          r="10.2"
          fill={`url(#tint-${uid})`}
          stroke={mat.rim}
          strokeWidth="1.1"
          strokeDasharray={badge.earned ? undefined : "2.6 2.6"}
        />
        <circle
          cx="12"
          cy="12"
          r="8.5"
          fill="none"
          stroke={mat.rim}
          strokeOpacity={badge.earned ? 0.55 : 0.28}
          strokeWidth="0.5"
        />

        {/* 同一枚钥匙，铸成不同材质 */}
        <g opacity={badge.earned ? 1 : 0.6}>
          <path
            d={KEY_PATH}
            fill={`url(#mat-${uid})`}
            fillRule="evenodd"
            stroke={mat.to}
            strokeOpacity="0.42"
            strokeWidth="0.26"
            strokeLinejoin="round"
          />
          <path
            d={HILITE_PATH}
            fill={`url(#hi-${uid})`}
            fillRule="evenodd"
            clipPath={`url(#clip-${uid})`}
            opacity={badge.earned ? 1 : 0.55}
          />
        </g>
      </svg>
      {!badge.earned ? (
        <Lock
          size={Math.max(9, Math.round(size * 0.27))}
          className="absolute -bottom-0.5 -right-0.5 rounded-full bg-[var(--lt-surface)] p-[1px] text-[var(--lt-muted)]"
        />
      ) : null}
    </span>
  );
}

export function BadgeCard({ badge }: { badge: TutorBadge }) {
  const meta = badgeMeta(badge.id);
  const remaining = Math.max(0, badge.target - badge.current);
  const pct = Math.min(100, Math.round((badge.current / Math.max(1, badge.target)) * 100));
  return (
    <div
      className={`rounded-2xl border p-3.5 ${
        badge.earned ? "" : "border-dashed"
      }`}
      style={
        badge.earned
          ? { borderColor: `${meta.color}40`, background: `${meta.color}08` }
          : { borderColor: "var(--lt-line)" }
      }
    >
      <div className="flex items-start gap-3">
        <BadgeGlyph badge={badge} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <span className="truncate text-[13px] font-semibold">{badge.name}</span>
            <span className="lt-chip" data-tone={badge.earned ? "neutral" : "neutral"}>
              {meta.family}
            </span>
          </div>
          <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-[var(--lt-muted)]">
            {badge.description}
          </p>
        </div>
      </div>
      <div className="mt-2.5">
        {badge.earned ? (
          <div className="flex items-center justify-between text-[10.5px]" style={{ color: meta.color }}>
            <span>已解锁 · {meta.materialName}</span>
            {badge.earned_at ? (
              <span className="opacity-75">
                {new Date(badge.earned_at * 1000).toLocaleDateString()}
              </span>
            ) : null}
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between text-[10.5px] text-[var(--lt-muted)]">
              <span>还差 {remaining} {badge.unit}</span>
              <span>{badge.current} / {badge.target}</span>
            </div>
            <div className="lt-progress mt-1.5 !h-1.5" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label={`${badge.name} 进度`}>
              <i style={{ width: `${pct}%` }} />
            </div>
          </>
        )}
      </div>
    </div>
  );
}

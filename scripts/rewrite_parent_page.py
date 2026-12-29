"""重写 app/parent/page.tsx 为纯家长中心（门禁移 /lock 后的清理）。

跑法（web/ 目录下）：python ../scripts/rewrite_parent_page.py —— 实际放在 scripts/。
"""
import os

CONTENT = '''"use client";
/**
 * /parent — 家长中心（2026-11-16，LinkDesk 家长端逻辑复用）。
 *
 * 门禁与首启 Setup 在 /lock 双门页（应用启动即区分家长/学生入口）：
 *   /lock → 家长门（首启 Setup 或 PIN 验证）→ 本页家长中心。
 * 本页只承载已解锁的家长中心；未解锁（无 role/未过 PIN）一律回 /lock——
 * 保证孩子与家长的切换每次都过门，学生无法停留在家长中心。
 *
 * 数据全部来自孩子本机学习记录（不出设备）。PIN 是 UX 级门禁
 * （防孩子误入），真正的安全边界是内核 auth（二期）。
 */

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowLeft, Loader2, Lock } from "lucide-react";
import { useTranslation } from "react-i18next";
import CheckinCard from "@/components/checkin/CheckinCard";
import { listMistakeSummary, listMistakes, type MistakeEntry } from "@/lib/homework-api";
import { apiUrl } from "@/lib/api";

interface ParentProfile {
  ok: boolean;
  has_pin: boolean;
  grade_band: string;
  limits?: Record<string, unknown>;
}

const BANDS = ["primary_low", "primary_high", "junior", "senior_high"] as const;

export default function ParentCenterPage() {
  const { t } = useTranslation();
  const router = useRouter();
  const [profile, setProfile] = useState<ParentProfile | null>(null);
  const [summary, setSummary] = useState<{ groups?: Array<{ structure_title?: string; count?: number }> } | null>(null);
  const [mistakes, setMistakes] = useState<MistakeEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [gate, setGate] = useState<"checking" | "locked" | "open">("checking");

  // 身份门：role=parent 且已过 PIN 才显示家长中心；否则回 /lock（家长门展开）
  useEffect(() => {
    const role = sessionStorage.getItem("linkey-role") || "";
    const unlockedNow = sessionStorage.getItem("linkey-parent-unlocked") === "1";
    if (role === "parent" && unlockedNow) {
      setGate("open");
    } else {
      setGate("locked");
      router.replace("/lock?mode=parent");
    }
  }, [router]);

  const loadCenter = useCallback(async () => {
    const [s, m] = await Promise.all([
      listMistakeSummary().catch(() => null),
      listMistakes().catch(() => []),
    ]);
    setSummary(s);
    setMistakes(m);
    setLoading(false);
  }, []);

  useEffect(() => {
    if (gate !== "open") return;
    void loadCenter();
  }, [gate, loadCenter]);

  const setBand = async (band: string) => {
    const res = await fetch(apiUrl("/api/parent/grade-band"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ band }),
    });
    const resJson = await res.json();
    if (resJson.ok) setProfile((p) => (p ? { ...p, grade_band: band } : p));
  };

  const weekNew = mistakes.filter((m) => (m.created_at ?? 0) >= Date.now() / 1000 - 7 * 86400).length;
  const due = mistakes.filter((m) => m.needs_review).length;
  const weak = [...(summary?.groups ?? [])]
    .filter((g) => (g.count ?? 0) > 0)
    .sort((a, b) => (b.count ?? 0) - (a.count ?? 0))
    .slice(0, 5);

  // 门禁未过 → /lock 重定向过渡帧
  if (gate !== "open") {
    return (
      <div className="flex h-full items-center justify-center bg-[#141312]">
        <Loader2 size={18} className="animate-spin text-[#8a857e]" />
      </div>
    );
  }

  const gradeBandLabel = profile?.grade_band ? t(`band.${profile.grade_band}`) : "";

  return (
    <div className="mx-auto flex h-full w-full max-w-[880px] flex-col gap-5 overflow-y-auto p-4 pb-16">
      <header className="flex items-center justify-between gap-3">
        <h1 className="text-[20px] font-semibold">{t("Parent view")}</h1>
        <div className="flex items-center gap-2">
          {gradeBandLabel ? (
            <span className="rounded-full bg-[var(--primary)]/10 px-2.5 py-1 text-[11.5px] text-[var(--primary)]">
              {gradeBandLabel}
            </span>
          ) : null}
          <button
            type="button"
            onClick={() => {
              // 返回孩子视图 = 退出家长中心：清身份与解锁标记，
              // 重新进入家长视图需要再过一次 PIN（孩子隔离）。
              sessionStorage.removeItem("linkey-role");
              sessionStorage.removeItem("linkey-parent-unlocked");
              router.push("/lock");
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 text-[12.5px] text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
          >
            <ArrowLeft size={14} />
            {t("Back to student view")}
          </button>
        </div>
      </header>

      {loading ? (
        <div className="flex items-center justify-center gap-2 rounded-xl border border-[var(--border)] p-8">
          <Loader2 size={16} className="animate-spin" />
        </div>
      ) : (
        <>
          <CheckinCard readOnly />

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-[var(--border)] p-4">
              <div className="text-[12px] text-[var(--muted-foreground)]">{t("Mistakes in notebook")}</div>
              <div className="mt-1.5 text-[22px] font-semibold">{mistakes.length}</div>
            </div>
            <div className="rounded-xl border border-[var(--border)] p-4">
              <div className="text-[12px] text-[var(--muted-foreground)]">{t("New mistakes this week")}</div>
              <div className="mt-1.5 text-[22px] font-semibold">{weekNew}</div>
            </div>
            <div className="rounded-xl border border-[var(--border)] p-4">
              <div className="text-[12px] text-[var(--muted-foreground)]">{t("Due for review")}</div>
              <div className="mt-1.5 text-[22px] font-semibold">{due}</div>
            </div>
          </div>

          {weak.length > 0 ? (
            <section className="rounded-xl border border-[var(--border)] p-4">
              <h2 className="mb-2 text-[14px] font-semibold">{t("Weak knowledge points")}</h2>
              <div className="flex flex-wrap gap-1.5">
                {weak.map((g, i) => (
                  <span
                    key={g.structure_title || i}
                    className="rounded-full bg-[var(--primary)]/10 px-2.5 py-1 text-[12px] text-[var(--primary)]"
                  >
                    {g.structure_title || t("Unclassified")} ×{g.count}
                  </span>
                ))}
              </div>
            </section>
          ) : null}

          {/* 设置区：学段 + PIN */}
          <section className="rounded-xl border border-[var(--border)] p-4">
            <h2 className="mb-3 text-[14px] font-semibold">{t("Settings")}</h2>
            <div className="mb-4">
              <div className="mb-2 text-[12.5px] text-[var(--muted-foreground)]">
                {t("Child's grade band (affects lesson tone and paper sorting)")}
              </div>
              <div className="grid grid-cols-4 gap-1.5">
                {BANDS.map((b) => (
                  <button
                    key={b}
                    type="button"
                    onClick={() => void setBand(b)}
                    className={`rounded-lg border px-2 py-2 text-[12.5px] transition-colors ${
                      profile?.grade_band === b
                        ? "border-[var(--primary)] bg-[var(--primary)]/10 text-[var(--primary)]"
                        : "border-[var(--border)] text-[var(--muted-foreground)] hover:border-[var(--primary)]/60"
                    }`}
                  >
                    {t(`band.${b}`)}
                  </button>
                ))}
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Lock size={13} className="text-[var(--muted-foreground)]" />
              <span className="text-[12.5px] text-[var(--muted-foreground)]">
                {t("Parent PIN is set. Changing it requires the old PIN (coming in the next update).")}
              </span>
            </div>
          </section>

          <p className="text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
            {t(
              "Tip: discuss open questions with your child instead of judging scores. The mistake notebook is for practising, not for ranking.",
            )}
          </p>
        </>
      )}
    </div>
  );
}
'''

out = os.path.join(os.path.dirname(__file__), '..', 'web', 'app', 'parent', 'page.tsx')
out = os.path.normpath(out)
with open(out, 'w', encoding='utf-8', newline='\n') as f:
    f.write(CONTENT)
print('parent page rewritten:', out)

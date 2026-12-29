"use client";
/**
 * /lock — 双门首屏（2026-11-16，LinkDesk /lock 三设计意图的简版移植）。
 *
 * 三条设计意图：
 *  ① 孩子主门零输入、整卡可点、不阻塞（不等网络）；
 *  ② 家长门视觉重量约为主门 1/3，PIN 只是 UX 级门禁；
 *  ③ 首启判定只能用 has_pin === false（verify 在未设置时拒绝，
 *     绝不能拿 verify 当"是否已初始化"的探测——审计修复行为）。
 *
 * 身份落 sessionStorage（linkey-role）：student / parent。
 * 按端口隔离——应用重启后回到本页，每次启动都重新区分入口。
 */

import { Suspense, useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { BookOpen, Loader2, Lock, ShieldCheck, User } from "lucide-react";
import { useTranslation } from "react-i18next";
import { apiUrl } from "@/lib/api";

const BANDS = ["primary_low", "primary_high", "junior", "senior_high"] as const;

function LockInner() {
  const { t } = useTranslation();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [profile, setProfile] = useState<{ has_pin: boolean; grade_band: string } | null>(null);
  const [parentOpen, setParentOpen] = useState(false); // 家长面板展开（PIN 输入/首启设置）
  const [pin, setPin] = useState("");
  const [pin1, setPin1] = useState("");
  const [pin2, setPin2] = useState("");
  const [band, setBand] = useState("junior");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // 本地后端没起来时不能假装“还没设置过 PIN”，否则会把人带进首启流程。
  const [profileError, setProfileError] = useState(false);

  // 依赖必须在被引用的 state 之后声明：`?mode=parent` 要在首帧就把家长门打开。
  useEffect(() => {
    if (searchParams.get("mode") === "parent") setParentOpen(true);
  }, [searchParams]);

  const loadProfile = useCallback(() => {
    setProfileError(false);
    fetch(apiUrl("/api/parent/profile"))
      .then((r) => r.json())
      .then((p) => setProfile({ has_pin: !!p.has_pin, grade_band: p.grade_band || "junior" }))
      .catch(() => {
        setProfile(null);
        setProfileError(true);
      });
  }, []);

  useEffect(() => {
    loadProfile();
  }, [loadProfile]);

  const enterStudent = () => {
    sessionStorage.setItem("linkey-role", "student");
    router.push("/tutor");
  };

  const enterParent = () => {
    sessionStorage.setItem("linkey-role", "parent");
    sessionStorage.setItem("linkey-parent-unlocked", "1");
    router.push("/tutor/parent");
  };

  const submitSetup = async () => {
    setBusy(true);
    setError("");
    if (pin1.length < 4) {
      setError(t("PIN must be 4-8 digits"));
      setBusy(false);
      return;
    }
    if (pin1 !== pin2) {
      setError(t("Two PIN entries do not match"));
      setBusy(false);
      return;
    }
    try {
      const pinRes = await postJSON("/api/parent/pin/set", { new_pin: pin1 });
      if (!pinRes.ok) {
        setError(String(pinRes.message || t("PIN must be 4-8 digits")));
        return;
      }
      await postJSON("/api/parent/grade-band", { band });
      enterParent();
    } catch {
      // fetch 失败/非 JSON 响应：不能把 busy 卡住，否则按钮一直转圈。
      setError(t("Cannot reach the local service. Check it, then retry this page."));
    } finally {
      setBusy(false);
    }
  };

  const submitVerify = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await postJSON("/api/parent/pin/verify", { pin });
      if (res.ok) {
        enterParent();
      } else {
        setError(t("Wrong PIN, try again"));
        setPin("");
      }
    } catch {
      setError(t("Cannot reach the local service. Check it, then retry this page."));
    } finally {
      setBusy(false);
    }
  };

  if (!profile) {
    return (
      <div className="lk-entry lk-service-wait flex h-full flex-col items-center justify-center gap-3 bg-[var(--background)] text-[var(--muted-foreground)]">
        {profileError ? (
          <>
            <p className="text-[13px] text-[var(--foreground)]">连不上本地服务，可能是 LinKey 还在启动。</p>
            <button
              type="button"
              onClick={loadProfile}
              className="rounded-lg border border-[var(--border)] px-3 py-1.5 text-[12.5px] hover:border-[var(--primary)]"
            >
              重试
            </button>
          </>
        ) : (
          <>
            <Loader2 size={20} className="animate-spin" />
            <span className="text-[12.5px]">…</span>
          </>
        )}
      </div>
    );
  }

  return (
    <div className="lk-entry lk-legacy-lock relative flex h-full flex-col items-center justify-center gap-6 overflow-y-auto bg-[var(--background)] px-6 py-10 text-[var(--foreground)]">
      <h1 className="text-[26px] font-semibold tracking-wide">LinKey</h1>

      {/* ── 孩子主门：整卡可点，零输入 ── */}
      <button
        type="button"
        onClick={enterStudent}
        data-testid="gate-student"
        className="group flex w-full max-w-[380px] flex-col items-center gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] px-8 py-7 transition-all hover:border-[var(--primary)] hover:bg-[var(--muted)] active:scale-[0.98]"
      >
        <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-[var(--primary)]/15 text-[var(--primary)]">
          <BookOpen size={26} strokeWidth={1.8} />
        </span>
        <span className="text-[17px] font-semibold">我要学习</span>
        <span className="text-[12px] text-[var(--muted-foreground)]">拍题 · 讲解 · 错题 · 训练</span>
      </button>

      {/* ── 家长门：视觉重量约为主门 1/3 ── */}
      <button
        type="button"
        onClick={() => setParentOpen((v) => !v)}
        data-testid="gate-parent"
        className="flex w-full max-w-[380px] items-center gap-3 rounded-xl border border-[var(--border)] bg-[var(--card)] px-5 py-3 text-left transition-colors hover:border-[var(--primary)]/60"
      >
        <Lock size={15} strokeWidth={1.8} className="shrink-0 text-[var(--muted-foreground)]" />
        <span className="flex-1 text-[13px] text-[var(--muted-foreground)]">家长视图</span>
        <span className="text-[11px] text-[var(--muted-foreground)]">{parentOpen ? "收起" : "PIN"}</span>
      </button>

      {parentOpen ? (
        <div className="w-full max-w-[380px] rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
          {!profile.has_pin ? (
            <>
              <div className="mb-3 flex items-center gap-2 text-[13px] font-medium">
                <ShieldCheck size={15} className="text-[var(--primary)]" />
                首次设置：家长 PIN 与孩子学段
              </div>
              <input
                type="password"
                inputMode="numeric"
                value={pin1}
                onChange={(e) => setPin1(e.target.value.replace(/\D/g, "").slice(0, 8))}
                placeholder="新 PIN（4-8 位数字）"
                className="mb-2 w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[14px] tracking-widest outline-none focus:border-[var(--primary)]"
              />
              <input
                type="password"
                inputMode="numeric"
                value={pin2}
                onChange={(e) => setPin2(e.target.value.replace(/\D/g, "").slice(0, 8))}
                placeholder="再输一遍 PIN"
                className="mb-3 w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[14px] tracking-widest outline-none focus:border-[var(--primary)]"
              />
              <div className="mb-2 text-[12px] text-[var(--muted-foreground)]">孩子学段</div>
              <div className="mb-3 grid grid-cols-2 gap-1.5">
                {BANDS.map((b) => (
                  <button
                    key={b}
                    type="button"
                    onClick={() => setBand(b)}
                    className={`rounded-lg border px-2 py-2 text-[12.5px] transition-colors ${
                      band === b
                        ? "border-[var(--primary)] bg-[var(--primary)]/10 text-[var(--primary)]"
                        : "border-[var(--border)] text-[var(--muted-foreground)] hover:border-[var(--primary)]/60"
                    }`}
                  >
                    {{ primary_low: "小学低年级", primary_high: "小学中高年级", junior: "初中", senior_high: "高中" }[b]}
                  </button>
                ))}
              </div>
              {error ? <div className="mb-2 text-[12px] text-red-400">{error}</div> : null}
              <button
                type="button"
                disabled={busy || pin1.length < 4}
                onClick={() => void submitSetup()}
                className="flex h-10 w-full items-center justify-center gap-2 rounded-lg bg-[var(--primary)] text-[13.5px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95 disabled:opacity-40"
              >
                {busy ? <Loader2 size={15} className="animate-spin" /> : <ShieldCheck size={15} />}
                保存并进入家长视图
              </button>
            </>
          ) : (
            <>
              <div className="mb-3 text-[13px] font-medium">输入家长 PIN</div>
              <input
                type="password"
                inputMode="numeric"
                value={pin}
                onChange={(e) => setPin(e.target.value.replace(/\D/g, "").slice(0, 8))}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && pin.length >= 4) void submitVerify();
                }}
                autoFocus
                className="mb-2 w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-center text-[16px] tracking-[0.5em] outline-none focus:border-[var(--primary)]"
              />
              {error ? <div className="mb-2 text-[12px] text-red-400">{error}</div> : null}
              <button
                type="button"
                disabled={busy || pin.length < 4}
                onClick={() => void submitVerify()}
                className="flex h-10 w-full items-center justify-center rounded-lg bg-[var(--primary)] text-[13.5px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95 disabled:opacity-40"
              >
                {busy ? <Loader2 size={15} className="animate-spin" /> : <ShieldCheck size={15} />}
                解锁家长视图
              </button>
            </>
          )}
        </div>
      ) : null}

      <div className="mt-4 max-w-[380px] text-center text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
        所有数据都保存在这台电脑上。PIN 只是防止孩子进入家长视图。
      </div>
    </div>
  );
}

export default function LockPage() {
  return (
    <Suspense
      fallback={
        <div className="flex h-full items-center justify-center bg-[var(--background)]">
          <Loader2 size={18} className="animate-spin text-[var(--muted-foreground)]" />
        </div>
      }
    >
      <LockInner />
    </Suspense>
  );
}

async function postJSON(path: string, body: unknown): Promise<Record<string, unknown>> {
  const res = await fetch(apiUrl(path), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return await res.json();
}

"use client";
/**
 * LinkTutor · 家长视图（2026-11-17，linktutor 分支）。
 * 真实链路：PIN 验证（/api/parent/pin/verify）→ /api/parent/overview →
 * 待确认的批改（POST /api/parent/mistake-verdict）。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, CheckCircle2, FileText, Loader2, Lock, Medal, MessageCircle, Plus, RefreshCw, ShieldCheck, UserRound, XCircle } from "lucide-react";
import { fetchBadges, type BadgePayload } from "@/lib/badge-api";
import {
  fetchVerificationRequests,
  resolveVerificationRequest,
  type VerificationRequestItem,
  type VerificationVerdict,
} from "@/lib/verification-api";
import { BadgeGlyph } from "@/components/tutor/TutorBadges";
import FamilyPreference from "@/components/tutor/FamilyPreference";
import ReadingQuestions from "@/components/tutor/ReadingQuestions";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import { PROFILE_COLORS } from "@/lib/tutor-subject";

import LearningRecovery from "./LearningRecovery";
import ReviewBatch from "./ReviewBatch";

interface PendingMistake {
  revision: string;
  correct_answer?: string;
  has_snapshot?: boolean;
  id: string;
  question_text: string;
  wrong_answer: string;
  options: Record<string, string>;
  mistake_analysis: string;
  subject: string;
  error_tags: string[];
}

interface Overview {
  review_owner: string;
  ok: boolean;
  checkin: { streak?: number };
  week: { minutes?: number; problems_done?: number };
  mistakes: { total_active: number; week_new: number; due: number; review_week_done: number };
  talk_points: Array<{ tag: string; label: string; count: number; advice: string }>;
  pending_grading: PendingMistake[];
}

const BAND_OPTIONS: Array<[string, string]> = [
  ["primary_low", "小学低年级"],
  ["primary_high", "小学中高年级"],
  ["junior", "初中"],
  ["senior_high", "高中"],
];

const EDITION_OPTIONS: Array<[string, string]> = [
  ["", "教材版本（未指定）"],
  ["renjiao", "人教版"],
  ["sujiao", "苏教版"],
  ["beishida", "北师大版"],
  ["hujiao", "沪教版"],
  ["waiyan", "外研版"],
  ["zhejiao", "浙教版"],
  ["tongbian", "统编版（部编版）"],
];

export default function TutorParentPage() {
  const router = useRouter();
  const { profiles, activeId, create, update, activate } = useTutorProfile();
  const [selectedChild, setSelectedChild] = useState(activeId);
  const [profileName, setProfileName] = useState("");
  const [profileBand, setProfileBand] = useState("junior");
  const [profileEdition, setProfileEdition] = useState("");
  const [profileBusy, setProfileBusy] = useState(false);
  const [editName, setEditName] = useState("");
  const [editBand, setEditBand] = useState("junior");
  const [editEdition, setEditEdition] = useState("");
  const [editColor, setEditColor] = useState("coral");
  const [editBusy, setEditBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [hasPin, setHasPin] = useState<boolean | null>(null);
  const [profileError, setProfileError] = useState("");
  const [profileReload, setProfileReload] = useState(0);
  const [loadError, setLoadError] = useState("");
  const loadSeqRef = useRef(0);
  const [unlocked, setUnlocked] = useState(false);
  const [pin, setPin] = useState("");
  const [pinError, setPinError] = useState("");
  const [verifying, setVerifying] = useState(false);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [verifyQueue, setVerifyQueue] = useState<VerificationRequestItem[]>([]);
  const [verifyLoaded, setVerifyLoaded] = useState(false);
  const [verifyPending, setVerifyPending] = useState(0);
  const [badges, setBadges] = useState<BadgePayload | null>(null);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [band, setBand] = useState("junior");
  const [limits, setLimits] = useState<Record<string, unknown>>({});
  const [pinOld, setPinOld] = useState("");
  const [pinNew, setPinNew] = useState("");
  const [pinMsg, setPinMsg] = useState("");
  const [limitMinutes, setLimitMinutes] = useState(30);

  const loadOverview = useCallback(async (childId?: string) => {
    const owner = childId || selectedChild || activeId;
    const seq = ++loadSeqRef.current;
    // 切换学习档案时先清空上一个孩子的数据，请求失败/竞态都不能串档显示。
    setOverview(null);
    setBadges(null);
    setVerifyQueue([]);
    setVerifyLoaded(false);
    setVerifyPending(0);
    setLoadError("");
    const readJson = (url: string) =>
      fetch(url)
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null);
    const [ov, lim, badgeData, verification] = await Promise.all([
      readJson(`/api/parent/overview?child_id=${encodeURIComponent(owner)}`),
      readJson("/api/parent/limits"),
      fetchBadges(owner).catch(() => null),
      fetchVerificationRequests(owner).catch(() => null),
    ]);
    if (seq !== loadSeqRef.current) return;
    if (ov?.ok) setOverview(ov);
    else setLoadError("家长数据读取失败，请检查本机服务后重试。");
    if (badgeData) setBadges(badgeData);
    if (verification?.ok) {
      setVerifyQueue(verification.items);
      setVerifyLoaded(true);
      setVerifyPending(verification.pending);
    }
    if (ov?.ok && !verification?.ok) setLoadError("待确认解法读取失败，请重试。");
    const selected = profiles.find((p) => p.id === owner);
    if (selected?.grade_band) setBand(selected.grade_band);
    if (lim?.limits) {
      setLimits(lim.limits);
      setLimitMinutes(Number(lim.limits.daily_minutes) || 30);
    }
  }, [activeId, profiles, selectedChild]);

  useEffect(() => {
    if (activeId) setSelectedChild(activeId);
  }, [activeId]);

  useEffect(() => {
    if (unlocked) void loadOverview(selectedChild);
  }, [loadOverview, selectedChild, unlocked]);

  useEffect(() => {
    const selected = profiles.find((p) => p.id === selectedChild);
    if (selected) {
      setEditName(selected.name);
      setEditBand(selected.grade_band);
      setEditEdition(selected.textbook_edition || "");
      setEditColor(selected.color || "coral");
    }
  }, [profiles, selectedChild]);

  useEffect(() => {
    let alive = true;
    let ok = false;
    fetch("/api/parent/profile")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((p) => {
        if (!alive) return;
        ok = true;
        setHasPin(Boolean(p?.has_pin));
        setProfileError("");
      })
      .catch(() => {
        if (!alive) return;
        setHasPin(null);
        setProfileError("家长门状态读取失败，本机服务可能还没就绪。");
      })
      .finally(() => {
        if (!alive) return;
        if (ok && sessionStorage.getItem("linkey-role") === "parent") {
          setUnlocked(true);
        }
        setLoading(false);
      });
    return () => { alive = false; };
  }, [profileReload]);

  const verify = useCallback(
    async (code: string) => {
      setVerifying(true);
      setPinError("");
      try {
        const r = await fetch("/api/parent/pin/verify", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pin: code }),
        });
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const res = await r.json();
        if (res?.ok) {
          sessionStorage.setItem("linkey-role", "parent");
          setUnlocked(true);
        } else {
          setPinError("PIN 不对，再试一次");
          setPin("");
        }
      } catch {
        setPinError("连不上本机服务，请稍后重试");
      } finally {
        setVerifying(false);
      }
    },
    [],
  );

  // PIN 允许 4–8 位，不能在第 4 位自动提交；用「解锁家长视图」按钮显式验证。

  const verdictVerification = async (id: string, value: VerificationVerdict) => {
    setBusy(id);
    try {
      const res = await resolveVerificationRequest(id, value, "", selectedChild);
      setMessage(
        res.ok
          ? value === "correct"
            ? "已确认解法正确"
            : value === "incorrect"
              ? "已标记解法有误，孩子可据此核对"
              : "已记为「我也看不懂」"
          : res.message || "保存失败",
      );
      await loadOverview(selectedChild);
    } catch {
      setMessage("保存失败，请检查本机服务后重试");
    } finally {
      setBusy("");
    }
  };

  const saveBand = async (next: string) => {
    try {
      const updated = await update(selectedChild, { grade_band: next });
      if (updated) {
        setBand(next);
        setMessage("学段已更新，讲解语气与试卷归类随之生效。");
      } else {
        setMessage("保存失败");
      }
    } catch {
      setMessage("保存失败，请检查本机服务后重试");
    }
  };

  const saveProfile = async () => {
    if (!selectedChild || !editName.trim() || editBusy) return;
    setEditBusy(true);
    try {
      const updated = await update(selectedChild, {
        name: editName.trim(),
        grade_band: editBand,
        textbook_edition: editEdition,
        color: editColor,
      });
      setMessage(updated ? "档案资料已更新" : "保存失败：档案名可能重复");
    } catch {
      setMessage("保存失败，请检查本机服务后重试");
    } finally {
      setEditBusy(false);
    }
  };

  const createChild = async () => {
    if (!profileName.trim() || profileBusy) return;
    setProfileBusy(true);
    try {
      const profile = await create(profileName.trim(), profileBand, profileEdition);
      if (profile) {
        setProfileName("");
        setSelectedChild(profile.id);
        setMessage(`已创建档案「${profile.name}」`);
      } else {
        setMessage("创建失败：档案名可能重复");
      }
    } catch {
      setMessage("创建失败，请检查本机服务后重试");
    } finally {
      setProfileBusy(false);
    }
  };

  const savePin = async () => {
    if (pinNew.length < 4) {
      setPinMsg("新 PIN 至少 4 位");
      return;
    }
    try {
      const r = await fetch("/api/parent/pin/set", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ new_pin: pinNew, old_pin: pinOld }),
      });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const res = await r.json();
      if (res?.ok) {
        setPinMsg("PIN 已更新");
        setPinOld("");
        setPinNew("");
      } else {
        setPinMsg(res?.message || "修改失败");
      }
    } catch {
      setPinMsg("修改失败，请检查本机服务后重试");
    }
  };

  const saveLimits = async () => {
    try {
      const r = await fetch("/api/parent/limits", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...limits, daily_minutes: limitMinutes }),
      });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const res = await r.json();
      setMessage(res?.ok ? "使用限额偏好已保存（当前版本尚未强制限制）" : res?.message || "保存失败");
    } catch {
      setMessage("保存失败，请检查本机服务后重试");
    }
  };

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--muted-foreground)]">
        <Loader2 size={16} className="animate-spin" /> 正在检查家长门…
      </div>
    );
  }

  if (profileError) {
    return (
      <div className="flex h-full items-center justify-center p-6">
        <div className="lt-card w-full max-w-[360px] p-5 text-center">
          <p className="text-[13px] font-semibold">家长门读取失败</p>
          <p className="mt-1 text-[12px] text-[var(--lt-muted)]">{profileError}</p>
          <button
            type="button"
            className="lt-btn lt-btn-primary lt-btn-sm mt-3"
            onClick={() => {
              setLoading(true);
              setProfileError("");
              setProfileReload((n) => n + 1);
            }}
          >
            重新读取
          </button>
        </div>
      </div>
    );
  }

  if (!unlocked) {
    return (
      <div className="flex h-full items-center justify-center p-6">
        <div className="lt-card w-[320px] p-5 text-center text-[var(--lt-ink)]">
          <span className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl bg-[rgba(225,91,56,0.12)] text-[var(--lt-coral)]">
            <Lock size={18} strokeWidth={1.9} />
          </span>
          <h2 className="mt-3 text-[15px] font-semibold">家长视图</h2>
          {hasPin === false ? (
            <>
              <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
                还没有设置家长 PIN，请先回入口页完成初始化。
              </p>
              <Link href="/tutor/lock" className="lt-btn lt-btn-primary lt-btn-sm mt-3">
                去设置 PIN
              </Link>
            </>
          ) : (
            <>
              <p className="mt-1 text-[11.5px] text-[var(--lt-muted)]">输入家长 PIN（4–8 位）</p>
              <div className="mt-3 flex justify-center gap-2" aria-hidden="true">
                {Array.from({ length: 8 }, (_, i) => (
                  <span key={i} className={`h-2.5 w-2.5 rounded-full border ${i < pin.length ? "border-[var(--lt-coral)] bg-[var(--lt-coral)]" : "border-[var(--lt-line)]"}`} />
                ))}
              </div>
              <div role="status" aria-live="polite" className="sr-only">
                {pin.length > 0 ? `已输入 ${pin.length} 位` : "尚未输入"}
              </div>
              <div className="mt-4 grid grid-cols-3 gap-1.5">
                {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((k) => (
                  <button key={k} type="button" onClick={() => setPin((p) => (p.length < 8 ? p + k : p))} aria-label={`输入 ${k}`} className="h-10 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] text-[15px] font-semibold text-[var(--lt-ink)] transition-colors hover:border-[rgba(225,91,56,0.4)] hover:bg-white">
                    {k}
                  </button>
                ))}
                <button type="button" onClick={() => setPin("")} className="h-10 rounded-xl border border-[var(--lt-line)] text-[11.5px] text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]">清空</button>
                <button type="button" onClick={() => setPin((p) => (p.length < 8 ? p + "0" : p))} aria-label="输入 0" className="h-10 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] text-[15px] font-semibold text-[var(--lt-ink)] transition-colors hover:border-[rgba(225,91,56,0.4)] hover:bg-white">0</button>
                <button type="button" onClick={() => setPin((p) => p.slice(0, -1))} aria-label="删除一位" className="h-10 rounded-xl border border-[var(--lt-line)] text-[13px] text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]">⌫</button>
              </div>
              <div className="mt-2 h-4 text-[11.5px] text-[#b23a2c]">{verifying ? "验证中…" : pinError}</div>
              <button
                type="button"
                disabled={pin.length < 4 || verifying}
                onClick={() => void verify(pin)}
                className="lt-btn lt-btn-primary mt-1 !h-9 w-full disabled:opacity-40"
              >
                {verifying ? <Loader2 size={14} className="animate-spin" /> : null}
                解锁家长视图
              </button>
              <button type="button" onClick={() => router.push("/tutor")} className="mt-2 text-[11.5px] text-[var(--lt-muted)] hover:text-[var(--lt-ink)]">
                返回孩子视图
              </button>
            </>
          )}
        </div>
      </div>
    );
  }

  const mk = overview?.mistakes;
  const selectedProfile = profiles.find((p) => p.id === selectedChild) || profiles[0];

  return (
    <div className="lt-page lt-page-narrow lt-scroll">
      <header className="sticky top-0 z-30 -mx-6 -mt-[22px] flex flex-wrap items-center gap-2 rounded-b-2xl border-b border-[rgba(122,100,70,0.10)] bg-[var(--lt-surface)] px-6 pb-2.5 pt-[22px] backdrop-blur-[6px]">
        <div className="min-w-0 flex-1">
          <p className="lt-eyebrow">家长视图</p>
          <h1 className="lt-h1 mt-1">本周学习概况</h1>
          <p className="lt-sub">先核对下方正在使用的档案和学段，再看本周报告。家里有多个孩子时，请分别建立档案。</p>
        </div>
        <span className="lt-chip lt-chip-lg" data-tone="teal">
          本机学习档案 <ShieldCheck size={11} />
        </span>
        <span className="flex-1" />
        <button
          type="button"
          onClick={async () => {
            const activated = selectedChild ? await activate(selectedChild) : null;
            if (!activated) {
              setMessage("切换档案失败，请检查本机服务后重试");
              return;
            }
            router.push("/tutor/report");
          }}
          className="lt-btn lt-btn-primary"
        >
          <FileText size={13} />
          查看本周报告
        </button>
        <button
          type="button"
          onClick={() => {
            // 退出家长视图即回到孩子身份；下次进家长页必须重新验 PIN
            sessionStorage.setItem("linkey-role", "student");
            setUnlocked(false);
            setPin("");
            router.push("/tutor");
          }}
          className="lt-btn lt-btn-soft"
        >
          <ArrowLeft size={14} />
          返回孩子视图
        </button>
      </header>

      {message ? (
        <div className="rounded-xl border border-[rgba(47,138,119,0.25)] bg-[rgba(47,138,119,0.07)] px-3.5 py-2.5 text-[12.5px]">{message}</div>
      ) : null}
      {loadError ? (
        <div className="rounded-xl border border-[rgba(225,91,56,0.25)] bg-[rgba(225,91,56,0.07)] px-3.5 py-2.5 text-[12.5px] text-[#8a3a2a]">
          {loadError}
          <button type="button" className="ml-2 underline" onClick={() => void loadOverview(selectedChild)}>重试</button>
        </div>
      ) : null}

      <section className="lt-card p-4">
        <h2 className="lt-section-title">
          <UserRound size={14} className="text-[var(--lt-teal)]" strokeWidth={1.9} />
          学习档案
        </h2>
        <div className="mt-3 flex flex-wrap gap-2">
          {profiles.map((p) => {
            const active = p.id === selectedChild;
            return (
              <button
                key={p.id}
                type="button"
                onClick={() => {
                  setSelectedChild(p.id);
                  // 家长正在看的这个孩子就是“当前孩子”：报告、返回孩子视图、
                  // 后续 API 都跟随它，不再停留在进入家长页前的 active。
                  void activate(p.id).then((profile) => {
                    if (!profile) setMessage("切换档案失败，请检查本机服务后重试");
                  });
                }}
                className={`inline-flex h-8 items-center gap-2 rounded-full border px-2.5 text-[12px] transition-colors ${
                  active
                    ? "border-[rgba(225,91,56,0.45)] bg-[rgba(225,91,56,0.08)] font-semibold text-[var(--lt-coral)]"
                    : "border-[var(--lt-line)] text-[var(--lt-muted)] hover:border-[rgba(225,91,56,0.35)]"
                }`}
              >
                <span
                  className="grid h-5 w-5 place-items-center rounded-full text-[10px] font-semibold text-white"
                  style={{ background: PROFILE_COLORS[p.color] || PROFILE_COLORS.coral }}
                >
                  {p.name.slice(0, 1)}
                </span>
                {p.name}
                <span className="text-xs">{BAND_OPTIONS.find(([value]) => value === p.grade_band)?.[1] || "学段待设置"}</span>
                {p.id === activeId ? <span className="text-xs">使用中</span> : null}
              </button>
            );
          })}
        </div>
        {activeId===selectedChild && <FamilyPreference key={"pref-"+activeId} parent/>}
        {selectedChild && <ReadingQuestions key={selectedChild} owner={selectedChild} name={selectedProfile?.name || "孩子"} />}
        <details className="lk-fold mt-3">
          <summary>修改名字和学段，或添加孩子</summary>
        <div className="mt-3 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-3">
          <div className="text-[11.5px] font-semibold text-[var(--lt-ink-2)]">
            编辑「{selectedProfile?.name || "当前档案"}」的资料
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <input
              value={editName}
              onChange={(e) => setEditName(e.target.value.slice(0, 12))}
              placeholder="档案名字"
              aria-label="档案名字"
              className="h-9 w-[160px] rounded-xl border border-[var(--lt-line)] bg-white px-3 text-[12.5px] outline-none focus:border-[var(--lt-coral)]"
            />
            <select
              value={editBand}
              onChange={(e) => setEditBand(e.target.value)}
              aria-label="学段"
              className="h-9 rounded-xl border border-[var(--lt-line)] bg-white px-2 text-[12.5px] outline-none focus:border-[var(--lt-coral)]"
            >
              {BAND_OPTIONS.map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
            <select
              value={editEdition}
              onChange={(e) => setEditEdition(e.target.value)}
              aria-label="教材版本"
              className="h-9 rounded-xl border border-[var(--lt-line)] bg-white px-2 text-[12.5px] outline-none focus:border-[var(--lt-coral)]"
            >
              {EDITION_OPTIONS.map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
            <span className="flex items-center gap-1.5">
              {Object.entries(PROFILE_COLORS).map(([color, hex]) => (
                <button
                  key={color}
                  type="button"
                  aria-label={`头像颜色 ${color}`}
                  onClick={() => setEditColor(color)}
                  className={`h-5 w-5 rounded-full transition-transform ${editColor === color ? "ring-2 ring-[var(--lt-ink)] ring-offset-1" : "hover:scale-110"}`}
                  style={{ background: hex }}
                />
              ))}
            </span>
            <button
              type="button"
              onClick={() => void saveProfile()}
              disabled={!editName.trim() || editBusy}
              className="lt-btn lt-btn-soft lt-btn-sm"
            >
              {editBusy ? <Loader2 size={12} className="animate-spin" /> : null}
              保存资料
            </button>
          </div>
          <p className="mt-1.5 text-[10px] text-[var(--lt-muted)]">
            名字和学段会影响讲解语气；颜色只是头像标识。
          </p>
        </div>

        <div className="mt-3 text-[11.5px] font-semibold text-[var(--lt-ink-2)]">新建档案</div>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <input
            value={profileName}
            onChange={(e) => setProfileName(e.target.value.slice(0, 12))}
            placeholder="新档案名字，例如 小明"
            aria-label="新档案名字"
            className="h-9 w-[180px] rounded-xl border border-[var(--lt-line)] bg-white px-3 text-[12.5px] outline-none focus:border-[var(--lt-coral)]"
          />
          <select
            value={profileBand}
            onChange={(e) => setProfileBand(e.target.value)}
            aria-label="学段"
            className="h-9 rounded-xl border border-[var(--lt-line)] bg-white px-2 text-[12.5px] outline-none focus:border-[var(--lt-coral)]"
          >
            {BAND_OPTIONS.map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
          <select
            value={profileEdition}
            onChange={(e) => setProfileEdition(e.target.value)}
            aria-label="教材版本"
            className="h-9 rounded-xl border border-[var(--lt-line)] bg-white px-2 text-[12.5px] outline-none focus:border-[var(--lt-coral)]"
          >
            {EDITION_OPTIONS.map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => void createChild()}
            disabled={!profileName.trim() || profileBusy}
            className="lt-btn lt-btn-primary lt-btn-sm"
          >
            {profileBusy ? <Loader2 size={12} className="animate-spin" /> : <Plus size={12} />}
            新建档案
          </button>
        </div>
        <p className="mt-2 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
          每个档案的打卡、错题和训练分开记录；只在本机，不需要登录。
        </p>
        </details>
      </section>
      {overview && verifyLoaded && <section className="lt-card p-4" aria-label="需要家长确认">
        <h2 className="lt-section-title">{overview.pending_grading.length || verifyPending ? "有空时，帮孩子看一看" : "暂时没有需要确认的题目"}</h2>
        <div className="mt-2 flex flex-wrap gap-3 text-sm">
          {overview.pending_grading.length > 0 && <a className="lt-link" href="#grading">检查批改 · {overview.pending_grading.length} 道 →</a>}
          {verifyPending > 0 && <a className="lt-link" href="#solutions">核对解法 · {verifyPending} 道 →</a>}
          {!overview.pending_grading.length && !verifyPending && <p>可以和孩子一起看本周报告，聊聊这周学会了什么。</p>}
        </div>
      </section>}

      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {([
          ["连续打卡天数", overview?.checkin?.streak ?? 0, "lt-tone-teal"],
          ["学习分钟", overview?.week?.minutes ?? 0, "lt-tone-indigo"],
          ["作业批改与错题复习（次）", overview?.week?.problems_done ?? 0, "lt-tone-amber"],
          ["新增错题", mk?.week_new ?? 0, "lt-tone-coral"],
        ] as Array<[string, number, string]>).map(([label, value, tone]) => (
          <div key={label} className={`lt-stat ${tone} !gap-1.5 !px-3.5 !py-3`}>
            <div className="lt-stat-num !text-[24px]">{value}</div>
            <div className="lt-stat-label">{label}</div>
          </div>
        ))}
      </div>

      <LearningRecovery />

      {badges ? (
        <section className="lt-card p-4">
          <div className="lt-section-head !mb-2">
            <h2 className="lt-section-title">
              <Medal size={14} className="text-[var(--lt-amber)]" strokeWidth={1.9} />
              成长徽章
            </h2>
            <span className="lt-chip" data-tone="amber">{badges.earned_count} / {badges.total}</span>
          </div>
          <div className="flex flex-wrap gap-2">
            {badges.badges.filter((b) => b.earned).map((b) => (
              <span key={b.id} className="inline-flex items-center gap-1.5 rounded-full bg-[var(--lt-surface-2)] py-1 pl-1 pr-2.5 text-[11px] text-[var(--lt-ink-2)]">
                <BadgeGlyph badge={b} size={22} />
                {b.name}
              </span>
            ))}
            {badges.earned_count === 0 ? (
              <span className="text-[11.5px] text-[var(--lt-muted)]">还没有徽章，先从一次打卡或一道错题开始。</span>
            ) : null}
          </div>
          <p className="mt-2 text-[10px] text-[var(--lt-muted)]">只记录习惯和方法，不排名、不积分。</p>
        </section>
      ) : null}

      {!!overview?.pending_grading.length && overview.review_owner === selectedChild && (
        <ReviewBatch key={selectedChild} items={overview.pending_grading} owner={selectedChild}
          onComplete={count => {
            setMessage(`已确认 ${count} 道题，复习记录已更新。`);
            void loadOverview(selectedChild);
          }} />
      )}

      {verifyQueue.length > 0 || verifyPending > 0 && (
      <section id="solutions" tabIndex={-1} style={{ scrollMarginTop: 120 }} className="lt-card p-4">
        <h2 className="flex items-center gap-1.5 text-[13.5px] font-medium">
          <ShieldCheck size={15} className="text-[var(--primary)]" strokeWidth={1.8} />
          待确认解法
          <span className="ml-auto text-[11.5px] font-normal text-[var(--muted-foreground)]">
            {verifyPending} 道待确认
          </span>
        </h2>
        <p className="mt-1 text-[10.5px] leading-relaxed text-[var(--muted-foreground)]">
          这里列出了需要帮忙核对的解法。不确定时，可以先跳过。
        </p>
        {!verifyLoaded ? null : verifyQueue.length === 0 ? (
          <p className="mt-2 flex items-center gap-1.5 text-[12.5px] text-[var(--muted-foreground)]">
            <CheckCircle2 size={14} className="text-[var(--primary)]" /> 没有待确认的解法。
          </p>
        ) : (
          verifyQueue.map((item) => (
            <div key={item.id} className="mt-3 rounded-lg border border-[var(--border)] bg-[var(--secondary)] p-3">
              <div className="line-clamp-4 text-[12.5px] leading-relaxed">
                <RichInlineMarkdown content={item.question_text} />
              </div>
              {item.reference_answer ? (
                <div className="mt-1.5 text-[11.5px] text-[var(--muted-foreground)]">
                  独立重解参考答案：<span className="font-medium text-[var(--foreground)]">{item.reference_answer}</span>
                </div>
              ) : null}
              {item.reason ? (
                <div className="mt-1 border-l-2 border-amber-500/40 pl-2 text-[11px] leading-relaxed text-[var(--muted-foreground)]">
                  {item.reason}
                </div>
              ) : null}
              <details className="mt-2">
                <summary className="cursor-pointer text-[11px] text-[var(--primary)]">查看待确认的完整解法</summary>
                <div className="mt-1.5 max-h-56 overflow-auto whitespace-pre-wrap rounded-md bg-[var(--background)] p-2 text-[11.5px] leading-relaxed text-[var(--muted-foreground)]">
                  {item.solution_text}
                </div>
              </details>
              <div className="mt-1 text-[10px] text-[var(--muted-foreground)]">
                {item.models.length ? `核对来源：${item.models.join(" / ")}` : "没有可用的独立核对结果"}
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                <button
                  type="button"
                  disabled={busy === item.id}
                  onClick={() => void verdictVerification(item.id, "correct")}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--primary)] bg-[var(--primary)]/10 px-3 text-[12px] font-medium text-[var(--primary)] disabled:opacity-50"
                >
                  <CheckCircle2 size={12} /> 解法可信
                </button>
                <button
                  type="button"
                  disabled={busy === item.id}
                  onClick={() => void verdictVerification(item.id, "incorrect")}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[12px] text-[var(--muted-foreground)] disabled:opacity-50"
                >
                  <XCircle size={12} /> 解法有误
                </button>
                <button
                  type="button"
                  disabled={busy === item.id}
                  onClick={() => void verdictVerification(item.id, "unsure")}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[12px] text-[var(--muted-foreground)] disabled:opacity-50"
                >
                  <MessageCircle size={12} /> 我也看不懂
                </button>
              </div>
            </div>
          ))
        )}
      </section>
      )}

      <section className="lt-card p-4">
        <h2 className="flex items-center gap-1.5 text-[13.5px] font-medium">
          <RefreshCw size={14} className="text-[var(--primary)]" strokeWidth={1.8} /> 错题复习情况
        </h2>
        <div className="mt-2 grid grid-cols-3 gap-2">
          <div><div className="text-[18px] font-medium tabular-nums">{mk?.due ?? 0}</div><div className="text-[11px] text-[var(--muted-foreground)]">现在到期</div></div>
          <div><div className="text-[18px] font-medium tabular-nums">{mk?.review_week_done ?? 0}</div><div className="text-[11px] text-[var(--muted-foreground)]">本周复习</div></div>
          <div><div className="text-[18px] font-medium tabular-nums">{mk?.total_active ?? 0}</div><div className="text-[11px] text-[var(--muted-foreground)]">错题本总数</div></div>
        </div>
      </section>

      <details className="lt-card lk-fold">
        <summary><Lock className="mr-2 inline" size={14} />家长设置 · 学段、使用时长和 PIN</summary>
        <div className="px-4 pb-4">
        <div className="mt-3">
          <div className="text-[12px] text-[var(--muted-foreground)]">孩子学段（影响讲解语气与试卷归类）</div>
          <div className="mt-1.5 grid grid-cols-4 gap-1.5">
            {([
              ["primary_low", "小学低年级"],
              ["primary_high", "小学中高年级"],
              ["junior", "初中"],
              ["senior_high", "高中"],
            ] as Array<[string, string]>).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => void saveBand(key)}
                className={`min-h-9 rounded-lg border px-2 py-2 text-[12px] transition-colors ${
                  band === key
                    ? "border-[var(--primary)] bg-[var(--primary)]/10 text-[var(--primary)]"
                    : "border-[var(--border)] text-[var(--muted-foreground)] hover:border-[var(--primary)]/60"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-4 border-t border-[var(--border)] pt-3">
          <div className="text-[12px] text-[var(--muted-foreground)]">每日使用限额（分钟）</div>
          <div className="mt-1.5 flex items-center gap-2">
            <input
              type="number"
              min={10}
              max={180}
              value={limitMinutes}
              onChange={(e) => setLimitMinutes(Number(e.target.value) || 30)}
              aria-label="每日使用限额（分钟）"
              className="h-9 w-24 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-[13px] outline-none focus:border-[var(--primary)]"
            />
            <button type="button" onClick={() => void saveLimits()} className="h-9 rounded-lg border border-[var(--border)] px-3 text-[12px] text-[var(--muted-foreground)] hover:border-[var(--primary)] hover:text-[var(--primary)]">
              保存
            </button>
          </div>
          <p className="mt-1.5 text-[10.5px] leading-relaxed text-[var(--muted-foreground)]">
            这里只保存时长偏好，到时间不会自动停止学习。
          </p>
        </div>

        <div className="mt-4 border-t border-[var(--border)] pt-3">
          <div className="text-[12px] text-[var(--muted-foreground)]">修改家长 PIN</div>
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            <input
              type="password"
              inputMode="numeric"
              placeholder="旧 PIN"
              value={pinOld}
              onChange={(e) => setPinOld(e.target.value.replace(/\D/g, "").slice(0, 8))}
              aria-label="旧 PIN"
              className="h-9 w-28 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-[13px] tracking-widest outline-none focus:border-[var(--primary)]"
            />
            <input
              type="password"
              inputMode="numeric"
              placeholder="新 PIN"
              value={pinNew}
              onChange={(e) => setPinNew(e.target.value.replace(/\D/g, "").slice(0, 8))}
              aria-label="新 PIN"
              className="h-9 w-28 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-[13px] tracking-widest outline-none focus:border-[var(--primary)]"
            />
            <button type="button" onClick={() => void savePin()} className="h-9 rounded-lg border border-[var(--border)] px-3 text-[12px] text-[var(--muted-foreground)] hover:border-[var(--primary)] hover:text-[var(--primary)]">
              修改 PIN
            </button>
            {pinMsg ? <span className="text-[11.5px] text-[var(--primary)]">{pinMsg}</span> : null}
          </div>
        </div>
        </div>
      </details>

      {(overview?.talk_points.length ?? 0) > 0 ? (
        <section className="lt-card p-4">
          <h2 className="flex items-center gap-1.5 text-[13.5px] font-medium">
            <MessageCircle size={14} className="text-[var(--primary)]" strokeWidth={1.8} /> 和孩子聊什么
          </h2>
          <div className="mt-2 space-y-2">
            {overview!.talk_points.map((p) => (
              <div key={p.tag} className="rounded-lg bg-[var(--secondary)] p-2.5">
                <span className="rounded-full bg-[var(--primary)]/10 px-2 py-0.5 text-[11px] text-[var(--primary)]">{p.label} ×{p.count}</span>
                <p className="mt-1 text-[12.5px] leading-relaxed">{p.advice}</p>
              </div>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}

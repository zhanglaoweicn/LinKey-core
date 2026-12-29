"use client";
/**
 * LinkTutor · 学习档案选择（2026-11-18）。
 *
 * 多孩子共用一台电脑时的入口：选一个档案进入学习台。
 * 不是登录——没有密码/账号，只是本机数据归属。
 */

import { useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, ChevronRight, Loader2, ShieldCheck, UserRound } from "lucide-react";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";

const BAND_LABELS: Record<string, string> = {
  primary_low: "小学低年级",
  primary_high: "小学中高年级",
  junior: "初中",
  senior_high: "高中",
};

const EDITION_LABELS: Record<string, string> = {
  renjiao: "人教版",
  sujiao: "苏教版",
  beishida: "北师大版",
  hujiao: "沪教版",
  waiyan: "外研版",
  zhejiao: "浙教版",
  qingdao: "青岛版",
  xiangjiao: "湘教版",
  yuelu: "岳麓版",
  tongbian: "统编版",
};

const COLOR_HEX: Record<string, string> = {
  coral: "#e15b38",
  teal: "#2f8a77",
  indigo: "#5b6ee1",
  amber: "#dd9a2e",
  rose: "#d95f83",
  sky: "#3d8fbf",
  lime: "#6d9634",
  green: "#4f8f4a",
};

export default function TutorProfilesPage() {
  const router = useRouter();
  const { loading, profiles, activeId, activate } = useTutorProfile();

  useEffect(() => {
    const role = sessionStorage.getItem("linkey-role") || "";
    if (!role) router.replace("/tutor/lock");
  }, [router]);

  const enter = async (id: string) => {
    await activate(id);
    sessionStorage.setItem("linkey-role", "student");
    router.push("/tutor");
  };

  if (loading) {
    return (
      <div className="lt-app lt-bg flex min-h-dvh items-center justify-center">
        <Loader2 size={18} className="animate-spin text-[var(--lt-muted)]" />
      </div>
    );
  }

  return (
    <div className="lt-app lt-bg flex min-h-dvh flex-col items-center justify-center gap-7 px-6 py-12 text-[var(--lt-ink)]">
      <div className="text-center">
        <p className="lt-eyebrow">学习档案</p>
        <h1 className="lt-h1 mt-2">今天是谁在学习？</h1>
        <p className="lt-sub">点自己的名字进入。找不到名字时，请家长在家长空间新建档案。每个人的错题和笔记分开保存。</p>
      </div>

      <div className="grid w-full max-w-[560px] gap-2.5 sm:grid-cols-2">
        {profiles.map((profile) => {
          const color = COLOR_HEX[profile.color] || COLOR_HEX.coral;
          const active = profile.id === activeId;
          return (
            <button
              key={profile.id}
              type="button"
              onClick={() => void enter(profile.id)}
              className={`lt-card lt-card-hover group flex items-center gap-3 p-4 text-left ${
                active ? "!border-[rgba(225,91,56,0.4)]" : ""
              }`}
            >
              <span
                className="grid h-11 w-11 flex-none place-items-center rounded-[14px] text-[17px] font-semibold text-white"
                style={{ background: color }}
              >
                {profile.name.slice(0, 1)}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[14px] font-semibold">{profile.name}</span>
                <span className="mt-0.5 block text-[10.5px] text-[var(--lt-muted)]">
                  {BAND_LABELS[profile.grade_band] || "未设置学段"}
                  {profile.textbook_edition
                    ? ` · ${EDITION_LABELS[profile.textbook_edition] || profile.textbook_edition}`
                    : ""}
                  {active ? " · 上次使用" : ""}
                </span>
              </span>
              <ChevronRight size={15} className="shrink-0 text-[var(--lt-muted)] transition-transform group-hover:translate-x-0.5" />
            </button>
          );
        })}
        {profiles.length === 0 ? (
          <div className="lt-empty sm:col-span-2">
            <span className="lt-empty-icon"><UserRound size={22} /></span>
            <div className="text-[13.5px] font-semibold">还没有学习档案</div>
            <p className="text-[12px] text-[var(--lt-muted)]">请家长在家长视图里先创建一个。</p>
            <Link href="/tutor/parent" className="lt-btn lt-btn-primary lt-btn-sm mt-1">去家长视图</Link>
          </div>
        ) : null}
      </div>

      <div className="flex flex-wrap items-center justify-center gap-3 text-[11px] text-[var(--lt-muted)]">
        <Link href="/tutor/parent" className="lt-link inline-flex items-center gap-1">
          <ShieldCheck size={12} />
          请家长添加或管理档案
        </Link>
        <Link href="/tutor/lock" className="lt-link inline-flex items-center gap-1">
          <ArrowLeft size={12} />
          返回入口
        </Link>
      </div>
    </div>
  );
}

"use client";
/**
 * LinkTutor · 试卷库（2026-11-18 视觉改版）。
 * 卡片网格：每份卷子一张「纸页」缩略，主行动看原卷，次行动进题目列表。
 */

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { Camera, ChevronRight, Download, Library, Loader2, Pencil, Search, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { cleanPaperTitle } from "@/lib/paper-title";
import { apiFetch, apiUrl } from "@/lib/api";
import { renameHomeworkSession } from "@/lib/homework-api";
import { getActiveChildId } from "@/lib/tutor-profile-api";
import { subjectTone } from "@/lib/tutor-subject";
import { fmtDate } from "@/lib/tutor-format";

interface Archive {
  id: string;
  name?: string;
  reads?: number;
  problem_count?: number;
  subjects?: string[];
  bands?: string[];
  created_at?: number;
  pending_count?: number;
  solved_count?: number;
  mistake_count?: number;
  open_count?: number;
}

export default function TutorPapersPage() {
  const { t } = useTranslation();
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [papers, setPapers] = useState<Archive[]>([]);
  const [subject, setSubject] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [renaming, setRenaming] = useState<Archive | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [renameBusy, setRenameBusy] = useState(false);
  const [renameError, setRenameError] = useState("");

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setLoadError("");
    apiFetch(apiUrl(`/api/homework/sessions?child_id=${encodeURIComponent(getActiveChildId())}`))
      .then(async (r) => {
        if (!r.ok) throw new Error(`sessions ${r.status}`);
        return (await r.json()) as { archives?: Archive[] };
      })
      .then((d) => {
        if (alive) setPapers(d.archives ?? []);
      })
      // 旧实现把失败吞成空列表：后端没起来时页面会显示“还没有拍过卷子”，
      // 孩子会以为卷子丢了。这里明确区分“空”和“加载失败”。
      .catch(() => {
        if (alive) setLoadError("试卷库加载失败，请稍后重试；一直失败就重启一下 LinKey。");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [reloadKey]);

  const openRename = (paper: Archive) => {
    setRenaming(paper);
    setRenameDraft(cleanPaperTitle(paper.name) || "");
    setRenameError("");
  };

  const submitRename = async () => {
    if (!renaming || renameBusy) return;
    const name = renameDraft.trim().slice(0, 40);
    if (!name) {
      setRenameError("名字不能为空。");
      return;
    }
    setRenameBusy(true);
    setRenameError("");
    try {
      const ok = await renameHomeworkSession(renaming.id, name);
      if (!ok) {
        setRenameError("改名失败，这份卷子可能已过期。");
        return;
      }
      setPapers((prev) => prev.map((p) => (p.id === renaming.id ? { ...p, name } : p)));
      setRenaming(null);
    } catch {
      setRenameError("改名失败，请稍后重试；一直失败就重启一下 LinKey。");
    } finally {
      setRenameBusy(false);
    }
  };

  const subjects = useMemo(
    () => Array.from(new Set(papers.flatMap((p) => p.subjects ?? []).filter(Boolean))),
    [papers],
  );
  const q = query.trim().toLowerCase();
  const visible = papers.filter((p) => {
    if (subject !== "all" && !(p.subjects ?? []).includes(subject)) return false;
    if (!q) return true;
    return (cleanPaperTitle(p.name) || "未命名试卷").toLowerCase().includes(q);
  });

  const exportPapers = () => {
    if (!visible.length) return;
    const escape = (value: unknown) => `"${String(value ?? "").replace(/"/g, '""')}"`;
    const header = ["日期", "试卷名", "学科", "页数", "题数", "已讲", "错题"];
    const lines = visible.map((paper) =>
      [
        fmtDate(paper.created_at, "datetime"),
        cleanPaperTitle(paper.name) || "未命名试卷",
        (paper.subjects ?? []).map((s) => t(`subject.${s}`)).join(" / "),
        paper.reads ?? 0,
        paper.problem_count ?? 0,
        paper.solved_count ?? 0,
        paper.mistake_count ?? 0,
      ]
        .map(escape)
        .join(","),
    );
    const blob = new Blob(["﻿" + [header.map(escape).join(","), ...lines].join("\r\n")], {
      type: "text/csv;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `试卷清单-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll">
        <header className="lt-page-head">
          <div>
            <p className="lt-eyebrow">试卷库</p>
            <h1 className="lt-h1 mt-1">你的卷子，都在这里</h1>
            <p className="lt-sub">拍照或导入的试卷会保留 30 天。想看整页就打开原卷，想找某一道题就看题目列表。</p>
          </div>
        </header>
        <div className="flex flex-1 items-center justify-center gap-2 py-24 text-[13px] text-[var(--lt-muted)]">
          <Loader2 size={16} className="animate-spin" /> 正在加载试卷库…
        </div>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll items-center justify-center">
        <div className="lt-empty w-full max-w-[520px]">
          <span className="lt-empty-icon"><Library size={22} /></span>
          <div className="text-[14px] font-semibold">试卷库暂时打不开</div>
          <p className="max-w-[42ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">{loadError}</p>
          <div className="mt-1 flex gap-2">
            <button type="button" onClick={() => setReloadKey((n) => n + 1)} className="lt-btn lt-btn-primary lt-btn-sm">
              重试
            </button>
            <Link href="/tutor" className="lt-btn lt-btn-soft lt-btn-sm">回今日</Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="lt-page lt-scroll">
      <header className="lt-page-head">
        <div>
          <p className="lt-eyebrow">试卷库</p>
          <h1 className="lt-h1 mt-1">你的卷子，都在这里</h1>
          <p className="lt-sub">拍照或导入的试卷会保留 30 天。想看整页就打开原卷，想找某一道题就看题目列表。</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="lt-chip lt-chip-lg" data-tone="teal">{papers.length} 份卷子</span>
          {visible.length > 0 ? (
            <button type="button" onClick={exportPapers} className="lt-btn lt-btn-soft">
              <Download size={13} />
              导出清单
            </button>
          ) : null}
          <Link href="/tutor/capture" className="lt-btn lt-btn-primary">
            <Camera size={14} strokeWidth={2.2} />
            拍整页 / 导入
          </Link>
        </div>
      </header>

      <div className="flex flex-wrap items-center gap-2.5">
        <div className="lt-search min-w-[220px] flex-1">
          <Search size={15} strokeWidth={1.9} />
          <input data-voice="off" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="搜索试卷名称…" aria-label="搜索试卷" />
        </div>
        <TutorInputAssist
          compact
          showPhoto={false}
          showImport={false}
          onText={(text) => setQuery(text)}
        />
        <div className="lt-seg">
          <button type="button" className="lt-seg-btn" aria-pressed={subject === "all"} onClick={() => setSubject("all")}>
            全部 {papers.length}
          </button>
          {subjects.map((s) => {
            const n = papers.filter((p) => (p.subjects ?? []).includes(s)).length;
            return (
              <button
                key={s}
                type="button"
                className="lt-seg-btn"
                aria-pressed={subject === s}
                onClick={() => setSubject(subject === s ? "all" : s)}
              >
                {t(`subject.${s}`)} {n}
              </button>
            );
          })}
        </div>
      </div>

      {visible.length === 0 ? (
        <div className="lt-empty">
          <span className="lt-empty-icon"><Library size={22} /></span>
          <div className="text-[14px] font-semibold">
            {papers.length === 0 ? "还没有拍过卷子" : "这个条件下没有卷子"}
          </div>
          <p className="max-w-[40ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">
            {papers.length === 0 ? "拍整页或用 PDF 导入，题目会自动圈出来，并归档成一份试卷。" : "换个学科或关键词试试。"}
          </p>
          {papers.length === 0 ? (
            <Link href="/tutor/capture" className="lt-btn lt-btn-primary lt-btn-sm mt-1">
              <Camera size={13} /> 去拍整页
            </Link>
          ) : (
            <button
              type="button"
              onClick={() => {
                setSubject("all");
                setQuery("");
              }}
              className="lt-btn lt-btn-soft lt-btn-sm mt-1"
            >
              清除筛选
            </button>
          )}
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {visible.map((paper) => {
            const tone = subjectTone(paper.subjects?.[0]);
            return (
              <article key={paper.id} className="lt-paper-card">
                <Link href={`/tutor/canvas?sid=${encodeURIComponent(paper.id)}`} className="lt-paper-main" title="打开整张卷子">
                  <span className="lt-paper-mini" aria-hidden="true">
                    <span className={`lt-paper-tab lt-tone-${tone}`} />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="lt-paper-name line-clamp-2">{cleanPaperTitle(paper.name) || "未命名试卷"}</span>
                    <span className="lt-paper-meta">
                      {paper.subjects?.length ? (
                        <span className="lt-chip" data-tone={tone}>{paper.subjects.map((s) => t(`subject.${s}`)).join(" · ")}</span>
                      ) : null}
                      <span>{paper.reads ?? 0} 页 · {paper.problem_count ?? 0} 题</span>
                    </span>
                    <span className="lt-paper-meta">
                      <span>{fmtDate(paper.created_at, "datetime")}</span>
                      <span className="lt-chip" data-tone="green">
                        已讲 {paper.solved_count ?? 0}/{paper.problem_count ?? 0}
                      </span>
                      {paper.mistake_count ? (
                        <span className="lt-chip" data-tone="coral">{paper.mistake_count} 道错题</span>
                      ) : null}
                    </span>
                  </span>
                </Link>
                <div className="lt-paper-actions">
                  <Link href={`/tutor/canvas?sid=${encodeURIComponent(paper.id)}`} className="lt-btn lt-btn-primary lt-btn-sm flex-1">
                    看原卷 <ChevronRight size={12} />
                  </Link>
                  <Link href={`/tutor/paper?sid=${encodeURIComponent(paper.id)}`} className="lt-btn lt-btn-soft lt-btn-sm flex-1">
                    题目列表
                  </Link>
                  <button
                    type="button"
                    onClick={() => openRename(paper)}
                    className="lt-btn lt-btn-ghost lt-btn-sm"
                    aria-label="重命名这份卷子"
                  >
                    <Pencil size={12} />
                    改名
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {renaming ? (
        <div
          role="presentation"
          tabIndex={-1}
          className="lt-dialog-backdrop fixed inset-0 z-[60] flex items-end justify-center p-3 sm:items-center sm:p-6"
          onClick={() => {
            if (!renameBusy) setRenaming(null);
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape" && !renameBusy) setRenaming(null);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="rename-title"
            className="lt-card w-full max-w-[400px] p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="lt-eyebrow">试卷库</p>
                <h2 id="rename-title" className="mt-1 text-[17px] font-semibold">给这份卷子改个名字</h2>
              </div>
              <button
                type="button"
                aria-label="关闭"
                disabled={renameBusy}
                onClick={() => setRenaming(null)}
                className="grid h-7 w-7 place-items-center rounded-full text-[var(--lt-muted)] hover:bg-[rgba(122,100,70,0.08)]"
              >
                <X size={15} />
              </button>
            </div>
            <input data-voice="off"
              autoFocus
              maxLength={40}
              value={renameDraft}
              onChange={(e) => setRenameDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void submitRename();
              }}
              placeholder="例如：期中数学卷 · 第 3 页"
              className="mt-4 w-full rounded-xl border border-[var(--lt-line)] bg-white/70 px-3 py-2.5 text-[13px] outline-none focus:border-[rgba(225,91,56,0.45)]"
            />
            <TutorInputAssist
              className="mt-1.5"
              compact
              disabled={renameBusy}
              onText={(text) => setRenameDraft((prev) => `${prev}${prev ? " " : ""}${text}`.slice(0, 40))}
            />
            <p className="mt-1 text-[10.5px] text-[var(--lt-muted)]">
              {renameDraft.length}/40 · 只改名字，题目和讲解进度不变
            </p>
            {renameError ? (
              <p className="mt-2 text-[11.5px] text-[#b23a2c]" role="alert">{renameError}</p>
            ) : null}
            <div className="mt-4 flex gap-2">
              <button
                type="button"
                className="lt-btn lt-btn-ghost flex-1"
                disabled={renameBusy}
                onClick={() => setRenaming(null)}
              >
                取消
              </button>
              <button
                type="button"
                className="lt-btn lt-btn-primary flex-1"
                disabled={renameBusy || !renameDraft.trim()}
                onClick={() => void submitRename()}
              >
                {renameBusy ? "保存中…" : "保存"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

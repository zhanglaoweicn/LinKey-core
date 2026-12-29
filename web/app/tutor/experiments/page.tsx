"use client";
import OfflinePilot from "@/components/tutor/OfflinePilot";
/**
 * 做实验（2026-12-23，阶段 0）：把离线交互实验提到一级入口。
 *
 * 实验目标是“让知识点看得见”：改变一个变量 → 对象/读数/曲线同步变化 →
 * 解释随状态更新。目录目前复用 knowledge/interactive_figures 的离线 HTML，
 * 不经过运行时 LLM；后续实验只需扩展 manifest 并放入 HTML。
 */

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, FlaskConical, Loader2, Plus, Search } from "lucide-react";
import FeatureDisabled from "@/components/tutor/FeatureDisabled";
import ExperimentCreateDialog from "@/components/tutor/ExperimentCreateDialog";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import { fetchExperiments, type ExperimentMeta } from "@/lib/experiments-api";

const SUBJECTS = [
  { id: "", label: "全部" },
  { id: "math", label: "数学" },
  { id: "physics", label: "物理" },
  { id: "chemistry", label: "化学" },
  { id: "biology", label: "生物" },
  { id: "geography", label: "地理" },
];

const SUBJECT_LABELS: Record<string, string> = {
  math: "数学",
  physics: "物理",
  chemistry: "化学",
  biology: "生物",
  geography: "地理",
};

const SUBJECT_TONES: Record<string, string> = {
  math: "indigo",
  physics: "amber",
  chemistry: "rose",
  biology: "green",
  geography: "teal",
};

const GRADES = [
  { id: "", label: "全部年级" },
  { id: "初中", label: "初中" },
  { id: "高中", label: "高中" },
];

function matchesQuery(experiment: ExperimentMeta, query: string): boolean {
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  return [
    experiment.title,
    experiment.description,
    ...(experiment.keywords ?? []),
    ...(experiment.objectives ?? []),
  ]
    .join(" ")
    .toLowerCase()
    .includes(needle);
}

function ExperimentsPageInner() {
  const [figures, setFigures] = useState<ExperimentMeta[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [subject, setSubject] = useState("");
  const [grade, setGrade] = useState("");
  const [query, setQuery] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [createOpen, setCreateOpen] = useState(false);

  useEffect(() => {
    let alive = true;
    fetchExperiments()
      .then((data) => {
        if (!alive) return;
        setFigures(data.figures ?? []);
        setError("");
      })
      .catch((err: unknown) => {
        if (alive) setError(err instanceof Error ? err.message : "实验目录加载失败");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [reloadKey]);

  const filtered = useMemo(
    () =>
      figures.filter((item) => {
        if (subject && item.subject !== subject) return false;
        if (grade && !String(item.grade || "").includes(grade)) return false;
        return matchesQuery(item, query);
      }),
    [figures, subject, grade, query],
  );

  const retry = () => {
    setLoading(true);
    setError("");
    setReloadKey((n) => n + 1);
  };

  return (
    <div className="lt-page lt-scroll">
      <header className="lt-page-head">
        <div>
          <p className="lt-eyebrow">动手探究</p>
          <h1 className="lt-h1 mt-1">做实验</h1>
          <p className="lt-sub">先猜猜会发生什么，再只改一个条件。对照前后的读数，看看结果和你想的一样吗？</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="lt-chip lt-chip-lg" data-tone="amber">
            看得见 · 动得了 · 说得清
          </span>
          <button
            type="button"
            onClick={() => setCreateOpen(true)}
            className="lt-btn lt-btn-primary lt-btn-sm"
          >
            <Plus size={14} strokeWidth={2.1} /> 新增实验
          </button>
        </div>
      </header>
      <OfflinePilot />

      <div className="lt-card flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5 text-[12px] text-[var(--lt-muted)]">
        <span className="font-semibold text-[var(--lt-ink)]">怎么用</span>
        <span>① 点开一个实验</span>
        <span>② 在实验区拖动滑块或点按钮</span>
        <span>③ 看画面和读数一起变化</span>
        <span className="text-[var(--lt-ink-2)]">想加自己的实验？点右上角「新增实验」导入离线 HTML。</span>
      </div>

      <div className="flex flex-wrap items-center gap-2.5">
        <div className="lt-seg">
          {SUBJECTS.map((item) => (
            <button
              key={item.id || "all"}
              type="button"
              className="lt-seg-btn"
              aria-pressed={subject === item.id}
              onClick={() => setSubject(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="lt-seg">
          {GRADES.map((item) => (
            <button
              key={item.id || "all"}
              type="button"
              className="lt-seg-btn"
              aria-pressed={grade === item.id}
              onClick={() => setGrade(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="lt-search ml-auto w-full max-w-[260px]">
          <Search size={14} strokeWidth={1.9} />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="搜实验或知识点…"
            aria-label="搜索实验"
          />
        </div>
      </div>

      {loading ? (
        <div className="lt-empty">
          <span className="lt-empty-icon">
            <Loader2 size={22} className="animate-spin" />
          </span>
          <div>正在准备实验…</div>
          <p className="text-[12px] text-[var(--lt-muted)]">离线交互实验正在加载。</p>
        </div>
      ) : error ? (
        <div className="lt-empty">
          <span className="lt-empty-icon">
            <FlaskConical size={22} />
          </span>
          <div>实验目录加载失败</div>
          <p className="text-[12px] text-[var(--lt-muted)]">{error}</p>
          <button type="button" onClick={retry} className="lt-btn lt-btn-primary lt-btn-sm mt-1">
            重试
          </button>
        </div>
      ) : filtered.length === 0 ? (
        <div className="lt-empty">
          <span className="lt-empty-icon">
            <FlaskConical size={22} />
          </span>
          <div>这个范围还没有实验</div>
          <p className="text-[12px] text-[var(--lt-muted)]">换一个学科或年级，或者清空搜索关键词。</p>
          <button
            type="button"
            onClick={() => {
              setSubject("");
              setGrade("");
              setQuery("");
            }}
            className="lt-btn lt-btn-primary lt-btn-sm mt-1"
          >
            查看全部实验
          </button>
        </div>
      ) : (
        <>
          <div className="flex items-center justify-between text-[12px] text-[var(--lt-muted)]">
            <span>共 {filtered.length} 个实验</span>
            <span>每个实验都标注了学习目标、操作与观察点</span>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            {filtered.map((experiment) => (
              <Link
                key={experiment.id}
                href={`/tutor/experiments/${encodeURIComponent(experiment.id)}`}
                className="lt-card lt-card-hover group flex flex-col gap-3 p-4"
              >
                <div className="flex items-start gap-3">
                  <span
                    className="grid h-10 w-10 flex-none place-items-center rounded-2xl bg-[var(--lt-surface-2)] text-[var(--lt-coral)]"
                    aria-hidden="true"
                  >
                    <FlaskConical size={19} strokeWidth={1.8} />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className="lt-chip"
                        data-tone={SUBJECT_TONES[experiment.subject] || "neutral"}
                      >
                        {SUBJECT_LABELS[experiment.subject] || experiment.subject || "综合"}
                      </span>
                      <span className="lt-chip" data-tone="neutral">
                        {experiment.grade || "跨学段"}
                      </span>
                      {experiment.custom ? (
                        <span className="lt-chip" data-tone="teal">
                          本地新增
                        </span>
                      ) : null}
                    </div>
                    <h2 className="mt-2 text-[14px] font-semibold leading-snug text-[var(--lt-ink)]">
                      {experiment.title}
                    </h2>
                  </div>
                </div>

                <p className="line-clamp-2 text-[12.5px] leading-relaxed text-[var(--lt-muted)]">
                  {experiment.description}
                </p>

                {experiment.objectives?.length ? (
                  <p className="line-clamp-1 text-[11.5px] leading-relaxed text-[var(--lt-ink-2)]">
                    目标：{experiment.objectives[0]}
                  </p>
                ) : null}

                <div className="mt-auto flex items-center justify-between gap-3 border-t border-[var(--lt-line)] pt-3">
                  <span className="text-[11.5px] text-[var(--lt-muted)]">
                    {experiment.controls?.length
                      ? `${experiment.controls.length} 个可操作项`
                      : "交互实验"}
                    {experiment.readouts?.length
                      ? ` · ${experiment.readouts.length} 个观察点`
                      : ""}
                  </span>
                  <span className="inline-flex items-center gap-1 text-[12px] font-semibold text-[var(--lt-coral)]">
                    开始实验
                    <ArrowRight
                      size={13}
                      className="transition-transform group-hover:translate-x-0.5"
                    />
                  </span>
                </div>
              </Link>
            ))}
          </div>
        </>
      )}

      <ExperimentCreateDialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={(experiment) => {
          setFigures((prev) => [...prev.filter((item) => item.id !== experiment.id), experiment]);
          setSubject("");
          setGrade("");
          setQuery("");
          setReloadKey((n) => n + 1);
        }}
      />
    </div>
  );
}

export default function ExperimentsPage() {
  const flags = useFeatureFlags();
  if (!flags.tutorExperiments) {
    return (
      <FeatureDisabled
        title="做实验入口已隐藏"
        description="当前为本地精简模式，已关闭做实验入口；解题、错题本与视频课件能力不受影响。如需恢复，可在本机配置 linkey_features.json 开启 tutor_experiments。"
      />
    );
  }
  return <ExperimentsPageInner />;
}

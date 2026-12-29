"use client";
/**
 * 单个实验页（2026-12-23，阶段 0）。
 *
 * 左侧是离线交互 HTML（iframe sandbox=allow-scripts allow-forms，不授予 same-origin；
 * allow-forms 只让页内“记下预测/核对答案”的 submit 事件能触发，真实提交仍被 CSP
 * 的 form-action 'none' 禁止），
 * 右侧把“为什么做这个实验、改什么、看什么、容易错在哪、对应哪一课”放在
 * 同一屏；实验本体仍由 knowledge/interactive_figures 的静态 HTML 提供。
 */

import { confirmLearning } from "@/lib/confirm-learning";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Eye,
  FlaskConical,
  Loader2,
  SlidersHorizontal,
  Target,
  Trash2,
} from "lucide-react";
import FeatureDisabled from "@/components/tutor/FeatureDisabled";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import { apiUrl } from "@/shared/api/client";
import {
  deleteExperiment,
  fetchExperiment,
  type ExperimentMeta,
} from "@/lib/experiments-api";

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

function Chips({
  items,
  empty,
}: {
  items: string[] | undefined;
  empty?: string;
}) {
  const list = (items ?? []).filter(Boolean);
  if (!list.length) return empty ? <p className="text-[12px] text-[var(--lt-muted)]">{empty}</p> : null;
  return (
    <div className="flex flex-wrap gap-1.5">
      {list.map((item) => (
        <span
          key={item}
          className="rounded-full border border-[var(--lt-line)] bg-[var(--lt-surface-2)] px-2.5 py-1 text-[11.5px] leading-none text-[var(--lt-ink-2)]"
        >
          {item}
        </span>
      ))}
    </div>
  );
}

function ExperimentDetailInner() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const experimentId = String(params?.id ?? "");
  const [experiment, setExperiment] = useState<ExperimentMeta | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [deleting, setDeleting] = useState(false);

  const missingId = !experimentId;

  useEffect(() => {
    let alive = true;
    if (!experimentId) return;
    fetchExperiment(experimentId)
      .then((data) => {
        if (!alive) return;
        if (!data.found || !data.experiment) {
          setExperiment(null);
          setError("这个实验暂时打不开。请回到实验列表，重新选择实验。");
          return;
        }
        setExperiment(data.experiment);
        setError("");
      })
      .catch((err: unknown) => {
        if (alive) setError(err instanceof Error ? err.message : "实验加载失败");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [experimentId, reloadKey]);

  const frameSrc = useMemo(() => {
    if (!experiment) return "";
    const base = apiUrl(experiment.html_url);
    // apiUrl 可能已经附带 dt_workspace 查询参数，避免拼出第二个 "?"。
    return `${base}${base.includes("?") ? "&" : "?"}lang=zh`;
  }, [experiment]);

  const removeCustom = async () => {
    if (!experiment?.custom || deleting) return;
    const ok =
      await confirmLearning(`确定删除本地实验「${experiment.title}」吗？删除后不能恢复。`);
    if (!ok) return;
    setDeleting(true);
    setError("");
    try {
      await deleteExperiment(experiment.id);
      router.push("/tutor/experiments");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "删除失败，请重试");
      setDeleting(false);
    }
  };

  if (loading && !missingId) {
    return (
      <div className="lt-page lt-experiment-page lt-scroll">
        <div className="lt-empty">
          <span className="lt-empty-icon">
            <Loader2 size={22} className="animate-spin" />
          </span>
          <div>正在打开实验…</div>
          <p className="text-[12px] text-[var(--lt-muted)]">离线交互页面正在加载。</p>
        </div>
      </div>
    );
  }

  if (!experiment) {
    return (
      <div className="lt-page lt-experiment-page lt-scroll">
        <Link href="/tutor/experiments" className="lt-link inline-flex w-fit items-center gap-1">
          <ArrowLeft size={14} /> 返回做实验
        </Link>
        <div className="lt-empty">
          <span className="lt-empty-icon">
            <FlaskConical size={22} />
          </span>
          <div>打不开这个实验</div>
          <p className="text-[12px] text-[var(--lt-muted)]">
            {missingId ? "缺少实验编号" : error || "实验不存在"}
          </p>
          <div className="flex flex-wrap justify-center gap-2">
            <button
              type="button"
              onClick={() => {
                setLoading(true);
                setError("");
                setReloadKey((n) => n + 1);
              }}
              className="lt-btn lt-btn-primary lt-btn-sm"
            >
              重试
            </button>
            <Link href="/tutor/experiments" className="lt-btn lt-btn-soft lt-btn-sm">
              查看全部实验
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="lt-page lt-experiment-page lt-scroll">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link
          href="/tutor/experiments"
          className="lt-link inline-flex items-center gap-1 text-[12.5px] text-[var(--lt-muted)] hover:text-[var(--lt-coral)]"
        >
          <ArrowLeft size={14} /> 返回做实验
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          {error ? (
            <span className="text-[11.5px] text-[#a53a12]">{error}</span>
          ) : null}
          {experiment.custom ? (
            <button
              type="button"
              onClick={() => void removeCustom()}
              disabled={deleting}
              className="lt-btn lt-btn-soft lt-btn-sm"
            >
              {deleting ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />}
              删除这个实验
            </button>
          ) : null}
          <span className="lt-chip lt-chip-lg" data-tone="amber">
            动手探究 · 看得见
          </span>
        </div>
      </div>

      <header>
        <p className="lt-eyebrow">做实验</p>
        <h1 className="lt-h1 mt-1">{experiment.title}</h1>
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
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
          {experiment.card_ids?.slice(0, 3).map((cardId, index) => (
            <Link
              key={cardId}
              href={`/tutor/kp/${encodeURIComponent(cardId)}`}
              className="lt-chip"
              data-tone="teal"
            >
              {experiment.card_ids.length > 1 ? `对应知识点 ${index + 1}` : "对应知识点"} →
            </Link>
          ))}
        </div>
        {experiment.description ? (
          <p className="lt-sub max-w-[78ch]">{experiment.description}</p>
        ) : null}
      </header>

      <div className="lt-experiment-grid">
        <section className="min-w-0 space-y-3">
          <div className="lt-card px-4 py-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-[var(--lt-ink)]">
                <SlidersHorizontal size={14} strokeWidth={1.9} className="text-[var(--lt-coral)]" />
                怎么操作
              </span>
              <span className="text-[11.5px] text-[var(--lt-muted)]">在下方实验区里操作，不用点上面的标签</span>
            </div>
            <ol className="mt-2 grid gap-1.5 text-[12px] leading-relaxed text-[var(--lt-ink-2)] sm:grid-cols-3">
              <li className="flex gap-2">
                <span className="mt-[1px] grid h-[18px] w-[18px] flex-none place-items-center rounded-full bg-[rgba(225,91,56,0.12)] text-[10.5px] font-bold text-[var(--lt-coral)]">
                  1
                </span>
                <span>
                  在<b className="text-[var(--lt-ink)]">下方实验区</b>拖动滑块，或点按钮 / 预设
                </span>
              </li>
              <li className="flex gap-2">
                <span className="mt-[1px] grid h-[18px] w-[18px] flex-none place-items-center rounded-full bg-[rgba(225,91,56,0.12)] text-[10.5px] font-bold text-[var(--lt-coral)]">
                  2
                </span>
                <span>一边调，一边看画面和读数怎样一起变</span>
              </li>
              <li className="flex gap-2">
                <span className="mt-[1px] grid h-[18px] w-[18px] flex-none place-items-center rounded-full bg-[rgba(225,91,56,0.12)] text-[10.5px] font-bold text-[var(--lt-coral)]">
                  3
                </span>
                <span>对照右侧「为什么 / 容易想错」，再试一次</span>
              </li>
            </ol>
            {experiment.controls?.length ? (
              <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-[11.5px] text-[var(--lt-muted)]">
                <span className="inline-flex items-center gap-1">
                  <Eye size={13} /> 实验区内可调：
                </span>
                <Chips items={experiment.controls} />
              </div>
            ) : null}
          </div>

          <iframe
            key={experiment.id}
            src={frameSrc}
            title={experiment.title}
            sandbox="allow-scripts allow-forms"
            loading="eager"
            className="lt-experiment-frame"
          />

          <p className="text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
            实验是离线运行的交互模型，只用于理解原理；模型假设与适用范围见页面内说明。可以反复重置、调整变量，观察“现象—读数—解释”怎样一起变化。
          </p>
        </section>

        <aside className="space-y-3">
          <section className="lt-card p-4">
            <h2 className="flex items-center gap-2 text-[13px] font-semibold text-[var(--lt-ink)]">
              <Target size={15} strokeWidth={1.9} className="text-[var(--lt-coral)]" />
              这个实验要弄懂什么
            </h2>
            {experiment.objectives?.length ? (
              <ul className="mt-2.5 space-y-2 text-[12.5px] leading-relaxed text-[var(--lt-ink-2)]">
                {experiment.objectives.map((item) => (
                  <li key={item} className="flex gap-2">
                    <span className="mt-[7px] h-1.5 w-1.5 flex-none rounded-full bg-[var(--lt-coral)]" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2.5 text-[12.5px] leading-relaxed text-[var(--lt-muted)]">
                {experiment.description || "通过操作变量观察原理。"}
              </p>
            )}
          </section>

          <section className="lt-card p-4">
            <h2 className="flex items-center gap-2 text-[13px] font-semibold text-[var(--lt-ink)]">
              <Eye size={15} strokeWidth={1.9} className="text-[var(--lt-teal)]" />
              你可以改变什么 / 看什么
            </h2>
            {experiment.controls?.length ? (
              <div className="mt-2.5">
                <p className="text-[11px] font-medium uppercase tracking-[0.08em] text-[var(--lt-muted)]">
                  可操作
                </p>
                <div className="mt-1.5">
                  <Chips items={experiment.controls} />
                </div>
              </div>
            ) : null}
            {experiment.readouts?.length ? (
              <div className="mt-3">
                <p className="text-[11px] font-medium uppercase tracking-[0.08em] text-[var(--lt-muted)]">
                  重点观察
                </p>
                <div className="mt-1.5">
                  <Chips items={experiment.readouts} />
                </div>
              </div>
            ) : null}
          </section>

          {experiment.misconceptions?.length ? (
            <section className="lt-card p-4">
              <h2 className="flex items-center gap-2 text-[13px] font-semibold text-[var(--lt-ink)]">
                <AlertTriangle size={15} strokeWidth={1.9} className="text-[#b87f1c]" />
                容易想错的地方
              </h2>
              <ul className="mt-2.5 space-y-2 text-[12.5px] leading-relaxed text-[var(--lt-ink-2)]">
                {experiment.misconceptions.map((item) => (
                  <li key={item} className="flex gap-2">
                    <span className="mt-[7px] h-1.5 w-1.5 flex-none rounded-full bg-[#b87f1c]" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}

          {experiment.textbook_refs?.length ? (
            <section className="lt-card p-4">
              <h2 className="flex items-center gap-2 text-[13px] font-semibold text-[var(--lt-ink)]">
                <BookOpen size={15} strokeWidth={1.9} className="text-[var(--lt-teal)]" />
                对应课本
              </h2>
              <div className="mt-2.5">
                <Chips items={experiment.textbook_refs} />
              </div>
            </section>
          ) : null}

          <section className="lt-card p-4">
            <h2 className="flex items-center gap-2 text-[13px] font-semibold text-[var(--lt-ink)]">
              <FlaskConical size={15} strokeWidth={1.9} className="text-[var(--lt-muted)]" />
              模型说明
            </h2>
            <dl className="mt-2.5 space-y-1.5 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
              {experiment.model ? (
                <div className="flex gap-2">
                  <dt className="flex-none font-medium text-[var(--lt-ink-2)]">模型</dt>
                  <dd className="min-w-0 break-words">{experiment.model}</dd>
                </div>
              ) : null}
              {experiment.license ? (
                <div className="flex gap-2">
                  <dt className="flex-none font-medium text-[var(--lt-ink-2)]">许可</dt>
                  <dd className="min-w-0 break-words">{experiment.license}</dd>
                </div>
              ) : null}
              {experiment.attribution ? (
                <div className="flex gap-2">
                  <dt className="flex-none font-medium text-[var(--lt-ink-2)]">来源</dt>
                  <dd className="min-w-0 break-words">{experiment.attribution}</dd>
                </div>
              ) : null}
            </dl>
            <Link
              href="/tutor/experiments"
              className="lt-link mt-3 inline-flex items-center gap-1 text-[12px] text-[var(--lt-coral)]"
            >
              换一个实验 <ArrowRight size={13} />
            </Link>
          </section>
        </aside>
      </div>
    </div>
  );
}

export default function ExperimentDetailPage() {
  const flags = useFeatureFlags();
  if (!flags.tutorExperiments) {
    return (
      <FeatureDisabled
        title="做实验入口已隐藏"
        description="当前为本地精简模式，已关闭做实验入口；解题、错题本与视频课件能力不受影响。如需恢复，可在本机配置 linkey_features.json 开启 tutor_experiments。"
      />
    );
  }
  return <ExperimentDetailInner />;
}

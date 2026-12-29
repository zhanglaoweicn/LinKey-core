"use client";
import OfflinePilot from "@/components/tutor/OfflinePilot";
/**
 * 知识点微课库（2026-12-14）：按学科/年级列出知识点，已有课件的可直接播放。
 * 数据来自 /api/knowledge-cards/library（本地知识卡 + 云端/本地课件可用性）。
 */

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { useRouter } from "next/navigation";
import { BookOpen, FlaskConical, Play, Search, Sparkles } from "lucide-react";
import { apiFetch } from "@/shared/api/client";
import ContentTabs from "@/components/tutor/ContentTabs";
import FeatureDisabled from "@/components/tutor/FeatureDisabled";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import { useKnowledgeSyncVersion } from "@/hooks/useKnowledgeSyncVersion";

interface LessonRef {
  lesson_id: string;
  turn_id: string;
  duration_s: number;
  source: "cloud" | "local";
}

interface Point {
  id: string;
  title: string;
  subject: string;
  grade: string;
  chapter?: string;
  lesson?: LessonRef | null;
}

interface Group {
  subject: string;
  grade: string;
  total: number;
  covered: number;
  items: Point[];
}

interface Library {
  total: number;
  covered: number;
  returned: number;
  groups: Group[];
}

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

function fmtDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

const CN_NUM: Record<string, number> = {
  一: 1, 二: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9, 十: 10,
};

/** 年级排序（与后端 /api/knowledge-cards/library 一致）：初中按册次，
 *  再必修，再选择性必修，避免字面序把“九年级”排到“八年级”前面。 */
function gradeSortKey(grade: string): [number, number, string] {
  const text = String(grade || "").trim();
  const junior = text.match(/^([一二三四五六七八九])年级\s*(上|下|全)?$/);
  if (junior) {
    const semesters: Record<string, number> = { 上: 0, 下: 1, 全: 0.5 };
    return [0, CN_NUM[junior[1]] * 2 + (semesters[junior[2] || "上"] ?? 0), text];
  }
  const book = text.match(/^(选择性必修|必修)\s*第?\s*([0-9一二三四五六七八九十]+)\s*(.*)$/);
  if (book) {
    const prefix = book[1] === "选择性必修" ? 200 : 100;
    const num = /^\d+$/.test(book[2]) ? Number(book[2]) : (CN_NUM[book[2]] ?? 99);
    return [1, prefix + num, text];
  }
  return [2, 0, text];
}

function KnowledgeLessonsPageInner() {
  const router = useRouter();
  const featureFlags = useFeatureFlags();
  const [data, setData] = useState<Library | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [subject, setSubject] = useState("");
  const [grade, setGrade] = useState("");
  const [query, setQuery] = useState("");
  const [onlyWithLessons, setOnlyWithLessons] = useState(true);
  const [reloadKey, setReloadKey] = useState(0);
  const syncVersion = useKnowledgeSyncVersion();

  useEffect(() => {
    let alive = true;
    // loading 初值就是 true；不要在 effect 里同步 setState（会触发级联渲染）。
    apiFetch("/api/knowledge-cards/library?only_with_lessons=false")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((d: Library) => {
        if (!alive) return;
        setData(d);
        setError("");
      })
      .catch((err: unknown) => {
        if (alive) setError(err instanceof Error ? err.message : "知识点加载失败");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [reloadKey, syncVersion]);

  // 微课发布不改变知识快照版本；页面可见时定时刷新课件可用性，回到窗口时也刷新。
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState === "visible") setReloadKey((n) => n + 1);
    };
    const timer = window.setInterval(refresh, 15000);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, []);

  const grades = useMemo(() => {
    const seen = new Set<string>();
    for (const g of data?.groups ?? []) {
      // 选了学科后只列该学科实际拥有的年级，避免出现生物“分子与细胞”这类空筛选项。
      if (subject && g.subject !== subject) continue;
      if (g.grade) seen.add(g.grade);
    }
    return Array.from(seen).sort((a, b) => {
      const ka = gradeSortKey(a);
      const kb = gradeSortKey(b);
      return ka[0] - kb[0] || ka[1] - kb[1] || ka[2].localeCompare(kb[2], "zh");
    });
  }, [data, subject]);

  const groups = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (data?.groups ?? [])
      .filter((g) => !subject || g.subject === subject)
      .filter((g) => !grade || g.grade === grade)
      .map((g) => ({
        ...g,
        items: g.items.filter((p) => {
          if (onlyWithLessons && !p.lesson) return false;
          if (q && !String(p.title || "").toLowerCase().includes(q)) return false;
          return true;
        }),
      }))
      .filter((g) => g.items.length > 0);
  }, [data, subject, grade, query, onlyWithLessons]);

  const shown = groups.reduce((n, g) => n + g.items.length, 0);

  return (
    <div className="lt-page lt-scroll">
      <ContentTabs />
      <header className="lt-page-head">
        <div>
          <p className="lt-eyebrow">学习内容</p>
          <h1 className="lt-h1 mt-1">知识点微课</h1>
          <p className="lt-sub">搜知识点或选年级。标着「待生成」的微课暂时不能播放，可以先打开知识卡。</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {data ? (
            <span className="lt-chip lt-chip-lg" data-tone="teal">
              {data.covered} / {data.total} 已有课件
            </span>
          ) : null}
          {featureFlags.tutorExperiments ? (
            <Link href="/tutor/experiments" className="lt-btn lt-btn-soft lt-btn-sm">
              <FlaskConical size={13} strokeWidth={1.9} />
              做实验
            </Link>
          ) : null}
        </div>
      </header>
      <OfflinePilot />

      <div className="lt-seg self-start">
        <button type="button" className="lt-seg-btn" aria-pressed>
          知识点微课{data ? ` ${data.covered}/${data.total}` : ""}
        </button>
        {featureFlags.problemVideoLessonUi ? (
          <Link href="/tutor/courseware" className="lt-seg-btn">
            题目课件 →
          </Link>
        ) : null}
      </div>

      <div className="flex flex-wrap items-center gap-2.5">
        <div className="lt-seg">
          {SUBJECTS.map((s) => (
            <button
              key={s.id || "all"}
              type="button"
              className="lt-seg-btn"
              aria-pressed={subject === s.id}
              onClick={() => {
                setSubject(s.id);
                setGrade("");
              }}
            >
              {s.label}
            </button>
          ))}
        </div>

        <select
          value={grade}
          onChange={(e) => setGrade(e.target.value)}
          aria-label="按年级筛选"
          className="h-[36px] rounded-full border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 text-[12.5px] text-[var(--lt-ink-2)] outline-none focus:border-[rgba(225,91,56,0.45)]"
        >
          <option value="">全部年级</option>
          {grades.map((g) => (
            <option key={g} value={g}>
              {g}
            </option>
          ))}
        </select>

        <label className="inline-flex items-center gap-1.5 text-[12.5px] text-[var(--lt-muted)]">
          <input
            type="checkbox"
            checked={onlyWithLessons}
            onChange={(e) => setOnlyWithLessons(e.target.checked)}
            className="accent-[var(--lt-coral)]"
          />
          只看有课
        </label>

        <div className="lt-search ml-auto w-full max-w-[280px]">
          <Search size={14} strokeWidth={1.9} />
          <input data-voice="off"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="搜知识点…"
            aria-label="搜索知识点"
          />
        </div>
        <TutorInputAssist
          compact
          showPhoto={false}
          showImport={false}
          onText={(text) => setQuery(text)}
        />
      </div>

      {loading ? (
        <div className="lt-empty">
          <span className="lt-empty-icon"><BookOpen size={22} /></span>
          <div>正在加载知识点…</div>
          <p className="text-[12px] text-[var(--lt-muted)]">正在整理当前学段的微课清单。</p>
        </div>
      ) : error ? (
        <div className="lt-empty">
          <span className="lt-empty-icon"><BookOpen size={22} /></span>
          <div>知识点加载失败</div>
          <p className="text-[12px] text-[var(--lt-muted)]">{error}</p>
          <button
            type="button"
            onClick={() => {
              setLoading(true);
              setError("");
              setReloadKey((n) => n + 1);
            }}
            className="lt-btn lt-btn-primary lt-btn-sm mt-1"
          >
            重试
          </button>
        </div>
      ) : shown === 0 ? (
        <div className="lt-empty">
          <span className="lt-empty-icon"><BookOpen size={22} /></span>
          <div>这个范围还没有可看的微课</div>
          <p className="text-[12px] text-[var(--lt-muted)]">取消「只看有课」就能看知识卡，也可以换一个学科或年级。</p>
          <button
            type="button"
            onClick={() => setOnlyWithLessons(false)}
            className="lt-btn lt-btn-primary lt-btn-sm mt-1"
          >
            显示全部知识点
          </button>
        </div>
      ) : (
        <div className="space-y-5">
          {groups.map((g) => (
            <section key={`${g.subject}-${g.grade}`}>
              <div className="lt-section-head mb-2">
                <h2 className="lt-section-title">
                  {SUBJECT_LABELS[g.subject] || g.subject} · {g.grade || "未分年级"}
                </h2>
                <span className="text-[12px] text-[var(--lt-muted)]">
                  {g.covered}/{g.total} 已有课
                </span>
              </div>
              <div className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
                {g.items.map((p) => {
                  const lesson = p.lesson;
                  return (
                    <div
                      key={p.id}
                      className={`group relative flex min-h-[84px] flex-col items-start rounded-2xl border px-3.5 py-3 text-left transition-all ${
                        lesson
                          ? "lt-card-hover border-[var(--lt-line)] bg-[var(--lt-surface)] shadow-[var(--lt-shadow)]"
                          : "border-dashed border-[var(--lt-line)] bg-[var(--lt-surface-2)]/60"
                      }`}
                    >
                      <Link
                        href={`/tutor/kp/${encodeURIComponent(p.id)}`}
                        className="absolute right-3 top-2.5 text-[12px] font-medium text-[var(--lt-muted)] transition-colors hover:text-[var(--lt-coral)]"
                      >
                        详情
                      </Link>
                      <button
                        type="button"
                        disabled={!lesson}
                        onClick={() => {
                          if (!lesson) return;
                          router.push(
                            `/tutor/courseware/player?turn=${encodeURIComponent(lesson.turn_id)}`,
                          );
                        }}
                        className="flex w-full flex-col items-start text-left disabled:cursor-default"
                      >
                        <span className="line-clamp-2 pr-12 text-[13px] font-medium leading-snug">
                          {p.title || p.id}
                        </span>
                        <span className="mt-2 flex w-full items-center gap-2 text-[12px] text-[var(--lt-muted)]">
                          {p.chapter ? <span className="truncate">{p.chapter}</span> : null}
                          <span className="ml-auto flex shrink-0 items-center gap-1">
                            {lesson ? (
                              <>
                                <Play className="h-3 w-3 text-[var(--lt-coral)]" />
                                {lesson.duration_s ? fmtDuration(lesson.duration_s) : "播放"}
                              </>
                            ) : (
                              <>
                                <Sparkles className="h-3 w-3" />
                                待生成
                              </>
                            )}
                          </span>
                        </span>
                      </button>
                    </div>
                  );
                })}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}

export default function KnowledgeLessonsPage() {
  const flags = useFeatureFlags();
  if (!flags.knowledgeMicroLessons) {
    return (
      <FeatureDisabled
        title="知识点微课入口已隐藏"
        description="当前为本地精简模式，已关闭知识点微课入口；知识卡检索、解题与本地题目课件生成能力不受影响。如需恢复，可在本机配置 linkey_features.json 开启 knowledge_micro_lessons。"
      />
    );
  }
  return <KnowledgeLessonsPageInner />;
}

"use client";
import OfflinePilot from "@/components/tutor/OfflinePilot";
/**
 * 知识点详情页（2026-12-14）。
 *
 * 参考企业知识库 Wiki 的"知识点主页"结构，把已有的分散能力收拢到一页：
 * 核心概念（知识卡 definition/key_points）、相关微课、先修/后续知识点、
 * 相关错题、去问林老师。
 *
 * 路由参数 [id] 兼容三种取值：kgraph 节点 id（biology-001）、知识卡 id、
 * 以及错题本里的知识点标签（如「方程与不等式」——按节点名/章节匹配）。
 */

import { useEffect, useMemo, useState } from "react";
import {LearningPanel,type Learning} from "@/components/homework/TodayReview";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowRight,
  BookOpen,
  CheckCircle2,
  FlaskConical,
  Loader2,
  Play,
  Sparkles,
  XCircle,
} from "lucide-react";
import { apiFetch } from "@/shared/api/client";
import ContentTabs from "@/components/tutor/ContentTabs";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import {StarCard} from "@/components/tutor/CardShelf";
import { setPendingPromptPayload } from "@/lib/pending-prompt";
import { applySolveMode } from "@/lib/solve-modes";
import { listMistakes, type MistakeEntry } from "@/lib/homework-api";
import LessonInteractiveFigure from "@/components/video-lesson/LessonInteractiveFigure";
import {
  fetchLessonContext,
  type LessonContextPayload,
} from "@/lib/lesson-context-api";
import { useKnowledgeSyncVersion } from "@/hooks/useKnowledgeSyncVersion";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";

// 与知识地图保持同一套学科配色/名称（见 components/knowledge/KnowledgeMap.tsx）。
const SUBJECT_LABELS: Record<string, string> = {
  math: "数学",
  physics: "物理",
  chemistry: "化学",
  biology: "生物",
  geography: "地理", science: "科学", chinese: "语文", english: "英语",
};
const SUBJECT_COLORS: Record<string, string> = {
  math: "#3b82f6",
  physics: "#f59e0b",
  chemistry: "#10b981",
  biology: "#8b5cf6",
  geography: "#14b8a6", science: "#0284c7", chinese: "#be5252", english: "#7c3aed",
};

interface KpNode {
  id: string;
  name: string;
  subject: string;
  stage: string;
  grade: string;
  chapter?: string;
  exam_weight?: number;
  card_id?: string;
}

interface KpGraph {
  nodes: KpNode[];
  edges: { source: string; target: string; strength?: string }[];
}

interface KpLesson {
  lesson_id: string;
  turn_id: string;
  duration_s: number;
  source: "cloud" | "local";
}

interface KpPoint {
  id: string;
  title: string;
  subject: string;
  grade: string;
  chapter?: string;
  definition_hint?: string;
  prerequisites?: string[];
  lesson?: KpLesson | null;
}

interface KpCrosswalk {
  group_id?: string;
  role?: "old" | "new";
  old?: { id: string; title: string; subject?: string; grade?: string };
  new_points?: Array<{ id: string; title: string; subject?: string; grade?: string }>;
  total_points?: number;
}

interface KpEvidence {
  field?: string;
  book_id?: string;
  section_id?: string;
  page?: number | null;
  book_title?: string;
  chapter_title?: string;
  section_title?: string;
  quote?: string;
  anchor_type?: string;
  alignment?: string;
  review?: string;
}

interface KpCard {
  learning?: Learning;
  id: string;
  title: string;
  definition?: string;
  key_points?: string[];
  prerequisites?: string[];
  common_mistakes?: { wrong: string; why?: string; fix?: string }[];
  evidence?: KpEvidence[];
  crosswalk?: KpCrosswalk;
}

interface LibraryPayload {
  groups: { items: KpPoint[] }[];
}

/** apiFetch 返回 Response；这里统一成"成功拿 JSON、失败拿 null"。 */
async function loadJson<T>(url: string): Promise<T | null> {
  try {
    const res = await apiFetch(url);
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

function fmtDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export default function KnowledgePointPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const { activeProfile } = useTutorProfile();
  const rawParam = String(params?.id ?? "");
  let rawId = rawParam;
  try {
    rawId = decodeURIComponent(rawParam);
  } catch {
    rawId = rawParam;
  }

  // 详情按 key（学段|参数）整体落一个 state：换知识点时旧数据自然失效，
  // 也就不需要在 effect 里同步 setState 清场（React 编译器规则禁止）。
  const [detail, setDetail] = useState<{
    key: string;
    node: KpNode | null;
    graph: KpGraph | null;
    points: KpPoint[];
    point: KpPoint | null;
    error: string;
  } | null>(null);
  const [card, setCard] = useState<{ key: string; card: KpCard } | null>(null);
  const [related, setRelated] = useState<{ key: string; list: MistakeEntry[] } | null>(null);
  const [context, setContext] = useState<{
    key: string;
    data: LessonContextPayload | null;
  } | null>(null);
  const syncVersion = useKnowledgeSyncVersion();
  const featureFlags = useFeatureFlags();

  const stage =
    activeProfile.grade_band === "junior"
      ? "junior"
      : activeProfile.grade_band === "senior_high"
        ? "senior"
        : "";

  const detailKey = `${stage}|${rawId}`;
  const loading = !detail || detail.key !== detailKey;
  const view = detail && detail.key === detailKey ? detail : null;
  const graph = view?.graph ?? null;
  const points = view?.points ?? [];
  const point = view?.point ?? null;
  const error = view?.error ?? "";

  useEffect(() => {
    let alive = true;
    // kgraph 提供先修关系（601 个节点的子集）；library 提供全部 689 个知识点
    // （含微课卡与 definition_hint）。两者 id 体系一致，但 kgraph 不一定收录，
    // 所以 library 命中也要能独立成页。
    // with_edges=false：孤立知识点（还没进先修链）也要能打开详情。
    void Promise.all([
      loadJson<KpGraph>(`/api/kgraph?stage=${encodeURIComponent(stage)}&with_edges=false`),
      featureFlags.knowledgeMicroLessons
        ? loadJson<LibraryPayload>("/api/knowledge-cards/library?only_with_lessons=false")
        : Promise.resolve(null),
    ])
      .then(([graphPayload, libraryPayload]) => {
        if (!alive) return;
        const libraryPoints = (libraryPayload?.groups ?? []).flatMap(
          (group) => group.items,
        );
        const pointById = new Map(libraryPoints.map((item) => [item.id, item]));

        // kgraph 节点优先（有考点权重）；否则从微课库反推节点信息。
        const graphNode =
          graphPayload?.nodes.find((item) => item.id === rawId) ??
          graphPayload?.nodes.find((item) => item.name === rawId) ??
          graphPayload?.nodes.find((item) => item.chapter === rawId) ??
          null;
        const libraryPoint =
          pointById.get(rawId) ??
          libraryPoints.find(
            (item) =>
              (item.title || "").split("：")[0]?.trim() === rawId ||
              item.chapter === rawId,
          ) ??
          null;
        const node: KpNode | null = graphNode
          ? graphNode
          : libraryPoint
            ? {
                id: libraryPoint.id,
                name: (libraryPoint.title || "").split("：")[0]?.trim() || libraryPoint.title || libraryPoint.id,
                subject: libraryPoint.subject,
                stage: "",
                grade: libraryPoint.grade,
                chapter: libraryPoint.chapter,
                card_id: libraryPoint.id,
              }
            : null;
        if (!node) {
          setDetail({
            key: detailKey,
            node: null,
            graph: graphPayload,
            points: libraryPoints,
            point: null,
            error: "当前学段里没找到这个知识点。请检查学习档案里的学段，再回知识地图查找。",
          });
          return;
        }
        const matched = pointById.get(node.id) ?? pointById.get(node.card_id ?? "") ?? null;
        setDetail({
          key: detailKey,
          node,
          graph: graphPayload,
          points: libraryPoints,
          point: matched ?? (libraryPoint ?? null),
          error: "",
        });
      })
      .catch(() => {
        if (alive) {
          setDetail({
            key: detailKey,
            node: null,
            graph: null,
            points: [],
            point: null,
            error: "知识图谱加载失败，请稍后重试。",
          });
        }
      });

    return () => {
      alive = false;
    };
  }, [detailKey, stage, rawId, syncVersion, featureFlags.knowledgeMicroLessons]);

  const node = view?.node ?? null;
  const cardId = node?.card_id || node?.id || "";
  const titleHead = useMemo(() => {
    const title = point?.title || "";
    const head = title.split("：")[0]?.trim();
    return head || node?.name || "";
  }, [point, node]);

  // 只有 key 匹配的卡片/错题才参与渲染，换知识点时旧数据不会闪现。
  const shownCard = card && card.key === cardId ? card.card : null;
  const relatedList = related && related.key === detailKey ? related.list : null;
  const shownContext = context && context.key === detailKey ? context.data : null;
  const currentOutlineItem = useMemo(() => {
    if (!shownContext) return null;
    for (const group of shownContext.outline) {
      const hit = group.items.find(
        (item) => item.id === cardId || item.id === node?.id,
      );
      if (hit) return hit;
    }
    return null;
  }, [shownContext, cardId, node?.id]);
  const crosswalkCardIds = useMemo(() => {
    const cw = shownCard?.crosswalk;
    if (!cw?.old?.id) return [] as string[];
    return [cw.old.id, ...(cw.new_points ?? []).map((item) => item.id)];
  }, [shownCard]);

  // 核心概念取自知识卡全文；卡片加载失败时退回索引里的 definition_hint。
  useEffect(() => {
    if (!node || loading) return;
    let alive = true;
    void loadJson<{ found?: boolean; card?: KpCard; crosswalk?: KpCrosswalk }>(
      `/api/knowledge-cards/${encodeURIComponent(cardId)}`,
    )
      .then((payload) => {
        if (!alive) return;
        if (payload?.found && payload.card) {
          setCard({
            key: cardId,
            card: {
              ...payload.card,
              crosswalk: payload.crosswalk ?? payload.card.crosswalk,
            },
          });
        }
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [node, cardId, loading, syncVersion]);

  // 知识点上下文：本知识点题目视频、微课观看状态、同章节课程（2026-12-16）。
  useEffect(() => {
    if (!node || loading) return;
    let alive = true;
    void fetchLessonContext({
      cardId: cardId || node.id,
      childId: activeProfile?.id || "default",
    }).then((data) => {
      if (alive) setContext({ key: detailKey, data });
    });
    return () => {
      alive = false;
    };
  }, [node, cardId, loading, detailKey, activeProfile?.id, syncVersion]);

  // 云端微课发布不改变知识快照版本；页面可见时静默刷新知识点库的课件可用性，
  // 让新发布微课在本页“相关微课”里及时出现，不打断已加载的知识卡内容。
  useEffect(() => {
    if (!node || loading || !featureFlags.knowledgeMicroLessons) return;
    let alive = true;
    const refreshLibrary = () => {
      if (document.visibilityState !== "visible") return;
      void loadJson<LibraryPayload>("/api/knowledge-cards/library?only_with_lessons=false")
        .then((libraryPayload) => {
          if (!alive || !libraryPayload) return;
          const freshPoints = (libraryPayload.groups ?? []).flatMap((group) => group.items);
          const pointById = new Map(freshPoints.map((item) => [item.id, item]));
          const matched =
            pointById.get(node.id) ?? pointById.get(node.card_id ?? "") ?? null;
          setDetail((prev) => {
            if (!prev || prev.key !== detailKey) return prev;
            return { ...prev, points: freshPoints, point: matched ?? prev.point };
          });
        })
        .catch(() => {});
    };
    const timer = window.setInterval(refreshLibrary, 15000);
    window.addEventListener("focus", refreshLibrary);
    document.addEventListener("visibilitychange", refreshLibrary);
    return () => {
      alive = false;
      window.clearInterval(timer);
      window.removeEventListener("focus", refreshLibrary);
      document.removeEventListener("visibilitychange", refreshLibrary);
    };
  }, [node, loading, detailKey, featureFlags.knowledgeMicroLessons]);

  // 相关错题：错题台账没有 kp id，用知识点名/章节/标题头与标签求交。
  useEffect(() => {
    if (!node || loading) return;
    let alive = true;
    void listMistakes(activeProfile.id)
      .then((list) => {
        if (!alive) return;
        const keys = [node.name, node.chapter, titleHead]
          .filter((key): key is string => Boolean(key))
          .map((key) => key.trim());
        const matched = list.filter((mistake) => {
          if (
            mistake.card_id &&
            (mistake.card_id === node.card_id || crosswalkCardIds.includes(mistake.card_id))
          ) {
            return true;
          }
          const tags = (mistake.knowledge_points ?? []).map((tag) => tag.trim());
          return tags.some(
            (tag) =>
              keys.some((key) => key && (tag === key || tag.includes(key) || key.includes(tag))),
          );
        });
        setRelated({ key: detailKey, list: matched });
      })
      .catch(() => {
        if (alive) setRelated({ key: detailKey, list: [] });
      });
    return () => {
      alive = false;
    };
  }, [node, titleHead, loading, activeProfile.id, crosswalkCardIds]);

  const relations = useMemo(() => {
    if (!node) return { parents: [], children: [] };
    if (graph) {
      const byId = new Map(graph.nodes.map((item) => [item.id, item]));
      if (byId.has(node.id)) {
        const parents = graph.edges
          .filter((edge) => edge.target === node.id)
          .map((edge) => byId.get(edge.source))
          .filter((item): item is KpNode => Boolean(item));
        const children = graph.edges
          .filter((edge) => edge.source === node.id)
          .map((edge) => byId.get(edge.target))
          .filter((item): item is KpNode => Boolean(item));
        if (parents.length > 0 || children.length > 0) return { parents, children };
      }
    }
    // kgraph 未收录（如 88 个新课标知识点）时退回微课库自带的 prerequisites。
    const toNode = (item: KpPoint): KpNode => ({
      id: item.id,
      name: (item.title || "").split("：")[0]?.trim() || item.title || item.id,
      subject: item.subject,
      stage: "",
      grade: item.grade,
      chapter: item.chapter,
      card_id: item.id,
    });
    const pointById = new Map(points.map((item) => [item.id, item]));
    const prereqIds = [
      ...(shownCard?.prerequisites ?? []),
      ...(point?.prerequisites ?? []),
    ];
    const parents = Array.from(new Set(prereqIds))
      .map((id) => pointById.get(id))
      .filter((item): item is KpPoint => Boolean(item))
      .map(toNode);
    const children = points
      .filter((item) => (item.prerequisites ?? []).includes(node.id))
      .map(toNode);
    return { parents, children };
  }, [graph, node, points, point, shownCard]);

  const definition = shownCard?.definition || point?.definition_hint || "";
  const keyPoints = shownCard?.key_points ?? [];
  const commonMistakes = (shownCard?.common_mistakes ?? []).slice(0, 3);
  const evidence = (shownCard?.evidence ?? [])
    .filter((item) => item && (item.quote || item.book_title || item.section_title))
    .slice(0, 6);
  const crosswalk = shownCard?.crosswalk ?? null;

  const askTeacher = () => {
    if (!node) return;
    const meta = [
      SUBJECT_LABELS[node.subject] || node.subject,
      node.grade,
      node.chapter,
    ]
      .filter(Boolean)
      .join(" · ");
    const prompt = `请讲讲「${node.name}」${meta ? `（${meta}）` : ""}。请讲清它的核心概念、它和前后知识的联系，再给一个典型例题和易错点。`;
    applySolveMode("deep_solve", prompt);
    setPendingPromptPayload({
      text: prompt,
      capability: "deep_solve",
      tools: [],
    });
    router.push("/tutor/chat");
  };

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[12.5px] text-[var(--muted-foreground)]">
        <Loader2 className="h-4 w-4 animate-spin" /> 正在打开知识点…
      </div>
    );
  }

  if (error || !node) {
    return (
      <div className="lt-page lt-page-narrow lt-scroll items-center justify-center">
        <ContentTabs />
        <div className="lt-empty">
          <span className="lt-empty-icon"><BookOpen size={22} /></span>
          <div className="text-[14px] font-semibold">没有找到这个知识点</div>
          <p className="max-w-[42ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">
            {error || "它可能不在当前学段的图谱里。"}
          </p>
          <Link href="/tutor/knowledge-map" className="lt-btn lt-btn-soft lt-btn-sm mt-1">
            回知识地图
          </Link>
        </div>
      </div>
    );
  }


  return (
    <div className="lt-page lt-scroll">
      <ContentTabs />

      <header className="lt-page-head">
        <div className="min-w-0">
          <Link className="lt-link" href="/tutor/knowledge-map">← 返回知识卡目录</Link>
          <h1 className="lt-h1 mt-1">{node.name}</h1>
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
            <span
              className="lt-chip"
              data-tone="neutral"
              style={{ color: SUBJECT_COLORS[node.subject] || "#64748b" }}
            >
              {SUBJECT_LABELS[node.subject] || node.subject}
              {node.grade ? ` · ${node.grade}` : ""}
            </span>
            {node.chapter ? (
              <span className="lt-chip" data-tone="neutral">{node.chapter}</span>
            ) : null}
            {node.exam_weight ? (
              <span className="lt-chip" data-tone="amber">考点权重 {node.exam_weight}</span>
            ) : null}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StarCard key={activeProfile.id} owner={activeProfile.id} card={{id:cardId,title:node.name,grade:node.grade||"",chapter:node.chapter||""}}/>
          {featureFlags.tutorExperiments && shownContext?.interactive_figure ? (
            <Link
              href={`/tutor/experiments/${encodeURIComponent(shownContext.interactive_figure.id)}`}
              className="lt-btn lt-btn-soft"
            >
              <FlaskConical size={14} strokeWidth={2} />
              做实验
            </Link>
          ) : null}
          <button type="button" onClick={askTeacher} className="lt-btn lt-btn-primary">
            <Sparkles size={14} strokeWidth={2.2} />
            去问林老师
          </button>
        </div>
      </header>
      {definition || keyPoints.length > 0 ? (
        <section className="lt-card p-4">
          <h2 className="lt-section-title"><BookOpen size={15} /> 核心概念</h2>
          {definition ? (
            <p className="mt-2 text-[16px] leading-relaxed text-[var(--lt-ink-2)]">{definition}</p>
          ) : null}
          {keyPoints.length > 0 ? (
            <ul className="mt-3 space-y-1.5">
              {keyPoints.filter(k=>k.trim()!==definition?.trim()).slice(0, 5).map((item) => (
                <li key={item} className="flex gap-2 text-[12.5px] leading-relaxed text-[var(--lt-muted)]">
                  <span className="mt-[7px] h-1.5 w-1.5 flex-none rounded-full bg-[var(--lt-coral)]" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      ) : null}

      <OfflinePilot cardId={cardId} />

      {shownCard?.learning && <LearningPanel key={cardId+":"+activeProfile.id} data={shownCard.learning} owner={activeProfile.id} id={cardId}/>}
      {evidence.length > 0 ? (
        <section className="lt-card p-4">
          <h2 className="lt-section-title"><BookOpen size={15} /> 教材依据</h2>
          <p className="mt-1 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
            来自本机教材映射与引文，供学习参考；具体以教材和老师讲解为准。
          </p>
          <ul className="mt-2 space-y-2.5">
            {evidence.map((item, index) => (
              <li
                key={`${item.book_id || ""}-${item.section_id || ""}-${index}`}
                className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)]/60 p-3"
              >
                {item.quote ? (
                  <p className="text-[12.5px] leading-relaxed text-[var(--lt-ink-2)]">
                    “{item.quote}”
                  </p>
                ) : null}
                <p className="mt-1 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
                  {[item.book_title, item.section_title, item.page ? `p.${item.page}` : ""]
                    .filter(Boolean)
                    .join(" · ") || item.book_id || item.section_id || "教材映射"}
                </p>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {featureFlags.knowledgeMicroLessons ? (
      <section className="lt-card p-4">
        <h2 className="lt-section-title"><Play size={15} /> 相关微课</h2>
        {point?.lesson ? (
          <Link
            href={`/tutor/courseware/player?turn=${encodeURIComponent(point.lesson.turn_id)}`}
            className="mt-3 flex items-center gap-3 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)]/60 px-3 py-3 transition-colors hover:border-[var(--lt-coral)]/60"
          >
            <span className="grid h-9 w-9 flex-none place-items-center rounded-full bg-[var(--lt-coral)] text-white">
              <Play size={14} />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[13px] font-medium text-[var(--lt-ink)]">
                {point.title || node.name}
              </span>
              <span className="mt-0.5 flex items-center gap-1.5 text-[10.5px] text-[var(--lt-muted)]">
                {point.lesson.duration_s ? <span>{fmtDuration(point.lesson.duration_s)}</span> : null}
                <span>{point.lesson.source === "cloud" ? "云端微课" : "本机微课"}</span>
                {currentOutlineItem?.completed ? (
                  <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-50 px-1.5 py-0.5 text-[9.5px] text-emerald-700">
                    <CheckCircle2 size={10} /> 已看
                  </span>
                ) : currentOutlineItem?.watched ? (
                  <span className="rounded-full bg-[var(--lt-surface-2)] px-1.5 py-0.5 text-[9.5px]">
                    看过
                  </span>
                ) : null}
              </span>
            </span>
            <ArrowRight size={14} className="flex-none text-[var(--lt-muted)]" />
          </Link>
        ) : (
          <div className="mt-3 rounded-xl border border-dashed border-[var(--lt-line)] bg-[var(--lt-surface-2)]/60 px-3 py-3 text-[12px] text-[var(--lt-muted)]">
            这个知识点还没有微课。
            <Link href="/tutor/knowledge-lessons" className="ml-1 text-[var(--lt-coral)] hover:underline">
              去微课库看看 →
            </Link>
          </div>
        )}
      </section>
      ) : null}

      {featureFlags.tutorExperiments && shownContext?.interactive_figure ? (
        <LessonInteractiveFigure
          figure={shownContext.interactive_figure}
          className=""
        />
      ) : null}

      {featureFlags.problemVideoLessonUi && shownContext && shownContext.questions.length > 0 ? (
        <section className="lt-card p-4">
          <div className="lt-section-head">
            <h2 className="lt-section-title"><Play size={15} /> 本知识点题目</h2>
            <span className="text-[10.5px] text-[var(--lt-muted)]">
              共 {shownContext.questions.length} 道
            </span>
          </div>
          <p className="mt-1 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
            来自你生成过的题目课件；点开直接看这道题的讲解。
          </p>
          <ul className="mt-2 divide-y">
            {shownContext.questions.slice(0, 8).map((item) => (
              <li key={item.turn_id}>
                <Link
                  href={`/tutor/courseware/player?turn=${encodeURIComponent(item.turn_id)}`}
                  className="flex items-center gap-3 py-2.5 transition-colors hover:text-[var(--lt-coral)]"
                >
                  <span className="grid h-7 w-7 flex-none place-items-center rounded-full bg-[var(--lt-coral)]/10 text-[var(--lt-coral)]">
                    <Play size={12} />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="line-clamp-2 text-[12.5px] leading-snug text-[var(--lt-ink-2)]">
                      {item.question || item.title}
                    </span>
                    <span className="mt-0.5 flex items-center gap-1.5 text-[10.5px] text-[var(--lt-muted)]">
                      {item.question_type ? (
                        <span className="lt-chip" data-tone="neutral">{item.question_type}</span>
                      ) : null}
                      {item.duration_s > 0 ? <span>{fmtDuration(item.duration_s)}</span> : null}
                    </span>
                  </span>
                  <ArrowRight size={13} className="flex-none text-[var(--lt-muted)]" />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {!shownCard?.learning && (relations.parents.length > 0 || relations.children.length > 0) ? (
        <section className="grid gap-4 md:grid-cols-2">
          <div className="lt-card p-4">
            <h2 className="lt-section-title">先修知识点</h2>
            <p className="mt-1 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
              来自知识图谱与知识卡整理，供学习顺序参考；以教材和老师讲解为准。
            </p>
            <div className="mt-2 flex flex-col gap-1.5">
              {relations.parents.length > 0 ? (
                relations.parents.map((item) => (
                  <Link
                    key={item.id}
                    href={`/tutor/kp/${encodeURIComponent(item.id)}`}
                    className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-[12.5px] text-[var(--lt-ink-2)] transition-colors hover:bg-[var(--lt-surface-2)]"
                  >
                    <span
                      className="inline-block h-2 w-2 flex-none rounded-full"
                      style={{ background: SUBJECT_COLORS[item.subject] || "#64748b" }}
                    />
                    <span className="truncate">{item.name}</span>
                    <ArrowRight size={12} className="ml-auto flex-none text-[var(--lt-muted)]" />
                  </Link>
                ))
              ) : (
                <p className="text-[12px] text-[var(--lt-muted)]">这个知识点还没有整理出先修关系。</p>
              )}
            </div>
          </div>
          <div className="lt-card p-4">
            <h2 className="lt-section-title">后续知识点</h2>
            <div className="mt-2 flex flex-col gap-1.5">
              {relations.children.length > 0 ? (
                relations.children.map((item) => (
                  <Link
                    key={item.id}
                    href={`/tutor/kp/${encodeURIComponent(item.id)}`}
                    className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-[12.5px] text-[var(--lt-ink-2)] transition-colors hover:bg-[var(--lt-surface-2)]"
                  >
                    <span
                      className="inline-block h-2 w-2 flex-none rounded-full"
                      style={{ background: SUBJECT_COLORS[item.subject] || "#64748b" }}
                    />
                    <span className="truncate">{item.name}</span>
                    <ArrowRight size={12} className="ml-auto flex-none text-[var(--lt-muted)]" />
                  </Link>
                ))
              ) : (
                <p className="text-[12px] text-[var(--lt-muted)]">暂时还没有整理出以它为前置的后续知识点。</p>
              )}
            </div>
          </div>
        </section>
      ) : null}

      {crosswalk?.old && (crosswalk.new_points?.length ?? 0) > 0 ? (
        <section className="lt-card p-4">
          <h2 className="lt-section-title">新旧课程对应</h2>
          {crosswalk.role === "old" ? (
            <>
              <p className="mt-1 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
                旧版知识卡在新课标目录中细分为以下知识点，可按需进入更细的知识点页面。
              </p>
              <div className="mt-2 flex flex-col gap-1.5">
                {(crosswalk.new_points ?? []).map((item) => (
                  <Link
                    key={item.id}
                    href={`/tutor/kp/${encodeURIComponent(item.id)}`}
                    className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-[12.5px] text-[var(--lt-ink-2)] transition-colors hover:bg-[var(--lt-surface-2)]"
                  >
                    <span
                      className="inline-block h-2 w-2 flex-none rounded-full"
                      style={{ background: SUBJECT_COLORS[item.subject || ""] || "#64748b" }}
                    />
                    <span className="truncate">{item.title || item.id}</span>
                    <ArrowRight size={12} className="ml-auto flex-none text-[var(--lt-muted)]" />
                  </Link>
                ))}
              </div>
            </>
          ) : (
            <>
              <p className="mt-1 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
                本知识点属于新课标细分知识点，对应旧版知识卡：
              </p>
              <Link
                href={`/tutor/kp/${encodeURIComponent(crosswalk.old.id)}`}
                className="mt-2 flex items-center gap-2 rounded-lg px-2 py-1.5 text-[12.5px] text-[var(--lt-ink-2)] transition-colors hover:bg-[var(--lt-surface-2)]"
              >
                <span
                  className="inline-block h-2 w-2 flex-none rounded-full"
                  style={{ background: SUBJECT_COLORS[crosswalk.old.subject || ""] || "#64748b" }}
                />
                <span className="truncate">{crosswalk.old.title || crosswalk.old.id}</span>
                <ArrowRight size={12} className="ml-auto flex-none text-[var(--lt-muted)]" />
              </Link>
              {(crosswalk.total_points ?? 0) > 1 ? (
                <p className="mt-1.5 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
                  该旧版知识卡在新课标中细分为 {crosswalk.total_points} 个知识点，本条为其中之一。
                </p>
              ) : null}
            </>
          )}
        </section>
      ) : null}

      {commonMistakes.length > 0 ? (
        <section className="lt-card p-4">
          <h2 className="lt-section-title"><XCircle size={15} /> 常见错法</h2>
          <div className="mt-3 space-y-3">
            {commonMistakes.map((item, index) => (
              <div key={item.wrong} className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)]/60 p-3">
                <p className="text-[12.5px] font-medium text-[var(--lt-ink)]">
                  {index + 1}. 误：{item.wrong}
                </p>
                {item.why ? (
                  <p className="mt-1 text-[12px] leading-relaxed text-[var(--lt-muted)]">为什么：{item.why}</p>
                ) : null}
                {item.fix ? (
                  <p className="mt-1 text-[12px] leading-relaxed text-[var(--lt-ink-2)]">怎么办：{item.fix}</p>
                ) : null}
              </div>
            ))}
          </div>
        </section>
      ) : null}

      <section className="lt-card p-4">
        <div className="lt-section-head">
          <h2 className="lt-section-title">相关错题</h2>
          <Link href="/tutor/mistakes" className="lt-link">全部错题 →</Link>
        </div>
        {relatedList === null ? (
          <p className="text-[12px] text-[var(--lt-muted)]">正在翻错题本…</p>
        ) : relatedList.length === 0 ? (
          <p className="text-[12px] text-[var(--lt-muted)]">
            错题本里还没有挂在这个知识点上的题；讲完一道相关题会自动归进来。
          </p>
        ) : (
          <ul className="mt-2 divide-y">
            {relatedList.slice(0, 6).map((mistake) => (
              <li key={mistake.id} className="flex items-center gap-3 py-2.5">
                <span className="min-w-0 flex-1 truncate text-[12.5px] text-[var(--lt-ink-2)]">
                  {mistake.question_text}
                </span>
                <span
                  className="lt-chip flex-none"
                  data-tone={mistake.status === "active" ? "coral" : "green"}
                >
                  {mistake.status === "active" ? "待订正" : "已过关"}
                </span>
                <Link href="/tutor/training" className="lt-btn lt-btn-soft lt-btn-sm flex-none">
                  去复习
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

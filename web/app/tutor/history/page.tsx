"use client";
/**
 * LinkTutor · 历史对话（2026-11-20，2026-11-25 重做时间轴）。
 *
 * 改版去掉了上游会话侧栏后，学生仍需要回看以前问过的题和讲解过程。
 * 这里只列“普通讲题会话”：排除归档、学习会话和子线程；点开即回到
 * /tutor/chat/<id> 的完整消息流。
 *
 * 时间轴不是装饰：日期索引是跳转器。左侧（窄屏顶部）日期条可直接跳到
 * 某一天，滚动时高亮当前日期；搜索命中时显示命中的原句，避免只看到
 * 第一句话却不知道是哪条对话。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { History, Loader2, MessageSquareText, Search, X } from "lucide-react";
import {
  listSessions,
  searchSessions,
  type SessionSearchResult,
  type SessionSummary,
} from "@/lib/session-api";
import { isLearningSession } from "@/lib/navigation";
import { displaySessionTitle, mathToPlainTitle } from "@/lib/session-title";
import { visibleQuestionText } from "@/lib/visible-user-content";
import { scopedUrl } from "@/lib/workspace-scope";

type HistoryItem = SessionSummary & Partial<SessionSearchResult>;

interface DayGroup {
  key: string;
  sortTs: number;
  label: string;
  weekday: string;
  relative: string;
  shortLabel: string;
  items: HistoryItem[];
}

function listed(session: SessionSummary) {
  return (
    !session.preferences?.archived &&
    !session.preferences?.parent_session_id &&
    !isLearningSession(session)
  );
}

function startOfDay(date: Date): number {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
}

function dayInfo(ts: number, now = new Date()): Omit<DayGroup, "items"> {
  const date = new Date(ts * 1000);
  const year = date.getFullYear();
  const month = date.getMonth() + 1;
  const day = date.getDate();
  const key = `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
  const sameYear = year === now.getFullYear();
  const diff = Math.round(
    (startOfDay(now) - startOfDay(date)) / 86400000,
  );
  return {
    key,
    sortTs: startOfDay(date),
    label: sameYear ? `${month}月${day}日` : `${year}年${month}月${day}日`,
    weekday: ["周日", "周一", "周二", "周三", "周四", "周五", "周六"][date.getDay()],
    relative: diff === 0 ? "今天" : diff === 1 ? "昨天" : "",
    shortLabel: `${month}/${day}`,
  };
}

function timeLabel(ts: number): string {
  return new Date(ts * 1000).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
}

/**
 * 列表只回显学生发的第一句话，且完整显示（不截断、不折叠）。
 * 公式源码转成可读文本，避免卡片里出现 `\(a \times 3\)`。
 */
function firstMessageText(text: string): string {
  // 解题交接的提示词（“请一步一步讲这道题：…题目：…”）不是学生真正问的话；
  // 历史列表回显干净题面，避免每张卡都是同一段内部格式要求。
  return mathToPlainTitle(visibleQuestionText(text))
    .replace(/\r\n/g, "\n")
    .replace(/[ \t]+/g, " ")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/** 命中原句里把关键词标出来；按字面匹配，不解释正则。 */
function Highlighted({ text, query }: { text: string; query: string }) {
  const needle = query.trim().toLowerCase();
  if (!needle) return <>{text}</>;
  const haystack = text.toLowerCase();
  const parts: Array<{ text: string; hit: boolean }> = [];
  let start = 0;
  let at = haystack.indexOf(needle, start);
  while (at >= 0) {
    if (at > start) parts.push({ text: text.slice(start, at), hit: false });
    parts.push({ text: text.slice(at, at + needle.length), hit: true });
    start = at + needle.length;
    at = haystack.indexOf(needle, start);
  }
  if (start < text.length) parts.push({ text: text.slice(start), hit: false });
  return (
    <>
      {parts.map((part, index) =>
        part.hit ? (
          <mark
            key={index}
            className="rounded bg-[rgba(225,91,56,0.16)] px-0.5 text-inherit"
          >
            {part.text}
          </mark>
        ) : (
          <span key={index}>{part.text}</span>
        ),
      )}
    </>
  );
}

export default function TutorHistoryPage() {
  const router = useRouter();
  const pageRef = useRef<HTMLDivElement>(null);
  const sectionRefs = useRef<Record<string, HTMLElement | null>>({});
  const [items, setItems] = useState<HistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [activeKey, setActiveKey] = useState("");

  const load = useCallback(async (keyword = "") => {
    const clean = keyword.trim();
    setError("");
    setLoading(true);
    setAppliedQuery(clean);
    try {
      const list: HistoryItem[] = clean
        ? (await searchSessions(clean, 80, 0)).sessions
        : await listSessions(100, 0, { force: true });
      setItems(list.filter(listed));
    } catch {
      setItems([]);
      setError("历史对话读取失败，请稍后重试。");
    } finally {
      setLoading(false);
      setSearching(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const groups = useMemo(() => {
    const map = new Map<string, DayGroup>();
    for (const item of items) {
      const info = dayInfo(item.updated_at);
      const bucket = map.get(info.key);
      if (bucket) bucket.items.push(item);
      else map.set(info.key, { ...info, items: [item] });
    }
    const result = Array.from(map.values());
    for (const group of result) {
      group.items.sort((a, b) => b.updated_at - a.updated_at);
    }
    result.sort((a, b) => b.sortTs - a.sortTs);
    return result;
  }, [items]);

  // 只有跨天才显示日期索引：只有一天时，“时间轴”没有可跳转的信息。
  const showIndex = groups.length > 1;

  useEffect(() => {
    const root = pageRef.current;
    if (!root || groups.length === 0) return;
    setActiveKey(groups[0].key);

    const update = () => {
      const top = root.getBoundingClientRect().top;
      let current = groups[0].key;
      for (const group of groups) {
        const node = sectionRefs.current[group.key];
        if (!node) continue;
        if (node.getBoundingClientRect().top - top <= 96) current = group.key;
        else break;
      }
      setActiveKey(current);
    };

    update();
    root.addEventListener("scroll", update, { passive: true });
    return () => root.removeEventListener("scroll", update);
  }, [groups]);

  const jumpTo = useCallback((key: string) => {
    const node = sectionRefs.current[key];
    const page = pageRef.current;
    if (!node || !page) return;
    setActiveKey(key);
    // 直接滚 .lt-page（页面自己的滚动容器），比 scrollIntoView 更可控；
    // 留 10px 呼吸位，移动端吸顶日期条由 scroll-mt 负责。
    const top =
      node.getBoundingClientRect().top -
      page.getBoundingClientRect().top +
      page.scrollTop -
      10;
    page.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
  }, []);

  const open = (session: HistoryItem) => {
    router.push(
      scopedUrl(`/tutor/chat/${encodeURIComponent(session.session_id)}`),
    );
  };

  return (
    <div ref={pageRef} className="lt-page lt-page-narrow lt-scroll">
      <header className="lt-page-head">
        <div>
          <p className="lt-eyebrow">历史对话</p>
          <h1 className="lt-h1 mt-1">以前问过的题，都在这里</h1>
          <p className="lt-sub">
            {showIndex
              ? "按日期直接跳到某一天，或搜题目、知识点和当时说的话。"
              : "搜题目、知识点或当时说的话；点开一条，回到当时的提示和讲解。"}
          </p>
        </div>
      </header>

      <form
        className="relative"
        onSubmit={(event) => {
          event.preventDefault();
          setSearching(true);
          pageRef.current?.scrollTo({ top: 0, behavior: "smooth" });
          void load(query);
        }}
      >
        <Search
          size={14}
          className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--lt-muted)]"
        />
        <input data-voice="off"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="搜题目、知识点或当时说的话"
          className="h-10 w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] pl-9 pr-20 text-[13px] outline-none focus:border-[var(--lt-coral)]"
        />
        <div className="absolute right-1.5 top-1/2 flex -translate-y-1/2 items-center gap-1">
          {query ? (
            <button
              type="button"
              aria-label="清空搜索"
              onClick={() => {
                setQuery("");
                pageRef.current?.scrollTo({ top: 0, behavior: "smooth" });
                void load("");
              }}
              className="grid h-7 w-7 place-items-center rounded-lg text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]"
            >
              <X size={13} />
            </button>
          ) : null}
          <button
            type="submit"
            disabled={loading || searching}
            className="lt-btn lt-btn-soft lt-btn-sm disabled:opacity-50"
          >
            {searching ? "搜索中…" : "搜索"}
          </button>
        </div>
        <div className="mt-1.5 flex items-center gap-1.5">
          <TutorInputAssist
            compact
            showPhoto={false}
            showImport={false}
            onText={(text) => setQuery((prev) => `${prev}${prev ? " " : ""}${text}`)}
          />
        </div>
      </form>

      {!loading && items.length > 0 ? (
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-[var(--lt-muted)]">
          <span>
            {appliedQuery
              ? `“${appliedQuery}”找到 ${items.length} 条`
              : `共 ${items.length} 条对话`}
          </span>
          <span>
            {groups.length} 天
            {showIndex ? " · 可按日期跳转" : ""}
          </span>
        </div>
      ) : null}

      {error ? (
        <div className="rounded-xl border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">
          {error}
        </div>
      ) : null}

      {loading ? (
        <div className="flex items-center justify-center gap-2 py-10 text-[12.5px] text-[var(--lt-muted)]">
          <Loader2 size={15} className="animate-spin" /> 正在整理历史对话…
        </div>
      ) : items.length === 0 ? (
        <div className="lt-empty">
          <span className="lt-empty-icon"><History size={22} /></span>
          <div className="text-[14px] font-semibold">
            {appliedQuery ? "没找到这段对话，试试题目里的关键词" : "还没有历史对话"}
          </div>
          <p className="max-w-[42ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">
            {appliedQuery
              ? "换个题目里的关键词试试。"
              : "在“问一道题”里问过的问题会自动保存在这里。"}
          </p>
        </div>
      ) : (
        <div
          className={
            showIndex
              ? "grid gap-4 lg:grid-cols-[148px_minmax(0,1fr)] lg:items-start"
              : ""
          }
        >
          {showIndex ? (
            <aside className="sticky top-0 z-10 hidden self-start lg:block">
              <div className="rounded-2xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 shadow-[var(--lt-shadow)]">
                <p className="px-1.5 pb-1.5 text-[10px] font-semibold tracking-[0.12em] text-[var(--lt-muted)]">
                  按日期定位
                </p>
                <div className="lt-scroll max-h-[calc(100vh-250px)] space-y-1 overflow-y-auto">
                  {groups.map((group) => {
                    const active = group.key === activeKey;
                    return (
                      <button
                        key={group.key}
                        type="button"
                        title={`${group.label} ${group.weekday} · ${group.items.length} 条`}
                        onClick={() => jumpTo(group.key)}
                        className={`flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors ${
                          active
                            ? "bg-[rgba(225,91,56,0.10)] text-[var(--lt-coral)]"
                            : "text-[var(--lt-ink-2)] hover:bg-[var(--lt-surface-2)]"
                        }`}
                      >
                        <span className="w-[38px] shrink-0 text-[11.5px] font-semibold tabular-nums">
                          {group.shortLabel}
                        </span>
                        <span className="min-w-0 flex-1 whitespace-nowrap text-[10.5px] text-[var(--lt-muted)]">
                          {group.relative || group.weekday}
                        </span>
                        <span
                          className={`shrink-0 rounded-full px-1.5 py-px text-[10px] tabular-nums ${
                            active
                              ? "bg-[rgba(225,91,56,0.14)]"
                              : "bg-[var(--lt-surface-2)] text-[var(--lt-muted)]"
                          }`}
                        >
                          {group.items.length}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            </aside>
          ) : null}

          <div className="min-w-0">
            {showIndex ? (
              <div className="sticky top-0 z-20 -mx-1 mb-2 overflow-x-auto border-b border-[var(--lt-line)] bg-[var(--lt-bg)] px-1 py-1.5 lg:hidden">
                <div className="flex w-max gap-1.5">
                  {groups.map((group) => {
                    const active = group.key === activeKey;
                    return (
                      <button
                        key={group.key}
                        type="button"
                        onClick={() => jumpTo(group.key)}
                        className={`rounded-full border px-2.5 py-1 text-[11px] tabular-nums ${
                          active
                            ? "border-[var(--lt-coral)] bg-[rgba(225,91,56,0.10)] font-medium text-[var(--lt-coral)]"
                            : "border-[var(--lt-line)] bg-[var(--lt-surface)] text-[var(--lt-muted)]"
                        }`}
                      >
                        {group.shortLabel}
                        <span className="ml-1 opacity-70">{group.items.length}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            ) : null}

            <div className="space-y-0">
              {groups.map((group) => (
                <section
                  key={group.key}
                  ref={(node) => {
                    sectionRefs.current[group.key] = node;
                  }}
                  className="scroll-mt-14 pb-6 lg:scroll-mt-2"
                >
                  <div className="mb-2.5 flex flex-wrap items-center gap-2">
                    <h2 className="text-[13px] font-semibold text-[var(--lt-ink)]">
                      {group.label}
                    </h2>
                    <span className="text-[11px] text-[var(--lt-muted)]">
                      {group.weekday}
                    </span>
                    {group.relative ? (
                      <span className="rounded-full bg-[rgba(225,91,56,0.10)] px-1.5 py-px text-[10px] font-medium text-[var(--lt-coral)]">
                        {group.relative}
                      </span>
                    ) : null}
                    <span className="ml-auto rounded-full bg-[var(--lt-surface-2)] px-1.5 py-px text-[10px] font-medium text-[var(--lt-muted)]">
                      {group.items.length} 条
                    </span>
                  </div>

                  <div className="space-y-2">
                    {group.items.map((session) => {
                      const asked =
                        firstMessageText(session.first_message || "") ||
                        displaySessionTitle(session.title, session.message_count === 0 ? "还没有消息的对话" : "未命名对话");
                      const excerpt = firstMessageText(session.match_excerpt || "");
                      const showExcerpt =
                        Boolean(appliedQuery) &&
                        Boolean(excerpt) &&
                        excerpt !== asked;
                      return (
                        <button
                          key={session.session_id}
                          type="button"
                          onClick={() => open(session)}
                          className="lt-card lt-card-hover flex w-full items-start gap-3 p-3.5 text-left"
                        >
                          <span className="mt-0.5 grid h-8 w-8 flex-none place-items-center rounded-lg bg-[rgba(225,91,56,0.1)] text-[var(--lt-coral)]">
                            <MessageSquareText size={15} strokeWidth={1.9} />
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="flex items-center gap-2">
                              <span className="shrink-0 rounded-full bg-[var(--lt-surface-2)] px-1.5 py-px text-[10px] text-[var(--lt-muted)]">
                                {session.message_count} 条消息
                              </span>
                              <span className="shrink-0 text-[10.5px] tabular-nums text-[var(--lt-muted)]">
                                {timeLabel(session.updated_at)}
                              </span>
                            </span>
                            <span className="mt-1 block whitespace-pre-wrap break-words text-[13px] leading-relaxed text-[var(--lt-ink)]">
                              <Highlighted text={asked} query={appliedQuery} />
                            </span>
                            {showExcerpt ? (
                              <span className="mt-1.5 block rounded-md border border-[var(--lt-line-2)] bg-[var(--lt-surface-2)] px-2 py-1.5 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
                                <span className="mr-1.5 font-medium text-[var(--lt-coral)]">
                                  {session.match_role === "assistant"
                                    ? "讲解中命中"
                                    : "提问中命中"}
                                </span>
                                <Highlighted text={excerpt} query={appliedQuery} />
                              </span>
                            ) : null}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </section>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

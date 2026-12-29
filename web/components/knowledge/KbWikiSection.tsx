"use client";
/**
 * 教材库「摘要」页：参考 Wiki 的阅读结构，左边是资料索引树，中间是
 * 可追溯的摘要正文，底部回到来源文档，右侧抽屉查看历史版本。
 *
 * 后端按需生成（不阻塞入库），每个结论带来源片段编号；学生能看到
 * “依据第几段”，也能跳到相关知识点。生成结果缓存在 KB 的 wiki/ 下。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useTranslation } from "react-i18next";
import {
  BookOpen,
  ChevronDown,
  ChevronRight,
  FileText,
  Folder,
  FolderOpen,
  History,
  Loader2,
  RefreshCw,
  RotateCcw,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import {
  generateKbWiki,
  listKbWiki,
  restoreKbWiki,
  type WikiFile,
  type WikiList,
  type WikiPage,
} from "@/features/knowledge/api/wiki";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";

const MATERIAL_LABELS: Record<string, string> = {
  textbook: "教材",
  handout: "讲义",
  paper: "试卷",
  homework: "作业",
  other: "其他",
};

function materialLabel(kind?: string): string {
  return (kind && MATERIAL_LABELS[kind]) || "";
}

function fmtSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${bytes} B`;
}

function fmtTime(value?: string): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString();
}

function versionOf(page: WikiPage | undefined): number {
  return Number(page?.version || 1);
}

interface WikiNode {
  name: string;
  path: string;
  type: "file" | "folder";
  file?: WikiFile;
  children: WikiNode[];
}

function parentOf(path: string): string {
  const index = path.lastIndexOf("/");
  return index === -1 ? "" : path.slice(0, index);
}

/** Files arrive as POSIX paths relative to raw/; build the index tree. */
function buildTree(files: WikiFile[]): WikiNode[] {
  const folders = new Map<string, WikiNode>();
  const root: WikiNode[] = [];

  const ensureFolder = (path: string): WikiNode => {
    const existing = folders.get(path);
    if (existing) return existing;
    const node: WikiNode = {
      name: path.slice(path.lastIndexOf("/") + 1),
      path,
      type: "folder",
      children: [],
    };
    folders.set(path, node);
    const parent = parentOf(path);
    if (parent) ensureFolder(parent).children.push(node);
    else root.push(node);
    return node;
  };

  for (const file of files) {
    const parent = parentOf(file.name);
    const node: WikiNode = {
      name: file.name.slice(file.name.lastIndexOf("/") + 1),
      path: file.name,
      type: "file",
      file,
      children: [],
    };
    if (parent) ensureFolder(parent).children.push(node);
    else root.push(node);
  }

  const sortNodes = (nodes: WikiNode[]) => {
    nodes.sort((a, b) => {
      if (a.type !== b.type) return a.type === "folder" ? -1 : 1;
      return a.name.toLowerCase().localeCompare(b.name.toLowerCase());
    });
    nodes.forEach((node) => {
      if (node.children.length) sortNodes(node.children);
    });
  };
  sortNodes(root);
  return root;
}

function countFiles(node: WikiNode): number {
  if (node.type === "file") return 1;
  return node.children.reduce((total, child) => total + countFiles(child), 0);
}

function matchesQuery(node: WikiNode, query: string): boolean {
  if (!query) return true;
  if (node.name.toLowerCase().includes(query)) return true;
  if (node.file?.title?.toLowerCase().includes(query)) return true;
  return node.children.some((child) => matchesQuery(child, query));
}

export default function KbWikiSection({ kbName }: { kbName: string }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const requestedFile = searchParams.get("file");
  // 只在首次挂载时采纳 URL；后续用户点击/轮询刷新不该被旧 URL 拉回去。
  const initialFileRef = useRef<string | null>(requestedFile);
  const { i18n } = useTranslation();
  const { activeProfile } = useTutorProfile();
  const language = String(i18n.language || "zh").startsWith("en") ? "en" : "zh";
  // 知识点链接按学段收敛：初中资料不该推荐必修一的知识点，
  // 小学档案也没有可跳转的知识地图。
  const stage =
    activeProfile.grade_band === "junior"
      ? "junior"
      : activeProfile.grade_band === "senior_high"
        ? "senior"
        : "";

  const [data, setData] = useState<WikiList | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [openCitation, setOpenCitation] = useState<number | null>(null);
  const [previewAt, setPreviewAt] = useState<string | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const next = await listKbWiki(kbName);
      setData(next);
      setError("");
      setSelected((current) => {
        if (current && next.pages[current]) return current;
        const initialFile = initialFileRef.current;
        if (
          initialFile &&
          next.files.some((file) => file.name === initialFile)
        ) {
          return initialFile;
        }
        const ready = next.files.find((file) => next.pages[file.name]);
        return ready?.name ?? next.files[0]?.name ?? null;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "摘要加载失败");
    } finally {
      setLoading(false);
    }
  }, [kbName]);

  useEffect(() => {
    void load();
  }, [load]);

  const files = useMemo(() => data?.files ?? [], [data]);
  const currentPage: WikiPage | undefined = selected
    ? data?.pages[selected]
    : undefined;
  const selectedFile: WikiFile | undefined = useMemo(
    () => files.find((file) => file.name === selected),
    [files, selected],
  );

  const versions = useMemo(() => {
    if (!currentPage) return [];
    const history = (currentPage.history ?? []).filter(
      (item) => item && item.generated_at,
    );
    return [...history].sort(
      (a, b) =>
        new Date(b.generated_at ?? 0).getTime() -
        new Date(a.generated_at ?? 0).getTime(),
    );
  }, [currentPage]);

  const previewPage: WikiPage | undefined = useMemo(() => {
    if (!previewAt) return currentPage;
    if (currentPage?.generated_at === previewAt) return currentPage;
    return currentPage?.history?.find(
      (item) => item.generated_at === previewAt,
    );
  }, [currentPage, previewAt]);

  const page = previewPage;
  const viewingHistory = Boolean(previewAt && previewAt !== currentPage?.generated_at);

  const tree = useMemo(() => buildTree(files), [files]);
  const normalizedQuery = query.trim().toLowerCase();

  const toggleFolder = useCallback((path: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  }, []);

  const selectFile = useCallback(
    (name: string) => {
      setSelected(name);
      setOpenCitation(null);
      setPreviewAt(null);
      setHistoryOpen(false);
      // 只改查询串，不换页面；用 history 替换避免 Next 路由在这里空转。
      const params = new URLSearchParams(window.location.search);
      params.set("file", name);
      window.history.replaceState(
        null,
        "",
        `${window.location.pathname}?${params.toString()}`,
      );
    },
    [],
  );

  const generate = useCallback(
    async (force: boolean) => {
      if (!selected) return;
      setGenerating(true);
      setError("");
      try {
        const nextPage = await generateKbWiki(kbName, selected, {
          force,
          language,
          stage,
        });
        setData((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            files: prev.files.map((file) =>
              file.name === selected
                ? { ...file, status: "ready", title: nextPage.title, stale: false }
                : file,
            ),
            pages: { ...prev.pages, [selected]: nextPage },
          };
        });
        setPreviewAt(null);
        setOpenCitation(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : "摘要生成失败");
      } finally {
        setGenerating(false);
      }
    },
    [kbName, language, selected, stage],
  );

  const restore = useCallback(
    async (generatedAt: string) => {
      if (!selected) return;
      setRestoring(true);
      setError("");
      try {
        const restored = await restoreKbWiki(kbName, selected, generatedAt);
        const restoredStale = restored.stale === true;
        setData((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            files: prev.files.map((file) =>
              file.name === selected
                ? {
                    ...file,
                    status: "ready",
                    title: restored.title,
                    stale: restoredStale,
                  }
                : file,
            ),
            pages: { ...prev.pages, [selected]: restored },
          };
        });
        setPreviewAt(null);
        setOpenCitation(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : "版本恢复失败");
      } finally {
        setRestoring(false);
      }
    },
    [kbName, selected],
  );

  const openSource = useCallback(() => {
    if (!selected) return;
    const encoded = selected
      .split("/")
      .map(encodeURIComponent)
      .join("/");
    const path = `/api/knowledge-bases/${encodeURIComponent(kbName)}/file-preview-text/${encoded}`;
    router.push(
      `/viewer?url=${encodeURIComponent(path)}&title=${encodeURIComponent(selected)}`,
    );
  }, [kbName, router, selected]);

  const renderNodes = (nodes: WikiNode[], depth: number) => {
    return nodes
      .filter((node) => matchesQuery(node, normalizedQuery))
      .map((node) => {
        if (node.type === "folder") {
          const open = normalizedQuery ? true : !collapsed.has(node.path);
          return (
            <div key={node.path}>
              <button
                type="button"
                onClick={() => toggleFolder(node.path)}
                className="flex w-full items-center gap-1 rounded-md px-1.5 py-1 text-left text-[11.5px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]/50"
                style={{ paddingLeft: 6 + depth * 12 }}
              >
                {open ? (
                  <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[var(--muted-foreground)]" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5 shrink-0 text-[var(--muted-foreground)]" />
                )}
                {open ? (
                  <FolderOpen className="h-3.5 w-3.5 shrink-0 text-[var(--muted-foreground)]" />
                ) : (
                  <Folder className="h-3.5 w-3.5 shrink-0 text-[var(--muted-foreground)]" />
                )}
                <span className="truncate">{node.name}</span>
                <span className="ml-auto text-[10px] font-normal text-[var(--muted-foreground)]">
                  {countFiles(node)}
                </span>
              </button>
              {open ? <div>{renderNodes(node.children, depth + 1)}</div> : null}
            </div>
          );
        }
        const ready = Boolean(data?.pages[node.path]);
        const stale = ready && Boolean(node.file?.stale);
        const active = node.path === selected;
        return (
          <button
            key={node.path}
            type="button"
            onClick={() => selectFile(node.path)}
            className={`flex w-full items-center gap-1.5 rounded-md px-1.5 py-1.5 text-left transition-colors ${
              active
                ? "bg-[var(--primary)]/10 text-[var(--foreground)]"
                : "hover:bg-[var(--muted)]/50"
            }`}
            style={{ paddingLeft: 20 + depth * 12 }}
          >
            <span
              className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                stale
                  ? "bg-amber-500"
                  : ready
                    ? "bg-emerald-500"
                    : "bg-[var(--muted-foreground)]/40"
              }`}
            />
            <FileText className="h-3.5 w-3.5 shrink-0 text-[var(--muted-foreground)]" />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[11.5px] font-medium">
                {node.file?.title || node.name}
              </span>
              <span className="block truncate text-[9.5px] text-[var(--muted-foreground)]">
                {materialLabel(node.file?.type)
                  ? `${materialLabel(node.file?.type)} · `
                  : ""}
                {fmtSize(node.file?.size ?? 0)}
                {ready
                  ? ` · v${versionOf(data?.pages[node.path])}${stale ? " · 待更新" : ""}`
                  : " · 待生成"}
              </span>
            </span>
          </button>
        );
      });
  };

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[12.5px] text-[var(--muted-foreground)]">
        <Loader2 className="h-4 w-4 animate-spin" /> 正在整理摘要…
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0">
      {/* 左：资料索引树 */}
      <aside className="flex h-full w-[264px] shrink-0 flex-col border-r border-[var(--border)] bg-[var(--card)]/40">
        <div className="px-2.5 pb-2 pt-2.5">
          <div className="flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2 py-1.5">
            <Search className="h-3.5 w-3.5 shrink-0 text-[var(--muted-foreground)]" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="搜索摘要页面…"
              className="min-w-0 flex-1 bg-transparent text-[11.5px] outline-none"
            />
            {query ? (
              <button
                type="button"
                onClick={() => setQuery("")}
                className="text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              >
                <X className="h-3 w-3" />
              </button>
            ) : null}
          </div>
        </div>
        <div className="flex items-center justify-between px-3 pb-1">
          <span className="text-[11.5px] font-medium">索引</span>
          <span className="text-[10px] text-[var(--muted-foreground)]">
            {files.length} 份资料
          </span>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-1.5 pb-3">
          {files.length === 0 ? (
            <p className="px-2 py-2 text-[11.5px] text-[var(--muted-foreground)]">
              先在「添加资料」里放一份资料。
            </p>
          ) : tree.filter((node) => matchesQuery(node, normalizedQuery))
              .length === 0 ? (
            <p className="px-2 py-2 text-[11.5px] text-[var(--muted-foreground)]">
              没有匹配的资料。
            </p>
          ) : (
            renderNodes(tree, 0)
          )}
        </div>
      </aside>

      <div className="flex min-h-0 min-w-0 flex-1">
        <div className="min-h-0 min-w-0 flex-1 overflow-y-auto">
          {error ? (
            <div className="m-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[12px] text-red-700 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300">
              {error}
            </div>
          ) : null}

          {!selectedFile ? (
            <div className="flex h-full items-center justify-center text-[12.5px] text-[var(--muted-foreground)]">
              选择左侧资料查看摘要
            </div>
          ) : page ? (
            <article className="mx-auto max-w-[780px] px-7 py-6">
              {viewingHistory ? (
                <div className="mb-4 flex flex-wrap items-center gap-2 rounded-lg border border-amber-300/60 bg-amber-50 px-3 py-2 text-[11.5px] text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
                  <History className="h-3.5 w-3.5" />
                  正在查看历史版本 v{versionOf(page)}（{fmtTime(page.generated_at)}）
                  <button
                    type="button"
                    onClick={() => restore(page.generated_at ?? "")}
                    disabled={restoring}
                    className="ml-auto inline-flex items-center gap-1 rounded-md bg-amber-600 px-2 py-0.5 text-[11px] font-medium text-white disabled:opacity-50"
                  >
                    {restoring ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <RotateCcw className="h-3 w-3" />
                    )}
                    回到此版本
                  </button>
                  <button
                    type="button"
                    onClick={() => setPreviewAt(null)}
                    className="text-[11px] underline-offset-2 hover:underline"
                  >
                    返回当前
                  </button>
                </div>
              ) : null}

              <div className="flex flex-wrap items-center gap-1 text-[10.5px] text-[var(--muted-foreground)]">
                {selectedFile.name.split("/").map((segment, index, list) => (
                  <span key={`${segment}-${index}`} className="flex items-center gap-1">
                    {index > 0 ? <span>/</span> : null}
                    <span className={index === list.length - 1 ? "text-[var(--foreground)]" : ""}>
                      {segment}
                    </span>
                  </span>
                ))}
              </div>

              {selectedFile.stale && !viewingHistory ? (
                <div className="mt-4 flex flex-wrap items-center gap-2 rounded-lg border border-amber-300/60 bg-amber-50 px-3 py-2 text-[11.5px] text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
                  <RefreshCw className="h-3.5 w-3.5 shrink-0" />
                  原始资料已更新，当前摘要可能不包含最新内容。
                  <button
                    type="button"
                    onClick={() => void generate(true)}
                    disabled={generating}
                    className="ml-auto inline-flex items-center gap-1 rounded-md bg-amber-600 px-2 py-0.5 text-[11px] font-medium text-white disabled:opacity-50"
                  >
                    {generating ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <RefreshCw className="h-3 w-3" />
                    )}
                    重新生成摘要
                  </button>
                </div>
              ) : null}

              <div className="mt-2 flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <h2 className="font-serif text-[24px] font-semibold leading-tight">
                    {page.title}
                  </h2>
                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10.5px] text-[var(--muted-foreground)]">
                    {materialLabel(selectedFile.type) ? (
                      <span className="rounded-full bg-[var(--primary)]/10 px-2 py-0.5 text-[var(--primary)]">
                        {materialLabel(selectedFile.type)}
                      </span>
                    ) : null}
                    <span className="rounded-full bg-[var(--muted)]/70 px-2 py-0.5">
                      资料摘要
                    </span>
                    <span className="rounded-full bg-[var(--muted)]/70 px-2 py-0.5">
                      v{versionOf(page)}
                    </span>
                    {page.generated_at ? (
                      <span>{fmtTime(page.generated_at)}</span>
                    ) : null}
                    {selectedFile.type === "other" ? (
                      <span className="text-[var(--muted-foreground)]">
                        通知类资料，不参与讲题引用
                      </span>
                    ) : null}
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setHistoryOpen((open) => !open)}
                    className={`inline-flex items-center gap-1 rounded-md border border-[var(--border)] px-2 py-1 text-[11.5px] ${
                      historyOpen
                        ? "text-[var(--foreground)]"
                        : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                    }`}
                  >
                    <History className="h-3.5 w-3.5" />
                    历史
                    {versions.length > 0 ? (
                      <span className="text-[10px]">{versions.length}</span>
                    ) : null}
                  </button>
                  <button
                    type="button"
                    onClick={() => void generate(true)}
                    disabled={generating || viewingHistory}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] px-2.5 py-1 text-[11.5px] text-[var(--muted-foreground)] hover:text-[var(--foreground)] disabled:opacity-50"
                  >
                    {generating ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <RefreshCw className="h-3.5 w-3.5" />
                    )}
                    重新生成
                  </button>
                </div>
              </div>

              {page.summary ? (
                <p className="mt-4 whitespace-pre-wrap border-l-2 border-[var(--primary)]/30 pl-3 text-[13px] leading-relaxed text-[var(--foreground)]">
                  {page.summary}
                </p>
              ) : null}

              {page.sections.map((section, index) => (
                <section key={`${section.heading}-${index}`} className="mt-6">
                  {section.heading ? (
                    <h3 className="font-serif text-[16px] font-semibold">
                      {section.heading}
                    </h3>
                  ) : null}
                  <p className="mt-1.5 whitespace-pre-wrap text-[12.5px] leading-[1.85] text-[var(--foreground)]">
                    {section.body}
                  </p>
                  {section.citations.length > 0 ? (
                    <div className="mt-1.5 flex flex-wrap items-center gap-1">
                      <span className="text-[10px] text-[var(--muted-foreground)]">
                        依据
                      </span>
                      {section.citations.map((number) => {
                        const chunk = page.chunks.find(
                          (item) => item.index === number,
                        );
                        const active = openCitation === number;
                        return (
                          <button
                            key={number}
                            type="button"
                            onClick={() =>
                              setOpenCitation(active ? null : number)
                            }
                            aria-label={`依据第 ${number} 段`}
                            className={`inline-flex h-4 min-w-4 items-center justify-center rounded px-1 text-[9.5px] transition-colors ${
                              active
                                ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                                : "bg-[var(--muted)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                            }`}
                          >
                            {number}
                          </button>
                        );
                      })}
                    </div>
                  ) : null}
                  {openCitation !== null &&
                  section.citations.includes(openCitation) ? (
                    (() => {
                      const chunk = page.chunks.find(
                        (item) => item.index === openCitation,
                      );
                      if (!chunk) return null;
                      return (
                        <div className="mt-2 rounded-lg border border-[var(--border)] bg-[var(--card)]/60 p-2.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-[10px] font-medium text-[var(--muted-foreground)]">
                              第 {openCitation} 段原文
                            </span>
                            <button
                              type="button"
                              onClick={openSource}
                              className="text-[10.5px] text-[var(--primary)] hover:underline"
                            >
                              查看资料
                            </button>
                          </div>
                          <p className="mt-1 whitespace-pre-wrap text-[11.5px] leading-relaxed text-[var(--foreground)]">
                            {chunk.text}
                          </p>
                        </div>
                      );
                    })()
                  ) : null}
                </section>
              ))}

              {page.key_points.length > 0 ? (
                <section className="mt-7 rounded-lg border border-[var(--border)] bg-[var(--card)]/50 p-3">
                  <h3 className="text-[12.5px] font-semibold">要点</h3>
                  <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[12px] leading-relaxed">
                    {page.key_points.map((point) => (
                      <li key={point}>{point}</li>
                    ))}
                  </ul>
                </section>
              ) : null}

              <footer className="mt-7 border-t border-[var(--border)] pt-3 text-[11px] text-[var(--muted-foreground)]">
                <div className="flex flex-wrap items-baseline gap-2">
                  <span className="w-[56px] shrink-0 text-[10.5px]">来源文档</span>
                  <button
                    type="button"
                    onClick={openSource}
                    className="inline-flex items-center gap-1 text-[11.5px] text-[var(--primary)] hover:underline"
                  >
                    <FileText className="h-3.5 w-3.5" />
                    {selected}
                  </button>
                  <span className="text-[10px]">{fmtSize(selectedFile.size)}</span>
                </div>
                {stage && page.related_knowledge.length > 0 ? (
                  <div className="mt-2 flex flex-wrap items-baseline gap-2">
                    <span className="w-[56px] shrink-0 text-[10.5px]">
                      相关知识点
                    </span>
                    <div className="flex flex-1 flex-wrap gap-1.5">
                      {page.related_knowledge.map((point) => (
                        <button
                          key={point.id}
                          type="button"
                          onClick={() =>
                            router.push(
                              `/tutor/knowledge-map?focus=${encodeURIComponent(point.id)}`,
                            )
                          }
                          className="inline-flex items-center gap-1 rounded-full bg-[var(--muted)]/70 px-2 py-0.5 text-[11px] text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
                        >
                          {point.name}
                          {point.grade ? (
                            <span className="text-[9.5px] text-[var(--muted-foreground)]">
                              {point.grade}
                            </span>
                          ) : null}
                        </button>
                      ))}
                    </div>
                  </div>
                ) : null}
              </footer>
            </article>
          ) : (
            <div className="flex h-full flex-col items-center justify-center gap-3 px-6 text-center">
              <BookOpen className="h-8 w-8 text-[var(--muted-foreground)]" />
              <div className="text-[13px] font-medium">
                「{selectedFile.title || selectedFile.name}」还没有摘要
              </div>
              <p className="max-w-[420px] text-[12px] leading-relaxed text-[var(--muted-foreground)]">
                生成一页结构化摘要：核心概念、重点段落、依据片段和相关知识点。
                只根据这份资料，不编造内容。
              </p>
              <button
                type="button"
                onClick={() => void generate(false)}
                disabled={generating}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)] disabled:opacity-50"
              >
                {generating ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Sparkles className="h-3.5 w-3.5" />
                )}
                {generating ? "正在生成…" : "生成摘要"}
              </button>
            </div>
          )}
        </div>

        {/* 右：历史版本抽屉 */}
        {historyOpen && currentPage ? (
          <aside className="flex w-[264px] shrink-0 flex-col border-l border-[var(--border)] bg-[var(--card)]/40">
            <div className="flex items-center justify-between px-3 pb-1.5 pt-2.5">
              <span className="flex items-center gap-1.5 text-[12px] font-medium">
                <History className="h-3.5 w-3.5" />
                历史版本
              </span>
              <button
                type="button"
                onClick={() => setHistoryOpen(false)}
                className="text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto px-1.5 pb-2">
              <button
                type="button"
                onClick={() => setPreviewAt(null)}
                className={`mb-0.5 flex w-full flex-col items-start rounded-md px-2 py-1.5 text-left ${
                  previewAt === null
                    ? "bg-[var(--primary)]/10"
                    : "hover:bg-[var(--muted)]/50"
                }`}
              >
                <span className="flex w-full items-center gap-1.5 text-[11.5px] font-medium">
                  v{versionOf(currentPage)}
                  <span className="rounded bg-emerald-500/10 px-1 text-[9px] font-normal text-emerald-700 dark:text-emerald-300">
                    当前
                  </span>
                </span>
                <span className="text-[9.5px] text-[var(--muted-foreground)]">
                  {fmtTime(currentPage.generated_at)}
                </span>
              </button>
              {versions.map((item) => (
                <button
                  key={`${item.generated_at}-${item.version ?? 0}`}
                  type="button"
                  onClick={() => setPreviewAt(item.generated_at ?? null)}
                  className={`mb-0.5 flex w-full flex-col items-start rounded-md px-2 py-1.5 text-left ${
                    previewAt === item.generated_at
                      ? "bg-[var(--primary)]/10"
                      : "hover:bg-[var(--muted)]/50"
                  }`}
                >
                  <span className="text-[11.5px] font-medium">
                    v{versionOf(item)}
                  </span>
                  <span className="text-[9.5px] text-[var(--muted-foreground)]">
                    {fmtTime(item.generated_at)}
                  </span>
                </button>
              ))}
              {versions.length === 0 ? (
                <p className="px-2 py-2 text-[10.5px] text-[var(--muted-foreground)]">
                  重新生成后会保留旧版本，最多 5 个。
                </p>
              ) : null}
            </div>
          </aside>
        ) : null}
      </div>
    </div>
  );
}

"use client";
/**
 * /homework — 拍题三段式：取景 → 截题 → 读题结果。
 *
 * 拍题页只负责"把纸上的题可靠地交给内核"：读题走 /api/homework/read
 * （整卷会话归组 + 焦点框只决定读哪道题），讲解交给对话解题——
 * 题面 prefill + 裁出的题图经 pending-prompt 载荷直接进附件管线。
 * 判分/错题入库走 /homework/grade（学生填了作答才可用）。
 */

import ReadCachePanel from "@/components/solve/ReadCachePanel";
import { useCallback, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Camera, Clapperboard, FileText, FileUp, Lightbulb, Loader2, MessageSquareText, NotebookText, Shapes, Trash2, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import CameraCaptureModal from "@/components/camera/CameraCaptureModal";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import ShotCropper, { type NormalizedBox } from "@/components/homework/ShotCropper";
import { setPendingPromptPayload, setActivePaper } from "@/lib/pending-prompt";
import { cleanPaperTitle } from "@/lib/paper-title";
import { problemKey, startHintMode } from "@/lib/ask-question";
import { buildSolvePrompt, type SolveModeId } from "@/lib/solve-modes";
import { createHomeworkSession, problemPromptText, readHomeworkPage, pdfToPages, renameHomeworkSession, saveMistake, type HomeworkProblem, type HomeworkReadResult, type FocusBox } from "@/lib/homework-api";

interface Shot {
  id: string;
  dataUrl: string;
}

const MAX_SHOTS = 12;

export default function HomeworkPage() {
  const { t } = useTranslation();
  const router = useRouter();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const pdfInputRef = useRef<HTMLInputElement | null>(null);
  const [shots, setShots] = useState<Shot[]>([]);
  const [activeShot, setActiveShot] = useState<Shot | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [pdfImporting, setPdfImporting] = useState(false);
  const [sessionId, setSessionId] = useState<string>("");
  const autoNamedRef = useRef<string>("");
  // generation 防串台（范式自 LinkDesk voice_gateway/session 回灌）：主动发起
  // 新读题批次时 bump，在途回包携产生时代际，过期即丢弃——治"会话分裂竞态"
  // （真机实锤：读题中途换图/重进页面，两批并发读题把题与卷名拆进两个会话）。
  const readGenRef = useRef(0);
  const freshRead=useRef(false);
  const [reading, setReading] = useState(false);
  const [results, setResults] = useState<HomeworkReadResult | null>(null);
  const [error, setError] = useState<string>("");
  const [explainingId, setExplainingId] = useState<string>("");
  const [savedIds, setSavedIds] = useState<Set<string>>(new Set());
  const saveToNotebook = useCallback(
    (problem: HomeworkProblem) => {
      void saveMistake({
        question_text: problem.question_text,
        question_latex: problem.question_latex,
        subject: results?.subject || "other",
      }).then((saved) => {
        if (saved.ok) setSavedIds((prev) => new Set(prev).add(problem.id));
      });
    },
    [results],
  );

  const addShots = useCallback((urls: string[]) => {
    setShots((prev) => {
      const next = [...prev];
      for (const url of urls) {
        if (next.length >= MAX_SHOTS) break;
        next.push({ id: Math.random().toString(36).slice(2, 10), dataUrl: url });
      }
      return next;
    });
  }, []);

  const onFilesPicked = useCallback(
    (files: FileList | null) => {
      if (!files?.length) return;
      for (const file of Array.from(files)) {
        if (!file.type.startsWith("image/")) continue;
        const reader = new FileReader();
        reader.onload = () => addShots([String(reader.result)]);
        reader.readAsDataURL(file);
      }
      if (fileInputRef.current) fileInputRef.current.value = "";
    },
    [addShots],
  );

  const onPdfPicked = useCallback(
    async (files: FileList | null) => {
      const file = files?.[0];
      if (!file) return;
      if (pdfInputRef.current) pdfInputRef.current.value = "";
      setPdfImporting(true);
      setError("");
      try {
        // PDF 走后端 /homework/pdf-pages 逐页转图（≤12 页），页图与拍照同一管线
        const res = await pdfToPages(file);
        if (!res.ok || !res.pages?.length) {
          setError(res.error || t("Could not read this PDF."));
          return;
        }
        const slots = MAX_SHOTS - shots.length;
        if (res.pages.length > slots) {
          setError(t("This PDF has {total} pages but only {slots} slots remain.", { total: res.pages.length, slots }));
          return;
        }
        addShots(res.pages.map((p) => p.data_url));
      } catch {
        setError(t("Could not read this PDF."));
      } finally {
        setPdfImporting(false);
      }
    },
    [addShots, shots.length, t],
  );

  const readShot = useCallback(
    // forcedSid（2026-11-15）：整卷顺序读页时跨迭代保持同一会话——
    // setSessionId 触发的重渲染不会更新正在运行的循环所持有的旧闭包，
    // 仅依赖 state 会让每一页各建一个会话（真机复盘：8 页卷被拆成 8 份）。
    // gen（2026-11-16，generation 防串台范式自 LinkDesk voice_gateway 回灌）：
    // 每次主动发起新读题批次时 bump 代际计数，在途读题完成后发现代际过期
    // 即整体丢弃（不改 results、不命名、不再归档）——无需逐任务取消。
    async (shot: Shot, box: NormalizedBox | null, forcedSid?: string, gen?: number) => {
      const stale = () => gen !== undefined && readGenRef.current !== gen;
      setReading(true);
      setError("");
      try {
        let sid = forcedSid ?? sessionId;
        if (!sid) {
          sid = await createHomeworkSession();
          if (sid) setSessionId(sid);
        }
        const res = await readHomeworkPage({
          refresh:freshRead.current,
          imageDataUrl: shot.dataUrl,
          focusBox: (box as FocusBox | null) ?? null,
          sessionId: sid,
        });
        if (stale()) return sid;
        if (!res.ok) {
          setError(res.error || t("Reading failed. Retake the photo and try again."));
          return;
        }
        setResults(res);
        setActiveShot(null);
        // ② 自动命名:首次读题成功后给会话一个可辨认的名字;后续读页与
        // 用户手动改名都不覆盖(同一 sid 只命名一次)。优先用卷名(页眉的
        // 试卷标题,2026-11-15),读不到再退回首题前 18 字。
        const paperTitle = res.paper_title?.trim() || "";
        const firstProblem = res.problems?.[0]?.question_text || "";
        if (sid && autoNamedRef.current !== sid && (paperTitle || firstProblem)) {
          autoNamedRef.current = sid;
          const cleanTitle = cleanPaperTitle(paperTitle);
          // 原始 LaTeX（$...$）不进名字——试题集里会显示成乱码（2026-11-17）
          const name = cleanTitle
            ? cleanTitle.slice(0, 40)
            : `${t("Capture a problem")}·${cleanPaperTitle(firstProblem).slice(0, 18)}`;
          void renameHomeworkSession(sid, name);
        }
        return sid;
      } catch {
        if (!stale()) setError(t("Reading failed. Retake the photo and try again."));
      } finally {
        if (!stale()) setReading(false);
      }
    },
    [sessionId, t],
  );

  // v4 一次性解题：多页/多图一次导入后，"整卷读题"按页顺序读入同一会话
  // ——后端跨页合并去重，讲任意一题后右侧面板/队列都是整卷。
  const [readingAll, setReadingAll] = useState(false);
  const readAllShots = useCallback(async () => {
    if (shots.length === 0 || readingAll) return;
    // generation 防串台：批次开始时 bump 代际；用户中途重新发起/换图会使
    // 本批次过期——循环检测到即中止，旧批次的迟到回包不再改写页面与命名。
    const gen = ++readGenRef.current;
    setReadingAll(true);
    setError("");
    try {
      // 本地变量跨迭代携带会话 id——第一页建会话，后续页全部归入同一会话
      let sid = sessionId || undefined;
      for (const shot of shots) {
        if (readGenRef.current !== gen) return;
        sid = (await readShot(shot, null, sid, gen)) ?? sid;
        if (readGenRef.current !== gen) return;
      }
    } finally {
      if (readGenRef.current === gen) setReadingAll(false);
    }
  }, [readShot, sessionId, shots]);

  const explainInChat = useCallback(
    (problem: HomeworkProblem, capability: string) => {
      setExplainingId(problem.id);
      const shot = shots.find((s) => s.id === activeShot?.id) ?? shots[0];
      // 「先讲思路」对齐 canvas 的 explainHint：走 hintMode，之后能"再提示一步"。
      if (capability === "guided") startHintMode(problemKey(problem.question_text));
      // 讲法文案只有一份（lib/solve-modes，2026-12-11）。这里原来是一段
      // 与 today / 错题本 / 画布各自复制的 if-else，措辞一处一个样；
      // 课件入口接了指令后，后端也才能靠统一的「题目：」标记剥出纯题面。
      const handoff = {
        text: buildSolvePrompt(capability as SolveModeId, { text: problemPromptText(problem) }),
        capability: capability === "guided" ? "deep_solve" : capability,
        imageDataUrl: shot?.dataUrl,
        // 题目在手，不挂联网/执行工具：课件管线只读题面与会话上文，
        // 挂工具只会让它去"查公开解析"，把 1-3 分钟拖成几分钟。
        tools: [] as string[],
        subject: problem.subject,
      };
      // v4 整卷队列：整页读题后本页所有题（带置信度）随交接进入聊天页，
      // 右侧面板支持同一会话内切题/解下一题；框选单题（page 只有 1 条）
      // 走不出队列，不写存储。
      // v4 跨页续解：整卷会话 id 交给聊天页，右侧"原卷试题"tab 从
      // GET /homework/session/{sid} 加载跨页合并的整卷队列（服务端持久）；
      // localStorage 记住当前整卷。单题路径（框选一题）无整卷队列。
      if (sessionId) {
        // "已讲解"标记不再发起时写（真机复盘：turn 未完成也显示已讲）——
        // 统一由 ChatWorkspace 在轮次结束下降沿写入。
        setActivePaper(sessionId);
        setPendingPromptPayload({ ...handoff, paperSessionId: sessionId });
      } else {
        setPendingPromptPayload(handoff);
      }
      router.push("/chat");
    },
    [activeShot, results, router, sessionId, shots, t],
  );

  const problems: HomeworkProblem[] = results?.problems ?? [];
  const hasShots = shots.length > 0;

  return (
    <div className="mx-auto flex h-full w-full max-w-[880px] flex-col gap-5 overflow-y-auto p-4 pb-16">
      <header className="flex flex-col gap-1">
        <h1 className="text-[20px] font-semibold">{t("Homework capture")}</h1>
        <p className="text-[13px] text-[var(--muted-foreground)]">
          {t("Shoot the page, select one problem or read them all, then hand each problem to the tutor.")}
        </p>
      </header>
      <ReadCachePanel fresh={freshRead} disabled={reading}/>

      {/* ① 取景 */}
      <section className="flex flex-col gap-3 rounded-xl border border-[var(--border)] p-4">
        <div className="flex items-center justify-between">
          <h2 className="text-[14px] font-medium">
            {t("1. Capture")} {hasShots ? `(${shots.length}/${MAX_SHOTS})` : ""}
          </h2>
          <span className="flex gap-2">
            <button
              type="button"
              onClick={() => setCameraOpen(true)}
              disabled={shots.length >= MAX_SHOTS}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-[13px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95 disabled:opacity-40"
            >
              <Camera size={14} strokeWidth={2} />
              {t("Camera")}
            </button>
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[13px] transition-colors hover:bg-[var(--muted)]/55"
            >
              <FileUp size={14} strokeWidth={1.9} />
              {t("Upload image")}
            </button>
            <button
              type="button"
              onClick={() => pdfInputRef.current?.click()}
              disabled={pdfImporting}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-[13px] transition-colors hover:bg-[var(--muted)]/55 disabled:opacity-50"
            >
              {pdfImporting ? (
                <Loader2 size={14} strokeWidth={1.9} className="animate-spin" />
              ) : (
                <FileText size={14} strokeWidth={1.9} />
              )}
              {pdfImporting ? t("Importing PDF…") : t("Import PDF")}
            </button>
            <button
              type="button"
              onClick={() => void readAllShots()}
              disabled={readingAll || shots.length === 0}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-[13px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95 disabled:opacity-40"
            >
              {readingAll ? (
                <Loader2 size={14} strokeWidth={1.9} className="animate-spin" />
              ) : (
                <FileText size={14} strokeWidth={1.9} />
              )}
              {readingAll ? t("Reading the whole paper…") : t("Read all pages")}
            </button>
          </span>
        </div>
        {hasShots ? (
          <div className="flex flex-wrap gap-2">
            {shots.map((s) => (
              <div key={s.id} className="group relative">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={s.dataUrl}
                  alt={t("Captured page")}
                  className="h-24 w-32 cursor-pointer rounded-lg border border-[var(--border)] object-cover transition-[border-color] hover:border-[var(--primary)]"
                  onClick={() => setActiveShot(s)}
                />
                <button
                  type="button"
                  onClick={() => {
                    setShots((prev) => prev.filter((x) => x.id !== s.id));
                    if (activeShot?.id === s.id) setActiveShot(null);
                  }}
                  className="absolute -right-1.5 -top-1.5 hidden rounded-full bg-[var(--popover)] p-1 shadow group-hover:block"
                  aria-label={t("Remove")}
                >
                  <Trash2 size={12} strokeWidth={2} />
                </button>
                <span className="absolute inset-x-1 bottom-1 hidden gap-1 group-hover:flex">
                  <button
                    type="button"
                    onClick={() => setActiveShot(s)}
                    className="flex-1 rounded-md bg-black/70 px-1 py-1 text-[10.5px] text-white transition-colors hover:bg-black/85"
                  >
                    {t("Crop")}
                  </button>
                  <button
                    type="button"
                    onClick={() => void readShot(s, null, undefined, ++readGenRef.current)}
                    disabled={reading}
                    className="flex-1 rounded-md bg-black/70 px-1 py-1 text-[10.5px] text-white transition-colors hover:bg-black/85 disabled:opacity-50"
                  >
                    {t("Read whole page")}
                  </button>
                </span>
              </div>
            ))}
          </div>
        ) : (
          <button
            type="button"
            onClick={() => setCameraOpen(true)}
            className="flex h-28 w-full flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-[var(--border)] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/40"
          >
            <Camera size={20} strokeWidth={1.6} />
            <span className="text-[13px]">{t("Shoot a page or upload a photo to begin")}</span>
          </button>
        )}
        <input
          ref={fileInputRef}
          type="file"
          accept="image/*"
          multiple
          className="hidden"
          aria-hidden="true"
          tabIndex={-1}
          onChange={(e) => onFilesPicked(e.target.files)}
        />
        <input
          ref={pdfInputRef}
          type="file"
          accept="application/pdf,.pdf"
          className="hidden"
          aria-hidden="true"
          tabIndex={-1}
          onChange={(e) => void onPdfPicked(e.target.files)}
        />
      </section>

      {/* ② 截题 */}
      {activeShot ? (
        <section className="flex flex-col gap-3 rounded-xl border border-[var(--border)] p-4">
          <div className="flex items-center justify-between">
            <h2 className="text-[14px] font-medium">{t("2. Select a problem")}</h2>
            <button
              type="button"
              onClick={() => setActiveShot(null)}
              className="rounded-lg p-1.5 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55"
              aria-label={t("Close")}
            >
              <X size={15} strokeWidth={2} />
            </button>
          </div>
          <ShotCropper
            key={activeShot.id}
            src={activeShot.dataUrl}
            alt={t("Captured page")}
            onConfirm={(box, cropped) => {
              void readShot(activeShot, box, undefined, ++readGenRef.current);
              if (cropped) {
                // 裁出的题图作为讲解交接的图源
                setShots((prev) =>
                  prev.map((s) => (s.id === activeShot.id ? { ...s, dataUrl: cropped } : s)),
                );
                setActiveShot({ ...activeShot, dataUrl: cropped });
              }
            }}
          />
        </section>
      ) : null}

      {/* ③ 读题结果 */}
      {reading ? (
        <div className="flex items-center justify-center gap-2 rounded-xl border border-[var(--border)] p-6 text-[13.5px] text-[var(--muted-foreground)]">
          <Loader2 size={16} className="animate-spin" />
          {t("Reading the page… this usually takes a few seconds")}
        </div>
      ) : null}
      {error ? (
        <div className="rounded-xl border border-red-500/40 bg-red-500/10 p-3 text-[13px] text-red-600">{error}</div>
      ) : null}
      {!reading && !error && results?.ok && problems.length === 0 ? (
        <div className="rounded-xl border border-[var(--border)] p-4 text-center text-[13px] text-[var(--muted-foreground)]">
          {t("No problems were recognized on this page.")}
        </div>
      ) : null}
      {problems.length > 0 ? (
        <section className="flex flex-col gap-3">
          <h2 className="text-[14px] font-medium">
            {t("3. Problems found")} ({problems.length})
          </h2>
          {problems.map((p, index) => {
            const conf = typeof p.confidence === "number" ? p.confidence : null;
            const kps = (p.kp_tags ?? [])
              .map((k) => (typeof k === "string" ? k : k.label || k.kp_id || ""))
              .filter(Boolean);
            return (
              <article key={p.id || index} className="flex flex-col gap-2 rounded-xl border border-[var(--border)] p-4">
                <div className="flex items-center justify-between">
                  <span className="text-[12.5px] font-medium text-[var(--muted-foreground)]">
                    {t("Problem")} {index + 1}
                    {conf !== null && conf < 0.6
                      ? ` · ${t("low confidence, double-check the text")}`
                      : ""}
                  </span>
                  {/* v4 分诊入口：解题形态由学生选——对话 / 动画 / 画图 / 视频 / 思路（capability 随交接） */}
                  <span className="inline-flex flex-wrap items-center justify-end gap-1.5">
                    <button
                      type="button"
                      onClick={() => explainInChat(p, "deep_solve")}
                      className="inline-flex h-7 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-2.5 text-[12px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95"
                    >
                      <MessageSquareText size={12} strokeWidth={2} />
                      {explainingId === p.id ? t("Opening chat…") : t("Chat solve")}
                    </button>
                    <button
                      type="button"
                      onClick={() => explainInChat(p, "visualize")}
                      className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-[var(--border)] px-2.5 text-[12px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                    >
                      <Shapes size={12} strokeWidth={2} />
                      {t("Diagram solve")}
                    </button>
                    <button
                      type="button"
                      onClick={() => explainInChat(p, "guided")}
                      className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-[var(--border)] px-2.5 text-[12px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                    >
                      <Lightbulb size={12} strokeWidth={2} />
                      {t("Guide me")}
                    </button>
                    <button
                      type="button"
                      onClick={() => explainInChat(p, "video_lesson")}
                      className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-[var(--border)] px-2.5 text-[12px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                    >
                      <Clapperboard size={12} strokeWidth={2} />
                      {t("Video solve")}
                    </button>
                  </span>
                </div>
                <div className="text-[14px] leading-relaxed">
                    <RichInlineMarkdown content={p.question_text} />
                  </div>
                  <div className="flex items-center justify-end">
                    {savedIds.has(p.id) ? (
                      <span className="text-[11.5px] text-[var(--muted-foreground)]">
                        {t("Saved to mistake notebook")}
                      </span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => void saveToNotebook(p)}
                        className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] px-2 text-[11.5px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)]/55"
                      >
                        <NotebookText size={12} strokeWidth={1.8} />
                        {t("Save to mistake notebook")}
                      </button>
                    )}
                  </div>
                {kps.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5">
                    {kps.map((k) => (
                      <span
                        key={k}
                        className="rounded-full bg-[var(--primary)]/10 px-2 py-0.5 text-[11px] text-[var(--primary)]"
                      >
                        {k}
                      </span>
                    ))}
                  </div>
                ) : null}
              </article>
            );
          })}
        </section>
      ) : null}

      <CameraCaptureModal
        open={cameraOpen}
        onClose={() => setCameraOpen(false)}
        onCapture={(file) => {
          const reader = new FileReader();
          reader.onload = () => addShots([String(reader.result)]);
          reader.readAsDataURL(file);
        }}
      />
    </div>
  );
}

"use client";
/**
 * LinkTutor · 练习中心（题库 / 今日练习 / 智能出题）
 *
 * 数据来自 /api/tutor/practice/*（按当前档案 child_id 隔离）。
 * 复习调度复用 DeepTutor 的 practice.scheduler；答题后同步写入 K12 证据账本。
 */

import { apiFetch, apiUrl } from "@/lib/api";
import { confirmLearning } from "@/lib/confirm-learning";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  BookOpen,
  Check,
  CircleHelp,
  Loader2,
  Plus,
  RefreshCw,
  Sparkles,
  Star,
  Trash2,
  X,
} from "lucide-react";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import TutorSpeakButton from "@/components/tutor/TutorSpeakButton";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { transcribeAnswer, transcribeQuestion } from "@/lib/homework-api";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import {
  addBankEntry,
  answerPracticeQuestion,
  deleteBankEntry,
  fetchNextObjective,
  fetchPracticeOverview,
  fetchPracticeQueue,
  generatePracticeQuestions,
  importMistakesToBank,
  listBankEntries,
  updateBankEntry,
  type BankEntry,
  type PracticeOverview,
} from "@/lib/tutor-study-api";

type Tab = "bank" | "review" | "generate";

const SUBJECTS = [
  { value: "", label: "全部学科" },
  { value: "math", label: "数学" },
  { value: "physics", label: "物理" },
  { value: "chemistry", label: "化学" },
  { value: "biology", label: "生物" },
  { value: "geography", label: "地理" },
  { value: "chinese", label: "语文" },
  { value: "english", label: "英语" },
];

const SOURCE_LABEL: Record<string, string> = {
  manual: "手动",
  mistake: "错题",
  mistake_variant: "变式",
  generated: "智能出题",
  book: "复习书",
  review_book: "复习书",
};

function pct(n: number | null | undefined): string {
  if (n == null) return "—";
  return `${Math.round(n * 100)}%`;
}

export default function TutorPracticePage() {
  const { activeProfile } = useTutorProfile();
  const flags = useFeatureFlags();
  const [tab, setTab] = useState<Tab>("bank");
  const [overview, setOverview] = useState<PracticeOverview | null>(null);
  const [entries, setEntries] = useState<BankEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [filterSource, setFilterSource] = useState("");
  const [filterSubject, setFilterSubject] = useState("");
  const [filterBookmarked, setFilterBookmarked] = useState(false);
  const [filterDue, setFilterDue] = useState(false);
  const [query, setQuery] = useState("");

  const [showManual, setShowManual] = useState(false);
  const [manual, setManual] = useState({ question: "", answer: "", explanation: "", subject: "math" });

  const [genTopic, setGenTopic] = useState("");
  const [genSubject, setGenSubject] = useState("");
  const [genCount, setGenCount] = useState(3);
  const [genDifficulty, setGenDifficulty] = useState("medium");
  const [genNote, setGenNote] = useState("");
  const [material, setMaterial] = useState<{owner:string; source:string; point:string; name:string; topic:string; subject:string} | null>(null);
  const linked = material && material.owner === activeProfile.id && material.topic === genTopic && material.subject === genSubject ? material : null;
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("add") === "1") setShowManual(true);
    if (params.get("tab") === "review") setTab("review");
    const planId = params.get("plan");
    if (planId) {
      let active = true;
      const owner = activeProfile.id;
      setTab("generate");
      setGenTopic("");
      setGenSubject("");
      setGenNote("正在查看学习计划…");
      void fetchNextObjective(planId, owner).then(({next}) => {
        if (!active) return;
        if (!next || next.child_id !== owner || next.plan_id !== planId) {
          setGenNote("这份计划没有待练目标，请返回学习计划查看。");
          return;
        }
        setGenTopic(next.title);
        setGenSubject(SUBJECTS.some(s => s.value === next.subject) ? next.subject : "");
        setGenNote("已填入计划中的下一个目标。确认后再生成练习。");
      }).catch(() => { if (active) setGenNote("计划暂时打不开，请回学习计划重试。"); });
      return () => { active = false; };
    }
    const source = params.get("material"), point = params.get("point");
    if (!source || !point || !flags.tutorMaterials) return;
    const owner = activeProfile.id;
    const controller = new AbortController();
    setTab("generate");
    setMaterial(null);
    setGenTopic("");
    setGenSubject("");
    setGenNote("正在核对资料与知识点…");
    const request = new URLSearchParams({child_id:owner,source});
    apiFetch(apiUrl("/api/homework/material-links?"+request), {signal:controller.signal})
      .then(async res => {
        if(!res.ok) throw new Error();
        const data = await res.json();
        const topic = data.points.find((p:{id:string})=>p.id===point)?.title;
        if (!topic || data.selected!==source) throw new Error();
        if(controller.signal.aborted) return;
        const subject = data.info.subject || "";
        setMaterial({owner,source,point,name:data.info.name,topic,subject});
        setGenTopic(topic);
        setGenSubject(subject);
        setGenNote("");
      }).catch(()=>{if(!controller.signal.aborted)setGenNote("资料已变更，请从资料架重新选择。");});
    return ()=>controller.abort();
  }, [activeProfile.id,flags.tutorMaterials]);

  const [queue, setQueue] = useState<BankEntry[]>([]);
  const [dueCount, setDueCount] = useState(0);
  const [queueIndex, setQueueIndex] = useState(0);
  const [answerText, setAnswerText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [verdict, setVerdict] = useState<{
    correct: boolean;
    ungraded?: boolean;
    message?: string;
    entry: BankEntry;
    review?: { correct: boolean; user_answer: string; rating: string };
  } | null>(null);
  const [singleEntry, setSingleEntry] = useState<BankEntry | null>(null);

  const loadOverview = useCallback(async () => {
    try {
      setOverview(await fetchPracticeOverview());
    } catch {
      /* 统计失败不阻断列表 */
    }
  }, []);

  const [notice, setNotice] = useState<{owner:string; text:string; first?:BankEntry; manual?:boolean} | null>(null);
  const bankRequest = useRef(0);
  const loadBank = useCallback(async () => {
    const requestId = ++bankRequest.current;
    try {
      const res = await listBankEntries({
        source: filterSource,
        subject: filterSubject,
        bookmarked: filterBookmarked ? true : undefined,
        dueOnly: filterDue,
        q: query.trim(),
        limit: 200,
      });
      if (requestId !== bankRequest.current) return;
      setEntries(res.items || []);
      setTotal(res.total || 0);
    } catch (err) {
      if (requestId === bankRequest.current) setError(err instanceof Error ? err.message : "题库加载失败");
    }
  }, [filterSource, filterSubject, filterBookmarked, filterDue, query]);

  const loadQueue = useCallback(async () => {
    try {
      const res = await fetchPracticeQueue({ limit: 30 });
      setQueue(res.queue || []);
      setDueCount(res.due_count || 0);
      setQueueIndex(0);
      setVerdict(null);
      setAnswerText("");
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    setSingleEntry(null);
    setEntries([]);
    setNotice(null);
    void Promise.all([loadOverview(), loadQueue()]).finally(() => {
      if (alive) setLoading(false);
    });
    return () => {
      alive = false;
    };
  }, [loadOverview, loadQueue, activeProfile.id]);

  // Searching the bank should never clear an unfinished answer.
  useEffect(() => {
    void loadBank();
    return () => { bankRequest.current++; };
  }, [loadBank, activeProfile.id]);

  const currentEntry = singleEntry || queue[queueIndex] || null;

  const startPractice = (entry: BankEntry) => {
    setSingleEntry(entry);
    setVerdict(null);
    setAnswerText("");
    setTab("review");
    requestAnimationFrame(() => document.getElementById("lk-answer-area")?.scrollIntoView({block:"nearest"}));
  };

  const submitAnswer = async () => {
    if (!currentEntry || !answerText.trim() || submitting) return;
    setSubmitting(true);
    setError("");
    try {
      const res = await answerPracticeQuestion(currentEntry.id, answerText.trim());
      setVerdict({
        correct: res.correct,
        ungraded: res.ungraded,
        message: res.message,
        entry: res.entry,
        review: res.review_result,
      });
      // 原地更新队列/单题，避免 loadQueue 重置当前题和判题结果。
      setQueue((prev) => prev.map((item) => (item.id === res.entry.id ? res.entry : item)));
      setSingleEntry((prev) => (prev && prev.id === res.entry.id ? res.entry : prev));
      if (currentEntry.is_due && !res.entry.is_due) setDueCount(n => Math.max(0, n - 1));
      await Promise.all([loadOverview(), loadBank()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "提交失败");
    } finally {
      setSubmitting(false);
    }
  };

  const nextQuestion = async () => {
    setVerdict(null);
    setAnswerText("");
    const remaining = queue.filter(item => item.id !== currentEntry?.id);
    setSingleEntry(null);
    setQueue(remaining);
    setQueueIndex(0);
    if (!remaining.length) {
      setTab("bank");
      await loadQueue();
    }
  };


  const scope = SUBJECTS.find(s => s.value === filterSubject)?.label || "全部学科";
  const importLabel = busy === "import" ? "正在导入…" : "从错题本导入";
  const handleImport = async () => {
    if (busy) return;
    setNotice(null);
    setBusy("import");
    setError("");
    try {
      const res = await importMistakesToBank({ subject: filterSubject, include_variants: true, limit: 100 });
      const skipped = res.skipped ? `已有或信息不全的题跳过了 ${res.skipped} 道。` : "";
      setNotice({owner:activeProfile.id, first:res.entries[0],
        text:res.imported ? `${scope}新增 ${res.imported} 道题。${skipped}` :
          skipped ? `${scope}没有新增题目。${skipped}` : `${scope}暂时没有待复习的错题。可以去错题本看看，或试试智能出题。`});
      await Promise.all([loadBank(), loadOverview(), ...(currentEntry ? [] : [loadQueue()])]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "导入失败");
    } finally {
      setBusy("");
    }
  };

  const handleGenerate = async () => {
    if (busy) return;
    if (!genTopic.trim() && !genSubject) {
      setError("请先填写知识点或选择学科");
      return;
    }
    setBusy("generate");
    setError("");
    setGenNote("正在出题，通常需要十几秒…");
    try {
      const res = await generatePracticeQuestions({
        topic: genTopic.trim() || genSubject,
        ...(linked ? {teaching_source:linked.source,kp_ids:[linked.point],child_id:linked.owner} : {}),
        subject: genSubject,
        count: genCount,
        difficulty: genDifficulty,
      });
      const refs = res.teaching_sources?.map(r=>[r.title,r.locator].filter(Boolean).join(" ")).join("、");
      setGenNote((refs ? "出题参考 · "+refs+"。 " : "") + `成功生成 ${res.generated} 道题${res.rejected ? `，丢弃 ${res.rejected} 道不合格题` : ""}`);
      await Promise.all([loadBank(), loadOverview(), loadQueue()]);
    } catch (err) {
      setGenNote("");
      setError(err instanceof Error ? err.message : "出题失败");
    } finally {
      setBusy("");
    }
  };

  const handleManualAdd = async () => {
    if (!manual.question.trim() || !manual.answer.trim()) {
      setError("题干和答案都要填");
      return;
    }
    setBusy("manual");
    setError("");
    try {
      const saved = await addBankEntry({
        question: manual.question.trim(),
        correct_answer: manual.answer.trim(),
        explanation: manual.explanation.trim(),
        subject: manual.subject,
        question_type: "short",
      });
      setManual({ question: "", answer: "", explanation: "", subject: manual.subject });
      setShowManual(false);
      setTab("bank");
      setNotice({owner:activeProfile.id, text:"题目已保存在我的题库。", first:saved.entry, manual:true});
      await Promise.all([loadBank(), loadOverview(), loadQueue()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "添加失败");
    } finally {
      setBusy("");
    }
  };

  const toggleBookmark = async (entry: BankEntry) => {
    try {
      await updateBankEntry(entry.id, { bookmarked: !entry.bookmarked });
      await loadBank();
    } catch {
      /* ignore */
    }
  };

  const removeEntry = async (entry: BankEntry) => {
    if (!await confirmLearning("确定从题库删除这道题吗？")) return;
    try {
      await deleteBankEntry(entry.id);
      await Promise.all([loadBank(), loadOverview(), loadQueue()]);
    } catch {
      /* ignore */
    }
  };

  const stats = overview?.stats;
  const sourceCounts = useMemo(() => stats?.by_source || {}, [stats]);

  return (
    <div className="lt-page lt-scroll">
      <header className="lt-page-head">
        <div>
          <p className="lt-eyebrow">练习中心 · {activeProfile.name}</p>
          <h1 className="lt-h1 mt-1">选一道题，自己试一遍</h1>
          <p className="lt-sub">{tab === "review" ? "先自己作答，再看解析。跳过的题会留在题库里。" : tab === "generate" ? "先选学科或写下想练的内容。智能出题需要在线模型。" : <>可以手动加题，也可以从错题本导入。当前范围为{scope}，最多 100 道待复习错题，附带相似题。原题保留。</>}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="lt-btn lt-btn-primary" onClick={() => void handleImport()} disabled={!!busy}>
            {busy === "import" ? <Loader2 size={14} className="animate-spin" /> : <BookOpen size={14} />}
            {importLabel}
          </button>
          <button type="button" className="lt-btn lt-btn-soft" onClick={() => void Promise.all([loadOverview(), loadBank(), loadQueue()])}>
            <RefreshCw size={14} /> 刷新
          </button>
          <button type="button" aria-expanded={showManual} className="lt-btn lt-btn-soft" onClick={() => { setNotice(null); setShowManual((v) => !v); }}>
            <Plus size={14} /> 手动加题
          </button>
        </div>
      </header>

      <section className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="lt-card p-4">
          <div className="text-[11px] text-[var(--lt-muted)]">待复习（到期）</div>
          <div className="lt-stat-num">{stats?.due ?? 0}</div>
        </div>
        <div className="lt-card p-4">
          <div className="text-[11px] text-[var(--lt-muted)]">题库总题数</div>
          <div className="lt-stat-num">{stats?.total ?? 0}</div>
          <div className="text-[10.5px] text-[var(--lt-muted)]">错题 {sourceCounts.mistake || 0} · 变式 {sourceCounts.mistake_variant || 0} · 智能 {sourceCounts.generated || 0}</div>
        </div>
        <div className="lt-card p-4">
          <div className="text-[11px] text-[var(--lt-muted)]">已掌握</div>
          <div className="lt-stat-num">{stats?.mastered ?? 0}</div>
        </div>
        <div className="lt-card p-4">
          <div className="text-[11px] text-[var(--lt-muted)]">正确率</div>
          <div className="lt-stat-num">{pct(stats?.accuracy)}</div>
          <div className="text-[10.5px] text-[var(--lt-muted)]">作答 {stats?.attempts ?? 0} 次</div>
        </div>
      </section>

      <div role="status" aria-live="polite">
        {notice && notice.owner === activeProfile.id && (
          <div className="flex flex-wrap items-center gap-3 py-2 text-sm">
            {notice.text}
            {notice.first && !(tab === "review" && currentEntry) && <button type="button" className="lt-btn lt-btn-primary" disabled={!!busy} onClick={() => { if (notice.first) startPractice(notice.first); setNotice(null); }}>{notice.manual ? "练这道题" : "练第一道新题"}</button>}
            <Link className="lt-link" href="/tutor/mistakes">查看错题本</Link>
            <button type="button" className="lt-link" onClick={() => setNotice(null)}>收起提示</button>
          </div>
        )}
      </div>
      {error ? (
        <div className="rounded-xl border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">
          {error}
        </div>
      ) : null}

      {showManual ? (
        <section className="lt-card p-4">
          <div className="lt-section-head">
            <h2 className="lt-section-title"><Plus size={14} /> 手动加一道题</h2>
            <button type="button" className="lt-link" onClick={() => setShowManual(false)}>收起</button>
          </div>
          <div className="grid gap-2 md:grid-cols-2">
            <div className="md:col-span-2">
              <label className="lk-field" htmlFor="bank-question">题目（必填）</label>
              <textarea data-voice="off" id="bank-question" autoFocus
                value={manual.question}
                onChange={(e) => setManual((m) => ({ ...m, question: e.target.value }))}
                placeholder="题干（可写 LaTeX；可语音说、拍照识别或导入文档）"
                className="min-h-[72px] w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
              />
              <TutorInputAssist
                className="mt-1.5"
                disabled={busy === "manual"}
                photoTitle="拍题目"
                photoHint="拍下题目照片，识别题干后填入；可再修改。"
                recognize={(img) =>
                  transcribeQuestion({ imageDataUrl: img }).then((res) => {
                    if (!res.ok) throw new Error(res.error || "题目识别失败");
                    return res.questionText || "";
                  })
                }
                onText={(text) => setManual((m) => ({ ...m, question: `${m.question}${m.question ? "\n" : ""}${text}` }))}
              />
            </div>
            <div>
              <label className="lk-field" htmlFor="bank-answer">正确答案（必填）</label>
              <input data-voice="off" id="bank-answer"
                value={manual.answer}
                onChange={(e) => setManual((m) => ({ ...m, answer: e.target.value }))}
                placeholder="正确答案（可语音/拍照）"
                className="w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
              />
              <TutorInputAssist
                className="mt-1.5"
                disabled={busy === "manual"}
                photoTitle="拍答案"
                photoHint="拍下手写答案或参考答案，识别后填入。"
                recognize={(img) =>
                  transcribeAnswer({ imageDataUrl: img, questionText: manual.question }).then((res) => {
                    if (!res.ok) throw new Error(res.error || "答案识别失败");
                    return res.answerText || "";
                  })
                }
                onText={(text) => setManual((m) => ({ ...m, answer: `${m.answer}${m.answer ? "\n" : ""}${text}` }))}
              />
            </div>
            <select
              value={manual.subject}
              onChange={(e) => setManual((m) => ({ ...m, subject: e.target.value }))}
              className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
            >
              {SUBJECTS.filter((s) => s.value).map((s) => (
                <option key={s.value} value={s.value}>{s.label}</option>
              ))}
            </select>
            <div className="md:col-span-2">
              <input data-voice="off"
                value={manual.explanation}
                onChange={(e) => setManual((m) => ({ ...m, explanation: e.target.value }))}
                placeholder="解析（可选）"
                className="w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
              />
              <TutorInputAssist
                className="mt-1.5"
                disabled={busy === "manual"}
                onText={(text) => setManual((m) => ({ ...m, explanation: `${m.explanation}${m.explanation ? "\n" : ""}${text}` }))}
              />
            </div>
          </div>
          <button type="button" className="lt-btn lt-btn-primary lt-btn-sm mt-2" onClick={() => void handleManualAdd()} disabled={busy === "manual"}>
            {busy === "manual" ? <Loader2 size={13} className="animate-spin" /> : null} 保存到题库
          </button>
        </section>
      ) : null}

      <div className="flex flex-wrap gap-2">
        {[
          { id: "bank" as Tab, label: `我的题库 (${total})` },
          { id: "review" as Tab, label: `今日练习${dueCount ? ` · 到期 ${dueCount}` : ""}` },
          { id: "generate" as Tab, label: "智能出题" },
        ].map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            onClick={() => setTab(item.id)}
            className={`lt-btn ${tab === item.id ? "lt-btn-primary" : "lt-btn-soft"}`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="flex items-center justify-center gap-2 py-10 text-[12.5px] text-[var(--lt-muted)]">
          <Loader2 size={15} className="animate-spin" /> 正在加载练习中心…
        </div>
      ) : null}

      {tab === "review" && !loading ? (
        <section id="lk-answer-area" className="lt-card p-4">
          {!currentEntry ? (
            <div className="lt-empty">
              <span className="lt-empty-icon"><Check size={22} /></span>
              <div className="text-[14px] font-semibold">今天暂时没有到期的题</div>
              <p className="text-[12px] text-[var(--lt-muted)]">想继续练？去“我的题库”选一道，或试试下面两种方法。</p>
              <div className="mt-2 flex gap-2">
                <button type="button" className="lt-btn lt-btn-soft lt-btn-sm" onClick={() => setTab("generate")}>去智能出题</button>
                <button type="button" className="lt-btn lt-btn-soft lt-btn-sm" disabled={!!busy} onClick={() => void handleImport()}>{importLabel}</button>
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-[var(--lt-muted)]">
                <span>
                  {singleEntry ? "单题练习" : `第 ${queueIndex + 1} / ${queue.length} 题`}
                  {currentEntry.is_due ? " · 到期复习" : ""}
                  {currentEntry.mastered ? " · 已掌握" : ""}
                  {currentEntry.subject ? ` · ${SUBJECTS.find((s) => s.value === currentEntry.subject)?.label || currentEntry.subject}` : ""}
                </span>
                <span>{SOURCE_LABEL[currentEntry.source] || currentEntry.source}</span>
              </div>
              <div className="text-[14px] leading-relaxed">
                <RichInlineMarkdown content={currentEntry.question_latex || currentEntry.question} />
              </div>
              <TutorInputAssist
                disabled={Boolean(verdict)}
                photoTitle="拍答案"
                photoHint="拍下你的手写答案，识别后填入答案框；可修改后再提交。"
                recognize={(img) =>
                  transcribeAnswer({ imageDataUrl: img, questionText: currentEntry.question }).then((res) => {
                    if (!res.ok) throw new Error(res.error || "答案识别失败");
                    return res.answerText || "";
                  })
                }
                onText={(text) => {
                  const hasOptions = Object.keys(currentEntry.options || {}).length > 0;
                  if (hasOptions) {
                    const letter = text.trim().toUpperCase().match(/[A-H]/)?.[0];
                    if (letter) setAnswerText(letter);
                    else setAnswerText((prev) => `${prev}${prev ? " " : ""}${text.trim()}`);
                  } else {
                    setAnswerText((prev) => `${prev}${prev ? "\n" : ""}${text}`);
                  }
                }}
              />
              {Object.keys(currentEntry.options || {}).length > 0 ? (
                <div className="grid gap-1.5">
                  {Object.entries(currentEntry.options).map(([key, value]) => (
                    <button
                      key={key}
                      type="button"
                      disabled={Boolean(verdict)}
                      onClick={() => setAnswerText(key)}
                      className={`lt-option text-left ${answerText === key ? "ring-1 ring-[var(--lt-indigo)]" : ""}`}
                    >
                      <span className="lt-option-key">{key}</span>
                      <span className="min-w-0 flex-1 text-[12.5px]"><RichInlineMarkdown content={String(value)} /></span>
                    </button>
                  ))}
                </div>
              ) : (
                <textarea data-voice="off"
                  value={answerText}
                  onChange={(e) => setAnswerText(e.target.value)}
                  disabled={Boolean(verdict)}
                  placeholder="写下你的答案（支持文字/数字/公式）"
                  className="min-h-[84px] w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2.5 text-[13px]"
                />
              )}
              {!verdict ? (
                <div className="flex flex-wrap items-center gap-2">
                  <button type="button" className="lt-btn lt-btn-primary" onClick={() => void submitAnswer()} disabled={submitting || !answerText.trim()}>
                    {submitting ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />} 提交答案
                  </button>
                  {!singleEntry && queue.length > 1 ? (
                    <button type="button" className="lt-btn lt-btn-soft" onClick={() => void nextQuestion()}>本轮跳过</button>
                  ) : null}
                </div>
              ) : verdict.ungraded ? (
                <div className="rounded-xl border border-[var(--lt-line-2)] bg-[var(--lt-surface-2)] p-3">
                  <div className="flex items-center gap-2 text-[13px] font-semibold">
                    <CircleHelp size={15} className="text-[var(--lt-muted)]" />
                    本题暂无标准答案
                  </div>
                  <p className="mt-2 text-[12px] leading-relaxed text-[var(--lt-muted)]">
                    {verdict.message || "这道题来自错题本，尚未录入标准答案，本次不判分、不扣掌握度。"}
                  </p>
                  <div className="mt-2">
                    <button type="button" className="lt-btn lt-btn-primary lt-btn-sm" onClick={() => void nextQuestion()}>
                      {queue.some(item => item.id !== currentEntry.id) ? "下一题" : "返回题库"} <CircleHelp size={12} />
                    </button>
                  </div>
                </div>
              ) : (
                <div className={`rounded-xl border p-3 ${verdict.correct ? "border-[var(--lt-teal)]/40 bg-[rgba(39,160,140,0.06)]" : "border-[var(--lt-coral)]/40 bg-[rgba(225,91,56,0.06)]"}`}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 text-[13px] font-semibold">
                      {verdict.correct ? <Check size={15} className="text-[var(--lt-teal)]" /> : <X size={15} className="text-[var(--lt-coral)]" />}
                      {verdict.correct ? "答对了" : "答错了，再理解一下"}
                    </div>
                    <TutorSpeakButton text={`${currentEntry.question}\n正确答案：${verdict.entry.correct_answer}\n${verdict.entry.explanation || ""}`} label="朗读解析" />
                  </div>
                  <div className="mt-2 space-y-1.5 text-[12.5px]">
                    <div><span className="text-[var(--lt-muted)]">正确答案：</span><RichInlineMarkdown content={verdict.entry.correct_answer || "—"} /></div>
                    {verdict.entry.explanation ? (
                      <div><span className="text-[var(--lt-muted)]">解析：</span><RichInlineMarkdown content={verdict.entry.explanation} /></div>
                    ) : null}
                    <div className="text-[11px] text-[var(--lt-muted)]">
                      下次复习：{verdict.entry.due_at ? new Date(verdict.entry.due_at * 1000).toLocaleString() : "—"}
                      {" · "}连对 {verdict.entry.streak}/3 次即标记掌握
                    </div>
                  </div>
                  <div className="mt-2">
                    <button type="button" className="lt-btn lt-btn-primary lt-btn-sm" onClick={() => void nextQuestion()}>
                      {queue.some(item => item.id !== currentEntry.id) ? "下一题" : "返回题库"} <CircleHelp size={12} />
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      ) : null}

      {tab === "generate" && !loading ? (
        <section className="lt-card p-4">
          <div className="lt-section-head">
            <h2 className="lt-section-title"><Sparkles size={14} className="text-[var(--lt-indigo)]" /> 按薄弱点智能出题</h2>
          </div>
          <p className="text-[11.5px] text-[var(--lt-muted)]">写下想练的内容，比如“分数加法”，也可以只选学科。通过检查的新题会放进“我的题库”。</p>
          <div className="mt-3 grid gap-2 md:grid-cols-2">
            <div className="md:col-span-2">
              <input data-voice="off"
                value={genTopic}
                onChange={(e) => setGenTopic(e.target.value)}
                placeholder="知识点 / 薄弱点，例如：一元一次方程移项、浮力计算"
                className="w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
              />
              <TutorInputAssist
                className="mt-1.5"
                disabled={busy === "generate"}
                photoTitle="拍知识点"
                photoHint="拍下课本目录、错题或笔记，识别知识点后填入。"
                onText={(text) => setGenTopic((prev) => `${prev}${prev ? " " : ""}${text.replace(/\s+/g, " ").trim()}`)}
              />
            </div>
            <select
              value={genSubject}
              onChange={(e) => setGenSubject(e.target.value)}
              className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
            >
              <option value="">自动识别学科</option>
              {SUBJECTS.filter((s) => s.value).map((s) => (
                <option key={s.value} value={s.value}>{s.label}</option>
              ))}
            </select>
            <div className="flex gap-2">
              <select
                value={genDifficulty}
                onChange={(e) => setGenDifficulty(e.target.value)}
                className="flex-1 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
              >
                <option value="easy">基础</option>
                <option value="medium">中等</option>
                <option value="hard">拔高</option>
              </select>
              <label className="lk-count">练习题数<input
                type="number"
                min={1}
                max={10}
                value={genCount}
                onChange={(e) => setGenCount(Math.max(1, Math.min(10, Number(e.target.value) || 1)))}
                className="w-20 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
              /></label>
            </div>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button type="button" className="lt-btn lt-btn-primary" onClick={() => void handleGenerate()} disabled={busy === "generate"}>
              {busy === "generate" ? <Loader2 size={14} className="animate-spin" /> : <Sparkles size={14} />} 生成并存入题库
            </button>
            {overview && overview.subjects && Object.keys(overview.subjects).length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(overview.subjects)
                  .sort((a, b) => b[1].due - a[1].due || b[1].total - a[1].total)
                  .slice(0, 4)
                  .map(([subject, info]) => (
                    <button
                      key={subject}
                      type="button"
                      className="lt-chip"
                      onClick={() => setGenSubject(subject)}
                    >
                      {SUBJECTS.find((s) => s.value === subject)?.label || subject} · {info.total} 题
                    </button>
                  ))}
              </div>
            ) : null}
          </div>
          {linked && <p className="mt-2 text-xs">靶向练习 · {linked.name} · 修改主题或学科将取消指定资料</p>}
          {genNote ? <p className="mt-2 text-[12px] text-[var(--lt-teal)]">{genNote}</p> : null}
        </section>
      ) : null}

      {tab === "bank" && !loading ? (
        <section className="lt-card p-4">
          <div className="flex flex-wrap items-center gap-2">
            <input data-voice="off"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="搜索题干 / 答案"
              className="min-w-[180px] flex-1 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
            />
            <TutorInputAssist
              compact
              showPhoto={false}
              showImport={false}
              onText={(text) => setQuery(text)}
            />
            <select
              value={filterSource}
              onChange={(e) => setFilterSource(e.target.value)}
              className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12px]"
            >
              <option value="">全部来源</option>
              <option value="mistake">错题</option>
              <option value="mistake_variant">变式</option>
              <option value="generated">智能出题</option>
              <option value="manual">手动</option>
            </select>
            <select
              value={filterSubject}
              onChange={(e) => setFilterSubject(e.target.value)}
              className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12px]"
            >
              {SUBJECTS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
            </select>
            <button
              type="button"
              className={`lt-btn lt-btn-sm ${filterDue ? "lt-btn-primary" : "lt-btn-soft"}`}
              onClick={() => setFilterDue((v) => !v)}
            >
              只看到期
            </button>
            <button
              type="button"
              className={`lt-btn lt-btn-sm ${filterBookmarked ? "lt-btn-primary" : "lt-btn-soft"}`}
              onClick={() => setFilterBookmarked((v) => !v)}
            >
              <Star size={12} /> 收藏
            </button>
          </div>

          {entries.length === 0 ? (
            <div className="lt-empty mt-4">
              <span className="lt-empty-icon"><BookOpen size={22} /></span>
              <div className="text-[14px] font-semibold">{query || filterSource || filterSubject || filterDue || filterBookmarked ? "没有符合条件的题" : "先准备一道练习题"}</div>
              <p className="text-[12px] text-[var(--lt-muted)]">{query || filterSource || filterSubject || filterDue || filterBookmarked ? <button className="lt-btn lt-btn-soft" type="button" onClick={() => {setQuery(""); setFilterSubject(""); setFilterSource(""); setFilterDue(false); setFilterBookmarked(false);}}>清空搜索和筛选，查看全部题目</button> : "第一次练习？先加一道课本上的题，填上正确答案就可以开始。"}</p>
            </div>
          ) : (
            <div className="mt-3 space-y-2">
              {entries.map((entry) => (
                <div key={entry.id} className="rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-3">
                  <div className="flex items-start gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="text-[13px] leading-relaxed">
                        <RichInlineMarkdown content={entry.question_latex || entry.question} />
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[10.5px] text-[var(--lt-muted)]">
                        <span className="lt-chip">{SOURCE_LABEL[entry.source] || entry.source}</span>
                        {entry.subject ? <span className="lt-chip">{SUBJECTS.find((s) => s.value === entry.subject)?.label || entry.subject}</span> : null}
                        {entry.mastered ? <span className="lt-chip">已掌握</span> : entry.is_due ? <span className="lt-chip">到期复习</span> : null}
                        <span>作答 {entry.attempt_count} 次 · 对 {entry.correct_count} 次</span>
                        {entry.kp_ids?.some(k => !/^[a-z]+[-_][a-z0-9_-]+$/i.test(k)) ? <span>· {entry.kp_ids.filter(k => !/^[a-z]+[-_][a-z0-9_-]+$/i.test(k)).slice(0, 2).join(" / ")}</span> : null}
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      <button type="button" className="lt-btn lt-btn-soft lt-btn-sm" title={entry.bookmarked ? "取消收藏" : "收藏"} onClick={() => void toggleBookmark(entry)}>
                        <Star size={12} className={entry.bookmarked ? "fill-[var(--lt-amber)] text-[var(--lt-amber)]" : ""} />
                      </button>
                      <button type="button" className="lt-btn lt-btn-soft lt-btn-sm" onClick={() => startPractice(entry)}>
                        练这题
                      </button>
                      <button type="button" className="lt-btn lt-btn-soft lt-btn-sm" title="删除" onClick={() => void removeEntry(entry)}>
                        <Trash2 size={12} />
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
          {total > entries.length ? (
            <p className="mt-2 text-[11px] text-[var(--lt-muted)]">仅显示前 {entries.length} / {total} 题，可用上方筛选精确查找。</p>
          ) : null}
        </section>
      ) : null}

      <div className="flex flex-wrap gap-2 pt-1 text-[12px]">
        <Link href="/tutor/training" className="lt-link">去今日训练（错题复习）→</Link>
        <Link href="/tutor/plan" className="lt-link">查看学习计划 →</Link>
        {flags.tutorBooks ? (
          <Link href="/tutor/books" className="lt-link">用错题编一本复习书 →</Link>
        ) : null}
      </div>
    </div>
  );
}

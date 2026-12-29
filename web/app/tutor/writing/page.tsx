"use client";
/**
 * LinkTutor · 写作助手（作文批改 / 改写润色 / 学习笔记整理）
 *
 * 文档存储复用 DeepTutor Co-Writer 的 JSON 布局，但按当前档案 child_id 隔离；
 * 编辑调用统一 LLM 服务，页面为 LinkTutor 学生壳自有 UI。
 */

import { confirmLearning } from "@/lib/confirm-learning";
import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  Camera,
  Check,
  FileUp,
  FileText,
  Loader2,
  Mic,
  PenLine,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
} from "lucide-react";
import FeatureDisabled from "@/components/tutor/FeatureDisabled";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import TutorSpeakButton from "@/components/tutor/TutorSpeakButton";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import WritingCameraDialog from "@/components/camera/WritingCameraDialog";
import VoiceRecordOverlay from "@/components/chat/home/VoiceRecordOverlay";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";
import { useSttReadiness } from "@/lib/stt-readiness";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import {
  createWritingDocument,
  deleteWritingDocument,
  editWritingText,
  importWritingDocument,
  listWritingDocuments,
  getWritingDocument,
  saveWritingDocument,
  type WritingDocument,
} from "@/lib/tutor-study-api";

const ACTIONS = [
  { id: "proofread", label: "批改作文" },
  { id: "rewrite", label: "重写更通顺" },
  { id: "polish", label: "润色" },
  { id: "shorten", label: "压缩精简" },
  { id: "expand", label: "扩写补充" },
];

function TutorWritingPageInner() {
  const { activeProfile } = useTutorProfile();
  const [docs, setDocs] = useState<WritingDocument[]>([]);
  const [selected, setSelected] = useState<WritingDocument | null>(null);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const dirty = Boolean(selected && (title !== selected.title || content !== selected.content));
  const [revision, setRevision] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [instruction, setInstruction] = useState("");
  const [resultText, setResultText] = useState("");
  const [resultAction, setResultAction] = useState("");
  const [notice, setNotice] = useState("");
  const [cameraOpen, setCameraOpen] = useState(false);
  const [importing, setImporting] = useState(false);
  const contentRef = useRef<HTMLTextAreaElement | null>(null);
  const importRef = useRef<HTMLInputElement | null>(null);
  const sttReady = useSttReadiness();

  // The list contains previews only. Never put a preview in the editor or
  // allow it to be saved over the document body.
  const requestId = useRef(0);
  const loadList = useCallback(async (keepId?: string) => {
    const current = ++requestId.current;
    const owner = activeProfile.id;
    setLoading(true);
    setError("");
    try {
      const { documents } = await listWritingDocuments(owner);
      if (requestId.current !== current) return;
      const list = documents || [];
      setDocs(list);
      const target = list.find(d => d.id === (keepId ?? selected?.id)) ?? list[0];
      const full = target ? (await getWritingDocument(target.id, owner)).document : null;
      if (requestId.current !== current) return;
      if (target && (!full || typeof full.content !== "string")) throw new Error("正文暂时打不开，请刷新重试。");
      setSelected(full);
      setTitle(full?.title ?? "");
      setContent(full?.content ?? "");
      setRevision(full?.revision ?? null);
    } catch {
      if (requestId.current === current) setError("正文暂时打不开，请刷新重试。");
    } finally {
      if (requestId.current === current) setLoading(false);
    }
  }, [selected?.id, activeProfile.id]);

  useEffect(() => {
    setSelected(null);
    setDocs([]);
    setTitle("");
    setContent("");
    setResultText("");
    setNotice("");
    void loadList();
    return () => { requestId.current++; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeProfile.id]);

  const selectDoc = (doc: WritingDocument) => {
    recorder.cancel();
    setSelected(doc);
    setTitle(doc.title || "");
    setContent(doc.content || "");
    setRevision(doc.revision ?? 0);
    setResultText("");
    setNotice("");
    setError("");
  };

  const appendAtCursor = useCallback(
    async (rawText: string, sourceTitle?: string) => {
      const clean = String(rawText || "").trim();
      if (!clean) return;
      if (!selected) {
        const res = await createWritingDocument({
          title: sourceTitle || "新文档",
          content: clean,
        });
        const listRes = await listWritingDocuments();
        setDocs(listRes.documents || []);
        setSelected(res.document);
        setTitle(res.document.title);
        setContent(res.document.content || "");
        setRevision(res.document.revision ?? 0);
        setResultText("");
        setNotice("已新建文档并写入内容，记得点保存");
        return;
      }
      const textarea = contentRef.current;
      const start = textarea?.selectionStart ?? content.length;
      const end = textarea?.selectionEnd ?? content.length;
      const needsBreak = start > 0 && content[start - 1] !== "\n" ? "\n" : "";
      const inserted = needsBreak + clean;
      const next = content.slice(0, start) + inserted + content.slice(end);
      setContent(next);
      setNotice("已插入文本，记得点保存");
      requestAnimationFrame(() => {
        if (!textarea) return;
        textarea.focus();
        const caret = start + inserted.length;
        try {
          textarea.setSelectionRange(caret, caret);
        } catch {
          /* ignore */
        }
      });
    },
    [content, selected],
  );

  const handleVoiceTranscript = useCallback(
    (text: string) => {
      void appendAtCursor(text, "语音记录").catch((err) => {
        setError(err instanceof Error ? err.message : "语音内容写入失败");
      });
    },
    [appendAtCursor],
  );
  const recorder = useVoiceRecorder(handleVoiceTranscript);

  const handleImportFiles = useCallback(
    async (files: FileList | null) => {
      if (!files || !files.length || importing) return;
      if (dirty && !await confirmLearning("导入会打开另一篇文档，当前修改还没有保存。确定导入吗？", "导入")) {
        if (importRef.current) importRef.current.value = "";
        return;
      }
      setImporting(true);
      setError("");
      setNotice("");
      try {
        let last: WritingDocument | null = null;
        for (const file of Array.from(files)) {
          const res = await importWritingDocument(file);
          last = res.document;
          setDocs((prev) => [res.document, ...prev.filter((item) => item.id !== res.document.id)]);
        }
        if (last) {
          selectDoc(last);
          setNotice(`已导入「${last.title || "文档"}」，可直接编辑或让助手批改`);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "导入失败");
      } finally {
        setImporting(false);
        if (importRef.current) importRef.current.value = "";
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [importing, dirty],
  );

  const handlePhotoText = useCallback(
    (text: string) => {
      void appendAtCursor(text, "拍照记录").catch((err) => {
        setError(err instanceof Error ? err.message : "识别内容写入失败");
      });
    },
    [appendAtCursor],
  );


  const createDoc = async () => {
    if (busy) return;
    if (dirty && !await confirmLearning("新建文档会丢失未保存的修改。确定继续吗？", "新建文档")) return;
    setBusy("create");
    setNotice("");
    setError("");
    try {
      const res = await createWritingDocument({ title: "新作文 / 笔记", content: "" });
      const listRes = await listWritingDocuments();
      setDocs(listRes.documents || []);
      setSelected(res.document);
      setTitle(res.document.title);
      setContent(res.document.content || "");
      setRevision(res.document.revision ?? 0);
      setResultText("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "创建失败");
    } finally {
      setBusy("");
    }
  };

  const save = async () => {
    if (!selected || busy) return;
    setBusy("save");
    setNotice("");
    setError("");
    try {
      const res = await saveWritingDocument(selected.id, {
        title: title.trim() || "未命名",
        content,
        expected_revision: revision ?? selected.revision ?? 0,
      });
      setSelected(res.document);
      setRevision(res.document.revision ?? 0);
      setNotice("已保存");
      await loadList(res.document.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存失败（可能在其他地方被修改，刷新后再试）");
    } finally {
      setBusy("");
    }
  };

  const runAction = async (action: string) => {
    if (!content.trim() || busy) {
      if (!content.trim()) setError("先写一点内容再让助手处理");
      return;
    }
    setBusy(action);
    setError("");
    setResultText("");
    setResultAction(action);
    try {
      const res = await editWritingText({
        text: content,
        action,
        instruction: instruction.trim(),
        subject: "",
      });
      setResultText(res.text || "");
      if (res.document) {
        setSelected(res.document);
        setRevision(res.document.revision ?? 0);
        await loadList(res.document.id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "写作助手暂时不可用");
    } finally {
      setBusy("");
    }
  };

  const applyResult = () => {
    if (!resultText.trim()) return;
    setContent(resultText);
    setResultText("");
    setNotice("已应用到编辑器，记得点保存");
  };

  const removeDoc = async (doc: WritingDocument) => {
    if (!await confirmLearning(`确定删除「${doc.title || "未命名"}」吗？`)) return;
    try {
      await deleteWritingDocument(doc.id);
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除失败");
    }
  };

  return (
    <div className="lt-page lt-scroll">
      <header className="lt-page-head">
        <div>
          <p className="lt-eyebrow">写作助手 · {activeProfile.name}</p>
          <h1 className="lt-h1 mt-1">写作文或整理笔记</h1>
          <p className="lt-sub">先写标题和正文，点「保存」后再切换文档。文件保存在本机当前档案里，批改和润色需要在线模型。</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="lt-btn lt-btn-soft" onClick={async () => { if (!dirty || await confirmLearning("刷新会丢失未保存的修改。确定刷新吗？", "刷新")) void loadList(); }} disabled={Boolean(busy) || loading}>
            <RefreshCw size={14} /> 刷新
          </button>
          <button type="button" className="lt-btn lt-btn-primary" onClick={() => void createDoc()} disabled={loading || Boolean(busy)}>
            {busy === "create" ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} />} 新建文档
          </button>
        </div>
      </header>

      {error ? (
        <div className="rounded-xl border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">
          {error}
        </div>
      ) : null}
      {notice && !(dirty && notice === "已保存") ? <p role="status" className="text-sm text-[var(--lt-teal)]">{notice}</p> : null}

      {loading ? (
        <div className="flex items-center justify-center gap-2 py-12 text-[12.5px] text-[var(--lt-muted)]">
          <Loader2 size={15} className="animate-spin" /> 正在加载文档…
        </div>
      ) : (
        <div className="grid gap-3 lg:grid-cols-[250px_1fr]">
          <aside className="space-y-2">
            <section className="lt-card p-3">
              <div className="text-[11px] text-[var(--lt-muted)]">我的文档（{docs.length}）</div>
              {docs.length === 0 ? (
                <p className="mt-2 text-[12px] text-[var(--lt-muted)]">还没有文档，点“新建文档”开始写。</p>
              ) : (
                <div className="mt-2 space-y-1">
                  {docs.map((doc) => (
                    <div
                      key={doc.id}
                      className={`flex items-center gap-1 rounded-lg border px-2 py-1.5 ${
                        selected?.id === doc.id
                          ? "border-[var(--lt-indigo)]/50 bg-[rgba(139,155,240,0.10)]"
                          : "border-[var(--lt-line)] bg-[var(--lt-surface)]"
                      }`}
                    >
                      <button type="button" className="min-w-0 flex-1 text-left" disabled={Boolean(busy)} onClick={async () => {
                        if (selected?.id === doc.id) return;
                        if (dirty && !await confirmLearning("切换文档会丢失未保存的修改。确定切换吗？", "切换文档")) return;
                        recorder.cancel();
                        setResultText("");
                        setNotice("");
                        void loadList(doc.id);
                      }}>
                        <span className="block truncate text-[12px] font-medium">{doc.title || "未命名"}</span>
                        <span className="block truncate text-[10px] text-[var(--lt-muted)]">{doc.preview || "空文档"}</span>
                      </button>
                      <button type="button" className="lt-btn lt-btn-soft lt-btn-sm" onClick={() => void removeDoc(doc)}>
                        <Trash2 size={11} />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </section>
            <Link href="/tutor/practice" className="lt-link text-[12px]">去练习中心 →</Link>
          </aside>

          <main className="space-y-3">
            {!selected ? (
              <div className="lt-card p-6">
                <div className="lt-empty">
                  <span className="lt-empty-icon"><PenLine size={22} /></span>
                  <div className="text-[14px] font-semibold">还没有打开的文档</div>
                  <p className="text-[12px] text-[var(--lt-muted)]">新建一个文档，或者从左侧选一个已有的开始写。</p>
                </div>
              </div>
            ) : (
              <>
                <section className="lt-card p-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <input data-voice="off"
                      disabled={Boolean(busy) || importing}
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      placeholder="标题"
                      className="min-w-[200px] flex-1 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[13px] font-medium"
                    />
                    <TutorInputAssist
                      compact
                      disabled={Boolean(busy)}
                      photoTitle="拍摄标题"
                      photoHint="拍下作文题目或标题文字，识别后填入标题。"
                      onText={(text) => setTitle((prev) => `${prev}${prev ? " " : ""}${text}`.slice(0, 80))}
                    />
                    <button type="button" className="lt-btn lt-btn-primary" onClick={() => void save()} disabled={Boolean(busy) || loading}>
                      {busy === "save" ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />} 保存
                    </button>
                    {dirty && <span role="status" className="text-sm text-[var(--lt-muted)]">有修改未保存</span>}
                    <TutorSpeakButton text={content} label="朗读全文" />
                  </div>
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      className="lt-btn lt-btn-soft lt-btn-sm"
                      onClick={recorder.toggle}
                      disabled={Boolean(busy) || recorder.state === "transcribing" || sttReady === false}
                      title={sttReady === false ? "未配置语音识别（STT），请先在设置里配置" : "语音录入，自动转成文字"}
                    >
                      {recorder.state === "transcribing" ? (
                        <Loader2 size={13} className="animate-spin" />
                      ) : (
                        <Mic size={13} />
                      )}
                      {recorder.state === "transcribing"
                        ? "转写中…"
                        : recorder.state === "recording"
                          ? "结束录音"
                          : "语音输入"}
                    </button>
                    <button
                      type="button"
                      className="lt-btn lt-btn-soft lt-btn-sm"
                      onClick={() => setCameraOpen(true)}
                      disabled={Boolean(busy) || recorder.state === "recording"}
                    >
                      <Camera size={13} /> 拍照输入
                    </button>
                    <button
                      type="button"
                      className="lt-btn lt-btn-soft lt-btn-sm"
                      onClick={() => importRef.current?.click()}
                      disabled={Boolean(busy) || importing}
                    >
                      {importing ? <Loader2 size={13} className="animate-spin" /> : <FileUp size={13} />}
                      {importing ? "导入中…" : "导入文档"}
                    </button>
                    <input
                      ref={importRef}
                      type="file"
                      multiple
                      accept=".txt,.md,.docx,.pdf,.pptx,.xlsx,.epub,text/plain,text/markdown,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                      className="hidden"
                      onChange={(event) => void handleImportFiles(event.target.files)}
                    />
                    <span className="text-[10.5px] text-[var(--lt-muted)]">
                      支持打字、语音、拍照识别或导入 txt / md / docx / pdf 等文件
                    </span>
                  </div>
                  <div className="relative mt-2">
                    <textarea data-voice="off"
                      ref={contentRef}
                      value={content}
                      onChange={(e) => setContent(e.target.value)}
                      placeholder="在这里写作文、读书笔记或学习总结…"
                      disabled={Boolean(busy) || importing || recorder.state === "recording"}
                      className="min-h-[260px] w-full resize-y rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-3 text-[13.5px] leading-relaxed outline-none focus:border-[var(--lt-indigo)]/50 disabled:opacity-70"
                    />
                    {recorder.state === "recording" ? (
                      <VoiceRecordOverlay
                        levelsRef={recorder.levelsRef}
                        onCancel={recorder.cancel}
                        onSend={recorder.stop}
                      />
                    ) : null}
                  </div>
                  {recorder.error ? (
                    <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--lt-coral)]">{recorder.error}</p>
                  ) : null}
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <input data-voice="off"
                      value={instruction}
                      onChange={(e) => setInstruction(e.target.value)}
                      placeholder="额外要求（可选）：例如更口语、突出论点、控制 300 字"
                      className="min-w-[220px] flex-1 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
                    />
                    <TutorInputAssist
                      compact
                      disabled={Boolean(busy)}
                      photoTitle="拍摄要求"
                      photoHint="拍下老师写的写作要求或评分标准，识别后填入。"
                      onText={(text) => setInstruction((prev) => `${prev}${prev ? " " : ""}${text}`.slice(0, 200))}
                    />
                  </div>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {ACTIONS.map((action) => (
                      <button
                        key={action.id}
                        type="button"
                        className="lt-btn lt-btn-soft lt-btn-sm"
                        onClick={() => void runAction(action.id)}
                        disabled={Boolean(busy)}
                      >
                        {busy === action.id ? <Loader2 size={12} className="animate-spin" /> : <Sparkles size={12} />}
                        {action.label}
                      </button>
                    ))}
                  </div>
                </section>

                {busy && ACTIONS.some((a) => a.id === busy) ? (
                  <div className="lt-card flex items-center gap-2 p-4 text-[12.5px] text-[var(--lt-muted)]">
                    <Loader2 size={15} className="animate-spin" /> 写作助手正在处理，请稍候…
                  </div>
                ) : null}

                {resultText ? (
                  <section className="lt-card p-4">
                    <div className="lt-section-head">
                      <h2 className="lt-section-title">
                        <FileText size={14} /> 助手结果（{ACTIONS.find((a) => a.id === resultAction)?.label || resultAction}）
                      </h2>
                      <div className="flex items-center gap-2">
                        <TutorSpeakButton text={resultText} label="朗读结果" />
                        <button type="button" className="lt-btn lt-btn-primary lt-btn-sm" onClick={applyResult}>
                          应用到编辑器
                        </button>
                      </div>
                    </div>
                    <div className="whitespace-pre-wrap text-[13px] leading-relaxed">{resultText}</div>
                  </section>
                ) : null}
              </>
            )}
          </main>
        </div>
      )}

      <WritingCameraDialog
        open={cameraOpen}
        onClose={() => setCameraOpen(false)}
        onRecognized={handlePhotoText}
      />
    </div>
  );
}

export default function TutorWritingPage() {
  const flags = useFeatureFlags();
  if (!flags.tutorWriting) {
    return (
      <FeatureDisabled
        title="协作写作入口已隐藏"
        description="本阶段写作栏目暂时下线，已保存的写作文档仍保留在本机数据中；问一道题、练习中心等能力不受影响。如需恢复，可在本机配置 linkey_features.json 开启 tutor_writing。"
      />
    );
  }
  return <TutorWritingPageInner />;
}

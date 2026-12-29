"use client";
/**
 * LinkTutor · 资料架（2026-11-20；2026-12-12 接入知识库）。
 * 家长购买的 PDF/读物，本地保存、本地打开；可选「收进知识库」——
 * 收进后问林老师回答时能引用这本教材（零选择创建，见 lib/tutor-kb.ts）。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import TextbookPlan from "@/components/tutor/TextbookPlan";
import { StartNote, useLinkedNotes, noteHref } from "@/components/tutor/StudyLinks";
import Link from "next/link";
import {getActiveChildId} from "@/lib/tutor-profile-api";
import {uploadReadingMaterial} from "@/lib/tutor-study-api";
import { useRouter } from "next/navigation";
import { AlertCircle, BadgeCheck, BookOpen, FileText, Loader2, MessageSquare, Trash2, Upload } from "lucide-react";
import { apiFetch, apiUrl } from "@/lib/api";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import FeatureDisabled from "@/components/tutor/FeatureDisabled";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import ShelfTabs from "@/components/tutor/ShelfTabs";
import { getKnowledgeBaseIngestStatus } from "@/features/knowledge/api/files";
import {
  findStudentKb,
  ingestMaterialIntoStudentKb,
  materialKey,
  parseKbList,
  studentKbFailureMessage,
  studentKbIsProcessing,
  studentKbName,
  type IngestResult,
} from "@/lib/tutor-kb";

interface Material {
  id: string;
  name: string;
  size: number;
  mtime: number;
  ext: string;
}

function fmtSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${bytes} B`;
}

function TutorMaterialsPageInner() {
  const router = useRouter();
  const canRead = useFeatureFlags().tutorReadingCenter;
  const [opening,open] = useState("");
  const { activeProfile, loading: profileLoading } = useTutorProfile();
  const linked = useLinkedNotes(activeProfile.id);
  // 每个学习档案一个独立教材库：不同孩子/年级的资料不混检。
  const kbName = studentKbName(activeProfile);
  const materialKeyFor = (item: Material) =>
    `${kbName}:${materialKey(item.name, item.size, item.mtime)}`;
  const [items, setItems] = useState<Material[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<Material | null>(null);
  const [error, setError] = useState("");
  const fileRef = useRef<HTMLInputElement | null>(null);
  // 收进知识库的逐项状态；已完成的记入 localStorage，跨会话显示徽标。
  const [ingestState, setIngestState] = useState<Record<string, "ingesting" | "error">>({});
  // 以服务端索引为准：已收进 ≠ 已可检索。失败/处理中都要如实显示。
  const [kbFiles, setKbFiles] = useState<Record<string, { state: string; chunks: number }>>({});
  const [kbChecked, setKbChecked] = useState(false);
  // 教材库初始化/索引失败（如嵌入模型套餐过期）必须出现在资料架，
  // 否则“收进教材库”看似成功、实际 0 条可检索。
  const [kbFailure, setKbFailure] = useState("");
  const [kbProcessing, setKbProcessing] = useState(false);

  const refreshKbStatus = useCallback(async () => {
    try {
      const res = await apiFetch(apiUrl("/api/knowledge-bases/list"), {
        cache: "no-store",
      });
      if (!res.ok) throw new Error("知识库列表获取失败");
      const kb = findStudentKb(parseKbList(await res.json()), kbName);
      if (!kb) {
        setKbFailure("");
        setKbProcessing(false);
        setKbFiles({});
        return;
      }
      setKbFailure(studentKbFailureMessage(kb));
      setKbProcessing(studentKbIsProcessing(kb));
      const status = await getKnowledgeBaseIngestStatus(kbName);
      const next: Record<string, { state: string; chunks: number }> = {};
      for (const file of status.files ?? []) {
        const key = file.name.split("/").pop() || file.name;
        next[key] = { state: file.state, chunks: file.chunks ?? 0 };
      }
      setKbFiles(next);
    } catch {
      // 状态查询失败不挡资料架：卡片会显示“状态未知”
    } finally {
      setKbChecked(true);
    }
  }, [kbName]);

  useEffect(() => {
    setKbChecked(false);
    void refreshKbStatus();
  }, [refreshKbStatus]);

  // 入库是后台任务：KB 处理中或文件处于 processing 时轮询几次，
  // 让徽标从“入库中”如实落到“可检索 / 入库失败”。
  useEffect(() => {
    if (
      !kbProcessing &&
      !Object.values(kbFiles).some((row) => row.state === "processing")
    ) {
      return;
    }
    const timer = window.setInterval(() => void refreshKbStatus(), 3000);
    return () => window.clearInterval(timer);
  }, [kbFiles, kbProcessing, refreshKbStatus]);

  const ingest = async (item: Material) => {
    const key = materialKeyFor(item);
    if (ingestState[key] === "ingesting") return;
    setIngestState((prev) => ({ ...prev, [key]: "ingesting" }));
    setError("");
    const file = await fetchMaterialFile(item);
    if (!file) {
      setIngestState((prev) => ({ ...prev, [key]: "error" }));
      setError("读取本机文件失败，请重试。");
      return;
    }
    const result: IngestResult = await ingestMaterialIntoStudentKb(file, { kbName });
    if (result.ok) {
      setIngestState((prev) => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
      await refreshKbStatus();
    } else {
      setError(result.error || "收进知识库失败，请重试。");
      setIngestState((prev) => ({ ...prev, [key]: "error" }));
    }
  };

  const statusFor = (item: Material): "indexed" | "processing" | "ingesting" | "failed" | "pending" | "unknown" => {
    const key = materialKeyFor(item);
    if (ingestState[key] === "ingesting") return "ingesting";
    const base = item.name.split("/").pop() || item.name;
    const state = kbFiles[base]?.state;
    if (state === "indexed") return "indexed";
    if (state === "processing") return "processing";
    if (kbFailure && (state === "not_indexed" || state === "error" || ingestState[key] === "error")) {
      return "failed";
    }
    if (state === "not_indexed" || state === "error") return "pending";
    return kbChecked ? "pending" : "unknown";
  };

  const ingestAll = async () => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      for (const item of items) {
        const status = statusFor(item);
        if (
          status === "indexed" ||
          status === "processing" ||
          status === "ingesting"
        ) {
          continue;
        }
        await ingest(item);
      }
      await refreshKbStatus();
    } finally {
      setBusy(false);
    }
  };

  // 打开 = 应用内全屏查看器。桌面壳会拦截 window.open / 系统浏览器外链，
  // 之前直接交给系统浏览器会出现"点了没反应"；/viewer 是同源站内路由，
  // PDF/图片/文本用 inline=1 直接嵌在 iframe 里显示。
  const openMaterial = (item: Material) => {
    const fileUrl = new URL(
      apiUrl(`/api/materials/${item.id}`),
      window.location.href,
    );
    fileUrl.searchParams.set("inline", "1");
    router.push(
      `/viewer?url=${encodeURIComponent(fileUrl.pathname + fileUrl.search)}` +
        `&title=${encodeURIComponent(item.name)}`,
    );
  };

  // 资料架文件只在本机；从同源端点取回 File 交给入库封装。
  const fetchMaterialFile = async (item: Material): Promise<File | null> => {
    try {
      const url = new URL(apiUrl(`/api/materials/${item.id}`), window.location.href).toString();
      const res = await apiFetch(url);
      if (!res.ok) return null;
      // 文件被删/改名时，后端以 200 + JSON 错误体返回 {"ok":false,...}。
      // 这种响应不是材料内容，绝不能包成 File 收进知识库。
      const contentType = res.headers.get("content-type") || "";
      if (contentType.includes("application/json")) return null;
      return new File([await res.blob()], item.name, {
        lastModified: item.mtime * 1000,
      });
    } catch {
      return null;
    }
  };
  async function readLocal(item:Material){
    const owner=activeProfile.id;
    if(busy||opening||profileLoading||owner!==getActiveChildId()) return;
    open(item.id); setError("");
    try{
      const file=await fetchMaterialFile(item);
      if(!file) throw Error();
      if(owner!==getActiveChildId())return;
      const {material}=await uploadReadingMaterial(file,owner);
      if(owner===getActiveChildId())router.push("/tutor/reading/"+encodeURIComponent(material.material_id));
    }catch{setError("这份资料暂时没能加入阅读中心。可以点「看原文件」继续看。")}
    finally{open("")}
  }


  const load = useCallback(async () => {
    try {
      const response = await apiFetch(apiUrl("/api/materials"));
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const res = (await response.json()) as {
        ok?: boolean;
        materials?: Material[];
      };
      if (res?.ok === false) throw new Error("materials unavailable");
      setItems(res.materials ?? []);
    } catch {
      setError("资料架加载失败，请稍后重试；一直失败就重启一下 LinKey。");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const upload = async (files: FileList | null) => {
    if (!files?.length || busy) return;
    setBusy(true);
    setError("");
    try {
      for (const file of Array.from(files)) {
        const body = new FormData();
        body.append("file", file);
        const res = (await (await apiFetch(apiUrl("/api/materials/upload"), {
          method: "POST",
          body,
        })).json()) as { ok?: boolean; error?: string };
        if (!res.ok) throw new Error(res.error || "上传失败");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "上传失败，请重试。");
    } finally {
      // Refresh even after a partial failure so already uploaded files show up.
      await load().catch(() => undefined);
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const remove = async (id: string) => {
    try {
      const response = await apiFetch(apiUrl(`/api/materials/${id}`), { method: "DELETE" });
      const data = response.ok ? await response.json().catch(() => null) : null;
      if (!response.ok || data?.ok === false) throw new Error("delete failed");
      setItems((prev) => prev.filter((item) => item.id !== id));
    } catch {
      setError("删除失败，请稍后重试；文件仍保留在资料架。");
    } finally {
      setPendingDelete(null);
    }
  };

  const pendingCount = items.filter((item) => {
    const status = statusFor(item);
    return (
      status !== "indexed" &&
      status !== "processing" &&
      status !== "ingesting" &&
      status !== "failed"
    );
  }).length;

  return (
    <div className="lt-page lt-page-narrow lt-scroll">
      <div className="pt-3">
        <ShelfTabs />
      </div>
      <header className="lt-page-head">
        <div>
          <p className="lt-eyebrow">资料架 · {activeProfile.name}</p>
          <h1 className="lt-h1 mt-1">把课本和讲义放在一起</h1>
          <p className="lt-sub">先点「添加资料」选文件。点「看原文件」直接看，或点「写笔记」记下问题。</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">

          <button
            type="button"
            onClick={() => router.push("/tutor/chat")}
            className="lt-btn lt-btn-soft"
          >
            <MessageSquare size={14} />
            去提问
          </button>
          {items.length > 0 && pendingCount > 0 ? (
            <button
              type="button"
              onClick={() => void ingestAll()}
              disabled={busy}
              className="lt-btn lt-btn-soft"
            >
              {busy ? <Loader2 size={14} className="animate-spin" /> : null}
              全部收进教材库
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            disabled={busy}
            className="lt-btn lt-btn-primary"
          >
            {busy ? <Loader2 size={14} className="animate-spin" /> : <Upload size={14} />}
            添加资料
          </button>
        </div>
        <input
          ref={fileRef}
          type="file"
          multiple
          accept=".pdf,.docx,image/*,.txt,.md"
          className="hidden"
          onChange={(event) => void upload(event.target.files)}
        />
      </header>

      <p className="text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
        原文件保存在本机。{canRead?"打开阅读后，阅读中心会单独保留一份，删除原文件不会删除阅读记录。":""}
      </p>

      {error ? (
        <div className="rounded-xl border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">
          {error}
        </div>
      ) : null}

      {kbFailure ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]"
        >
          <span className="min-w-0 flex-1">课本还能读，暂时不能让老师按教材查找。<details><summary>家长查看原因</summary>{kbFailure}</details></span>
          <Link href="/tutor/knowledge" className="lt-btn lt-btn-soft lt-btn-sm">
            查看教材库
          </Link>
        </div>
      ) : null}

      {loading ? (
        <div className="flex items-center justify-center gap-2 py-10 text-[12.5px] text-[var(--lt-muted)]">
          <Loader2 size={15} className="animate-spin" /> 正在整理资料架…
        </div>
      ) : items.length === 0 ? (
        <div className="lt-empty">
          <span className="lt-empty-icon"><BookOpen size={22} /></span>
          <div className="text-[14px] font-semibold">资料架还是空的</div>
          <p className="max-w-[42ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">
            先选一份课本或讲义。添加后点「看原文件」就能阅读，遇到疑问时写一条笔记。
          </p>
          <button type="button" onClick={() => fileRef.current?.click()} className="lt-btn lt-btn-primary lt-btn-sm mt-1">
            添加第一份资料
          </button>
        </div>
      ) : (
        <div className="lk-materials">
          {items.map((item) => (
            <article key={item.id} className="lt-card p-4">
              <div className="flex items-center gap-3">
              <span className="grid h-10 w-10 flex-none place-items-center rounded-xl bg-[rgba(201,164,74,0.12)] text-[#a9761f]">
                <FileText size={17} strokeWidth={1.8} />
              </span>
              <div className="min-w-0 flex-1">
                <h2 className="break-all text-base font-semibold text-[var(--lt-ink)]">{item.name}</h2>
                <div className="mt-0.5 text-[10.5px] text-[var(--lt-muted)]">
                  {linked.filter(n=>n.material?.id===item.id).map((n,i)=><Link key={n.id} href={noteHref(n.id)} className="mr-2 mb-1 inline-block rounded bg-[var(--lt-surface-2)] px-2 py-1 underline">笔记 {i+1}</Link>)}
                  {fmtSize(item.size)} · {new Date(item.mtime * 1000).toLocaleDateString()}
                </div>
              </div>
              </div>
              <div className="lk-material-actions">
              {canRead && /\.(pdf|docx|md|txt|epub|html?)$/i.test(item.name) && <button className="lt-btn lt-btn-primary" disabled={!!opening||busy||profileLoading} onClick={()=>void readLocal(item)}><BookOpen size={16}/>{opening===item.id?"正在打开…":"打开阅读"}</button>}
              {!profileLoading && <TextbookPlan key={activeProfile.id} profile={activeProfile.id} id={item.id} name={item.name}/>}
              {!profileLoading && <StartNote profile={activeProfile.id} label="写笔记" seed={{material:{id:item.id,name:item.name},source:"/tutor/materials",quote:item.name}}/>}
              {(() => {
                const status = statusFor(item);
                if (status === "indexed") {
                  return (
                    <span
                      className="inline-flex items-center gap-1 rounded-md bg-[rgba(106,168,79,0.12)] px-2 py-1 text-[10.5px] font-medium text-[#4c7a34]"
                      title="这份资料已经进入教材库，问林老师能检索到"
                    >
                      <BadgeCheck size={12} /> 已收进教材库
                    </span>
                  );
                }
                if (status === "processing" || status === "ingesting") {
                  return (
                    <span className="inline-flex items-center gap-1 rounded-md bg-amber-500/10 px-2 py-1 text-[10.5px] font-medium text-amber-700 dark:text-amber-300">
                      <Loader2 size={12} className="animate-spin" />
                      {status === "ingesting" ? "收进中…" : "入库中…"}
                    </span>
                  );
                }
                if (status === "failed") {
                  return (
                    <span
                      className="inline-flex items-center gap-1 rounded-md bg-[rgba(225,91,56,0.1)] px-2 py-1 text-[10.5px] font-medium text-[var(--lt-coral)]"
                      title="已收进教材库，但索引失败，暂时不能被引用"
                    >
                      <AlertCircle size={12} /> 入库失败
                    </span>
                  );
                }
                return (
                  <button
                    type="button"
                    onClick={() => void ingest(item)}
                    disabled={busy}
                    className="lt-btn lt-btn-soft lt-btn-sm"
                  >
                    收进教材库
                  </button>
                );
              })()}
              <button
                type="button"
                onClick={() => openMaterial(item)}
                className="lt-btn lt-btn-soft lt-btn-sm"
              >
                看原文件
              </button>
              <button
                type="button"
                onClick={() => setPendingDelete(item)}
                className="grid h-8 w-8 place-items-center rounded-lg text-[var(--lt-muted)] hover:bg-[rgba(225,91,56,0.08)] hover:text-[var(--lt-coral)]"
                aria-label={`删除 ${item.name}`}
              >
                <Trash2 size={13} />
              </button>
              </div>
            </article>
          ))}
        </div>
      )}

      {pendingDelete ? (
        <div role="presentation" tabIndex={-1} className="lt-dialog-backdrop fixed inset-0 z-[80] flex items-center justify-center p-4" onClick={() => setPendingDelete(null)} onKeyDown={(event) => { if (event.key === "Escape") setPendingDelete(null); }}>
          <div
            role="dialog"
            aria-modal="true"
            aria-label="删除资料"
            className="lt-card w-full max-w-[380px] p-5"
            onClick={(event) => event.stopPropagation()}
          >
            <h2 className="text-[16px] font-semibold">从资料架删除这份资料？</h2>
            <p className="mt-1.5 text-[12px] leading-relaxed text-[var(--lt-muted)]">
              「{pendingDelete.name}」的原文件也会一起删除，无法恢复。
            </p>
            {statusFor(pendingDelete) === "indexed" ||
            statusFor(pendingDelete) === "processing" ? (
              <p className="mt-1.5 rounded-md bg-amber-500/10 px-2 py-1.5 text-[11.5px] leading-relaxed text-amber-700 dark:text-amber-300">
                教材库里还有一份副本；删除这里的原文件不会让它停止被引用。
                如需彻底移除，请到「教材库 → 资料」里删除那份副本。
              </p>
            ) : null}
            <div className="mt-4 flex justify-end gap-2">
              <button type="button" onClick={() => setPendingDelete(null)} className="lt-btn lt-btn-soft lt-btn-sm">
                取消
              </button>
              <button type="button" onClick={() => void remove(pendingDelete.id)} className="lt-btn lt-btn-primary lt-btn-sm">
                删除
              </button>
            </div>
          </div>
        </div>
      ) : null}

      <p className="pb-4 text-center text-[10.5px] text-[var(--lt-muted)]">
        资料仅限家庭个人使用；请勿把受版权保护的读物转发或用于商业分发。
      </p>
    </div>
  );
}

export default function TutorMaterialsPage() {
  const flags = useFeatureFlags();
  if (!flags.tutorMaterials) {
    return (
      <FeatureDisabled
        title="资料架入口已隐藏"
        description="本阶段资料架暂时下线，已上传的文件仍保留在本机数据中；阅读中心、复习书等能力不受影响。如需恢复，可在本机配置 linkey_features.json 开启 tutor_materials。"
      />
    );
  }
  return <TutorMaterialsPageInner />;
}

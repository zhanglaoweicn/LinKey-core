"use client";
/**
 * LinkTutor · 阅读中心（按学习档案隔离的 PDF/EPUB/文本阅读）
 *
 * 后端复用 DeepTutor Reading Engine 的解析/定位/书签/批注/进度能力；
 * 页面为 LinkTutor 学生壳自有 UI，不复用上游阅读页面。
 */

import { confirmLearning } from "@/lib/confirm-learning";
import { useCallback, useEffect, useRef, useState } from "react";
import FamilyPreference, { familyMode } from "@/components/tutor/FamilyPreference";
import ReadingQuestions from "@/components/tutor/ReadingQuestions";
import ShelfTabs from "@/components/tutor/ShelfTabs";
import Link from "next/link";
import { BookOpen, Loader2, RefreshCw, Trash2, Upload } from "lucide-react";
import FeatureDisabled from "@/components/tutor/FeatureDisabled";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";
import {
  deleteReadingMaterial,
  listReadingMaterials,
  uploadReadingMaterial,
  type ReadingMaterial,
} from "@/lib/tutor-study-api";

function TutorReadingPageInner() {
  const { activeProfile } = useTutorProfile();
  const flags = useFeatureFlags();
  const [materials, setMaterials] = useState<ReadingMaterial[]>([]);
  const [filter,choose]=useState("全部");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const fileRef = useRef<HTMLInputElement | null>(null);

  const latestRequest = useRef(0);
  const load = useCallback(async () => {
    const request = ++latestRequest.current;
    setError("");
    try {
      const res = await listReadingMaterials(activeProfile.id);
      if (request !== latestRequest.current) return;
      setMaterials(res.materials || []);
    } catch (err) {
      if (request === latestRequest.current) setError(err instanceof Error ? err.message : "阅读资料加载失败");
    }
  }, [activeProfile.id]);

  useEffect(() => {
    let alive = true;
    setMaterials([]);
    setLoading(true);
    void load().finally(() => {
      if (alive) setLoading(false);
    });
    return () => {
      alive = false;
      latestRequest.current++;
    };
  }, [load, activeProfile.family_mode]);

  const upload = async (files: FileList | null) => {
    if (!files || !files.length || busy) return;
    setBusy(true);
    setError("");
    try {
      for (const file of Array.from(files)) {
        await uploadReadingMaterial(file, activeProfile.id);
      }
      choose("全部");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "上传失败");
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const remove = async (material: ReadingMaterial) => {
    if (!await confirmLearning(`确定删除阅读资料「${material.title || material.filename}」吗？`)) return;
    try {
      await deleteReadingMaterial(material.material_id, activeProfile.id);
      setMaterials((prev) => prev.filter((item) => item.material_id !== material.material_id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除失败");
    }
  };

  const threads = <ReadingQuestions parent={false} key={activeProfile.id} owner={activeProfile.id} name={activeProfile.name}/>;
  const visible=materials.filter(x=>filter==="全部"||(filter==="有书签"?x.bookmark_count:filter==="有批注"?x.annotation_count:x.position?.percentage));
  return (
    <div className="lt-page lt-scroll">
      {flags.tutorMaterials&&<ShelfTabs/>}
      <header className="lt-page-head">
        <div>
          <p className="lt-eyebrow">阅读中心 · {activeProfile.name}</p>
          <h1 className="lt-h1 mt-1">选一本书开始读</h1>
          <p className="lt-sub">点书名下的按钮接着读。记不住页码？加个书签，下次点一下就能回来。</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {flags.tutorMaterials ? (
            <Link href="/tutor/materials" className="lt-btn lt-btn-soft">回资料架</Link>
          ) : null}
          <button type="button" className="lt-btn lt-btn-soft" onClick={() => void load()}>
            <RefreshCw size={14} /> 刷新
          </button>
          <button type="button" className="lt-btn lt-btn-primary" onClick={() => fileRef.current?.click()} disabled={busy}>
            {busy ? <Loader2 size={14} className="animate-spin" /> : <Upload size={14} />} 上传资料
          </button>
          <input
            ref={fileRef}
            type="file"
            multiple
            accept=".pdf,.epub,.txt,.md,.docx,.html,.htm"
            className="hidden"
            onChange={(e) => void upload(e.target.files)}
          />
        </div>
      </header>
      <FamilyPreference key={"pref-"+activeProfile.id}/>
      {familyMode(activeProfile)==="optional" ? (
        <details key={"threads-"+activeProfile.id} className="lk-fold mt-2">
          <summary className="cursor-pointer">查看我的提问和回复</summary>
          {threads}
        </details>
      ):threads}

      {error ? (
        <div className="rounded-xl border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">
          {error}
        </div>
      ) : null}

      {loading ? (
        <div className="flex items-center justify-center gap-2 py-10 text-[12.5px] text-[var(--lt-muted)]">
          <Loader2 size={15} className="animate-spin" /> 正在加载阅读资料…
        </div>
      ) : materials.length === 0 ? (
        <div className="lt-card p-6">
          <div className="lt-empty">
            <span className="lt-empty-icon"><BookOpen size={22} /></span>
            <div className="text-[14px] font-semibold">还没有阅读资料</div>
            <p className="max-w-[44ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">
              上传教材、读物或讲义，系统会按页/章节切好；打开后可以逐页阅读、朗读和做批注。
            </p>
            <button type="button" className="lt-btn lt-btn-primary lt-btn-sm mt-1" onClick={() => fileRef.current?.click()}>
              上传第一份资料
            </button>
          </div>
        </div>
      ) : (
        <><div className="lk-picks">{["全部","读过的","有书签","有批注"].map(f=><button key={f} aria-pressed={filter===f} onClick={()=>choose(f)}>{f}</button>)}</div>
        <section className="lk-books grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {visible.map((material) => {
            const pct = Math.round((material.position?.percentage || 0) * 100);
            return (
              <article key={material.material_id} className="lt-card flex flex-col p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="break-all text-[16px] font-semibold">{material.title || material.filename}</h3>
                    <p className="mt-0.5 truncate text-[11px] text-[var(--lt-muted)]">{material.filename}</p>
                  </div>
                  <button type="button" className="lt-btn lt-btn-soft lt-btn-sm" title="删除" onClick={() => void remove(material)}>
                    <Trash2 size={12} />
                  </button>
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5 text-[10.5px] text-[var(--lt-muted)]">
                  <span className="lt-chip">{material.unit_count} {material.unit === "page" ? "页" : material.unit === "chapter" ? "章" : "节"}</span>
                  {pct > 0 ? <span className="lt-chip">已读 {pct}%</span> : null}
                  {material.bookmark_count ? <span className="lt-chip">书签 {material.bookmark_count}</span> : null}
                  {material.annotation_count ? <span className="lt-chip">批注 {material.annotation_count}</span> : null}
                </div>
                <div className="mt-3 flex items-center justify-between">
                  <span className="text-[10.5px] text-[var(--lt-muted)]">
                    {material.created_at ? new Date(material.created_at * 1000).toLocaleDateString() : ""}
                  </span>
                  <Link href={`/tutor/reading/${material.material_id}`} className="lt-btn lt-btn-primary lt-btn-sm">
                    {material.position?.locator && material.position.locator>1 ? "接着读 · 第 "+material.position.locator+(material.unit==="page"?" 页":material.unit==="chapter"?" 章":" 节") : "打开阅读"}
                  </Link>
                </div>
              </article>
            );
          })}
          {!visible.length && <button className="lt-btn lt-btn-soft" onClick={()=>choose("全部")}>没有符合条件的书，查看全部</button>}
        </section></>
      )}
    </div>
  );
}

export default function TutorReadingPage() {
  const flags = useFeatureFlags();
  if (!flags.tutorReadingCenter) {
    return (
      <FeatureDisabled
        title="阅读中心入口已隐藏"
        description="本阶段阅读中心暂时下线，已上传的阅读资料与批注仍保留在本机数据中。如需恢复，可在本机配置 linkey_features.json 开启 tutor_reading_center。"
      />
    );
  }
  return <TutorReadingPageInner />;
}

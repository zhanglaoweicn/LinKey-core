"use client";
/**
 * LinkTutor · 学习计划（掌握路径）
 *
 * 计划目标按弱项/掌握度证据排序；已掌握（K12 证据账本 L3+）会自动跳过。
 * 所有计划按当前档案 child_id 隔离存储。
 */

import { confirmLearning } from "@/lib/confirm-learning";
import { useCallback, useEffect, useState } from "react";
import { StartNote, useLinkedNotes, noteHref } from "@/components/tutor/StudyLinks";
import Link from "next/link";
import { setPendingPrompt } from "@/lib/pending-prompt";
import {
  Check,
  ChevronRight,
  Loader2,
  Plus,
  RefreshCw,
  Route,
  SkipForward,
  Trash2,
} from "lucide-react";
import RichInlineMarkdown from "@/components/common/RichInlineMarkdown";
import TutorInputAssist from "@/components/tutor/TutorInputAssist";
import { useTutorProfile } from "@/components/tutor/TutorProfileProvider";
import {
  addPlanObjective,
  deletePlan,
  fetchNextObjective,
  fetchTutorProfile,
  generatePlan,
  getPlan,
  listPlans,
  updatePlanObjective,
  type PlanNext,
  type StudyPlan,
  type TutorProfileData,
} from "@/lib/tutor-study-api";

const SUBJECTS = [
  { value: "", label: "综合" },
  { value: "math", label: "数学" },
  { value: "physics", label: "物理" },
  { value: "chemistry", label: "化学" },
  { value: "biology", label: "生物" },
  { value: "geography", label: "地理" },
  { value: "chinese", label: "语文" },
  { value: "english", label: "英语" },
];

function statusLabel(status: string): string {
  if (status === "mastered") return "已掌握";
  if (status === "skipped") return "已跳过";
  if (status === "learning") return "学习中";
  return "待学习";
}

export default function TutorPlanPage() {
  const { activeProfile, loading: profileLoading } = useTutorProfile();
  const linked = useLinkedNotes(activeProfile.id);

  const [plans, setPlans] = useState<StudyPlan[]>([]);
  const [selected, setSelected] = useState<StudyPlan | null>(null);
  const [next, setNext] = useState<PlanNext | null>(null);
  const [profileData, setProfileData] = useState<TutorProfileData | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [goal, setGoal] = useState("");
  const [subject, setSubject] = useState("");
  const [title, setTitle] = useState("");
  const [maxObjectives, setMaxObjectives] = useState(8);
  const [newObjective, setNewObjective] = useState("");

  const loadPlans = useCallback(async (keepId?: string) => {
    try {
      const res = await listPlans();
      const list = res.plans || [];
      setPlans(list);
      const targetId = keepId || selected?.id || list[0]?.id;
      if (targetId) {
        const detail = await getPlan(targetId);
        setSelected(detail.plan);
      } else {
        setSelected(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "计划加载失败");
    }
  }, [selected?.id]);

  const loadNext = useCallback(async (planId: string) => {
    try {
      setNext(await fetchNextObjective(planId));
    } catch {
      /* 下一步查询失败不阻断 */
    }
  }, []);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    setNotice("");
    void (async () => {
      try {
        const [plansRes, profileRes] = await Promise.all([
          listPlans(),
          fetchTutorProfile().catch(() => null),
        ]);
        if (!alive) return;
        setProfileData(profileRes);
        const list = plansRes.plans || [];
        setPlans(list);
        const requested = new URLSearchParams(location.search).get("plan");
        const initial = list.find(p => p.id === requested) || list[0];
        if(requested && initial?.id !== requested) setNotice("关联的学习计划已不可用");
        if (initial) {
          const detail = await getPlan(initial.id);
          if (!alive) return;
          setSelected(detail.plan);
          const nextRes = await fetchNextObjective(initial.id).catch(() => null);
          if (alive) setNext(nextRes);
        } else {
          setSelected(null);
          setNext(null);
        }
      } catch (err) {
        if (alive) setError(err instanceof Error ? err.message : "计划加载失败");
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [activeProfile.id]);

  useEffect(()=>{
    if(selected && !loading && location.hash.startsWith("#goal-")){
      document.getElementById(location.hash.slice(1))?.scrollIntoView({block:"center"});
    }
  },[selected,loading]);

  const selectPlan = async (planId: string) => {
    setBusy("select");
    setError("");
    try {
      const detail = await getPlan(planId);
      setSelected(detail.plan);
      setNext(await fetchNextObjective(planId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载失败");
    } finally {
      setBusy("");
    }
  };

  const handleGenerate = async () => {
    if (busy) return;
    setBusy("generate");
    setError("");
    setNotice("");
    try {
      const res = await generatePlan({
        goal: goal.trim(),
        subject,
        title: title.trim(),
        max_objectives: maxObjectives,
      });
      setNotice(`已生成计划「${res.plan.title}」，共 ${res.plan.objectives?.length || 0} 个目标`);
      setGoal("");
      setTitle("");
      await loadPlans(res.plan.id);
      await loadNext(res.plan.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "生成失败");
    } finally {
      setBusy("");
    }
  };

  const handleAddObjective = async () => {
    if (!selected || !newObjective.trim() || busy) return;
    setBusy("add");
    setError("");
    try {
      await addPlanObjective(selected.id, {
        title: newObjective.trim(),
        subject: selected.subject || subject,
      });
      setNewObjective("");
      await loadPlans(selected.id);
      await loadNext(selected.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "添加失败");
    } finally {
      setBusy("");
    }
  };

  const changeStatus = async (objectiveId: string, status: string) => {
    if (!selected || busy) return;
    setBusy(`obj-${objectiveId}`);
    setError("");
    try {
      await updatePlanObjective(objectiveId, status);
      await loadPlans(selected.id);
      await loadNext(selected.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "更新失败");
    } finally {
      setBusy("");
    }
  };

  const removePlan = async (plan: StudyPlan) => {
    if (!await confirmLearning(`确定删除学习计划「${plan.title}」吗？`)) return;
    try {
      await deletePlan(plan.id);
      setSelected(null);
      setNext(null);
      await loadPlans();
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除失败");
    }
  };

  const weakPoints = profileData?.weak_knowledge_points || [];

  return (
    <div className="lt-page lt-scroll">
      <header className="lt-page-head">
        <div>
          <p className="lt-eyebrow">学习计划 · {activeProfile.name}</p>
          <h1 className="lt-h1 mt-1">今天先练哪一项？</h1>
          <p className="lt-sub">先生成计划，再选一个目标。可以直接练习、请老师讲，也可以记笔记约好复习时间。</p>
        </div>
        <div className="flex items-center gap-2">
          <button type="button" className="lt-btn lt-btn-soft" onClick={() => void loadPlans(selected?.id)}>
            <RefreshCw size={14} /> 刷新
          </button>
          <Link href="/tutor/practice" className="lt-btn lt-btn-soft">去练习中心</Link>
        </div>
      </header>

      {error ? (
        <div className="rounded-xl border border-[var(--lt-coral)]/30 bg-[rgba(225,91,56,0.06)] px-3 py-2 text-[12px] text-[var(--lt-coral)]">
          {error}
        </div>
      ) : null}
      {notice ? <p className="text-[12px] text-[var(--lt-teal)]">{notice}</p> : null}

      <div className="grid gap-3 lg:grid-cols-[300px_1fr]">
        <aside className="space-y-3">
          <section className="lt-card p-4">
            <div className="lt-section-head">
              <h2 className="lt-section-title"><Route size={14} className="text-[var(--lt-indigo)]" /> 从薄弱点生成计划</h2>
            </div>
            <div className="space-y-2">
              <div>
                <input data-voice="off"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="计划名称（可选）"
                  className="w-full rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
                />
                <TutorInputAssist
                  className="mt-1.5"
                  disabled={busy === "generate"}
                  onText={(text) => setTitle((prev) => `${prev}${prev ? " " : ""}${text.replace(/\s+/g, " ").trim()}`.slice(0, 120))}
                />
              </div>
              <div>
                <textarea data-voice="off"
                  value={goal}
                  onChange={(e) => setGoal(e.target.value)}
                  rows={2}
                  placeholder="学习目标，例如：期末前补扎实一元一次方程（可语音说 / 拍课本 / 导入文档）"
                  className="w-full resize-y rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
                />
                <TutorInputAssist
                  className="mt-1.5"
                  disabled={busy === "generate"}
                  photoTitle="拍目标/教材"
                  photoHint="拍下课本目录、试卷或笔记，识别成学习目标文本。"
                  onText={(text) => setGoal((prev) => `${prev}${prev ? "\n" : ""}${text}`)}
                />
              </div>
              <div className="flex gap-2">
                <select
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  className="flex-1 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
                >
                  {SUBJECTS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
                </select>
                <label className="lk-count">目标上限<input
                  type="number"
                  min={1}
                  max={20}
                  value={maxObjectives}
                  onChange={(e) => setMaxObjectives(Math.max(1, Math.min(20, Number(e.target.value) || 8)))}
                  className="w-20 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
                  title="最多目标数"
                /></label>
              </div>
              <button type="button" className="lt-btn lt-btn-primary w-full" onClick={() => void handleGenerate()} disabled={busy === "generate"}>
                {busy === "generate" ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} />} 生成学习计划
              </button>
            </div>
            {weakPoints.length > 0 ? (
              <div className="mt-3 space-y-1.5">
                <div className="text-[11px] text-[var(--lt-muted)]">当前薄弱知识点</div>
                <div className="flex flex-wrap gap-1.5">
                  {weakPoints.slice(0, 6).map((point) => (
                    <button
                      key={point.kp_id}
                      type="button"
                      className="lt-chip"
                      title={`错题 ${point.mistake_count} 道 · 掌握度 L${point.mastery_level}`}
                      onClick={() => {
                        setGoal(point.title);
                        if (point.subject) setSubject(point.subject);
                      }}
                    >
                      {point.title}
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
          </section>

          <section className="lt-card p-4">
            <div className="lt-section-head">
              <h2 className="lt-section-title">我的计划</h2>
              <span className="text-[11px] text-[var(--lt-muted)]">{plans.length} 个</span>
            </div>
            {plans.length === 0 ? (
              <p className="text-[12px] text-[var(--lt-muted)]">还没有计划，用上面的表单生成一个。</p>
            ) : (
              <div className="space-y-1.5">
                {plans.map((plan) => (
                  <button
                    key={plan.id}
                    type="button"
                    onClick={() => void selectPlan(plan.id)}
                    className={`flex w-full items-center justify-between gap-2 rounded-xl border p-2 text-left text-[12.5px] ${
                      selected?.id === plan.id
                        ? "border-[var(--lt-indigo)]/50 bg-[rgba(139,155,240,0.10)]"
                        : "border-[var(--lt-line)] bg-[var(--lt-surface)]"
                    }`}
                  >
                    <span className="min-w-0">
                      <span className="block truncate font-medium">{plan.title}</span>
                      <span className="text-[10.5px] text-[var(--lt-muted)]">{plan.objective_count ?? 0} 个目标</span>
                    </span>
                    <ChevronRight size={13} className="shrink-0 text-[var(--lt-muted)]" />
                  </button>
                ))}
              </div>
            )}
          </section>
        </aside>

        <main className="space-y-3">
          {loading ? (
            <div className="flex items-center justify-center gap-2 py-16 text-[12.5px] text-[var(--lt-muted)]">
              <Loader2 size={15} className="animate-spin" /> 正在加载学习计划…
            </div>
          ) : !selected ? (
            <div className="lt-card p-6">
              <div className="lt-empty">
                <span className="lt-empty-icon"><Route size={22} /></span>
                <div className="text-[14px] font-semibold">从一个小目标开始</div>
                <p className="max-w-[44ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">
                  可以先在错题本记一道题，或写下想学会的内容，比如「学会两位数进位加法」。
                </p>
              </div>
            </div>
          ) : (
            <>
              <section className="lt-card p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="lt-eyebrow">{selected.subject || "综合"} · 学习计划</p>
                    <h2 className="lt-h1 mt-1 !text-[22px]">{selected.title}</h2>
                    {selected.goal ? <p className="lt-sub mt-1">目标：{selected.goal}</p> : null}
                  </div>
                  <button type="button" className="lt-btn lt-btn-soft lt-btn-sm" onClick={() => void removePlan(selected)}>
                    <Trash2 size={12} /> 删除计划
                  </button>
                </div>
                <div className="mt-3 grid grid-cols-3 gap-2 text-center">
                  <div className="rounded-xl border border-[var(--lt-line)] p-2">
                    <div className="lt-stat-num !text-[20px]">{selected.summary?.mastered ?? 0}</div>
                    <div className="text-[10.5px] text-[var(--lt-muted)]">已掌握</div>
                  </div>
                  <div className="rounded-xl border border-[var(--lt-line)] p-2">
                    <div className="lt-stat-num !text-[20px]">{selected.summary?.remaining ?? 0}</div>
                    <div className="text-[10.5px] text-[var(--lt-muted)]">待学习</div>
                  </div>
                  <div className="rounded-xl border border-[var(--lt-line)] p-2">
                    <div className="lt-stat-num !text-[20px]">{selected.summary?.skipped ?? 0}</div>
                    <div className="text-[10.5px] text-[var(--lt-muted)]">已跳过</div>
                  </div>
                </div>
                {next?.next ? (
                  <div className="mt-3 rounded-xl border border-[var(--lt-teal)]/40 bg-[rgba(39,160,140,0.06)] p-3">
                    <div className="text-[11px] text-[var(--lt-muted)]">计划下一步（已自动跳过已掌握目标）</div>
                    <div className="mt-1 text-[14px] font-semibold"><RichInlineMarkdown content={next.next.title} /></div>
                    <div className="mt-2 flex flex-wrap gap-2">
                      <Link href={`/tutor/practice?plan=${encodeURIComponent(selected.id)}`} className="lt-btn lt-btn-primary lt-btn-sm">去练习巩固</Link>
                      <Link href="/tutor/chat" onClick={e => { if (!e.metaKey && !e.ctrlKey && !e.shiftKey && next.next?.child_id === activeProfile.id) setPendingPrompt(`我正在学「${next.next.title}」，请先用一个例子讲讲思路。`); }} className="lt-btn lt-btn-soft lt-btn-sm">请老师讲这个目标</Link>
                    </div>
                  </div>
                ) : (
                  <div className="mt-3 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-3 text-[12px] text-[var(--lt-muted)]">
                    {next?.message || "计划的全部目标都已掌握，可以新建计划或做到期复习。"}
                  </div>
                )}
              </section>

              <section className="lt-card p-4">
                <div className="lt-section-head">
                  <h2 className="lt-section-title">目标列表</h2>
                </div>
                <div className="space-y-2">
                  {(selected.objectives || []).map((objective, index) => (
                    <div
                      key={objective.id} id={"goal-"+encodeURIComponent(objective.id)}
                      className={`rounded-xl border p-3 ${
                        objective.status === "mastered"
                          ? "border-[var(--lt-teal)]/40 bg-[rgba(39,160,140,0.06)]"
                          : objective.status === "skipped"
                            ? "border-[var(--lt-line)] bg-[var(--lt-surface-2)] opacity-70"
                            : "border-[var(--lt-line)] bg-[var(--lt-surface)]"
                      }`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2 text-[10.5px] text-[var(--lt-muted)]">
                            <span>#{index + 1}</span>
                            {objective.module_title ? <span className="lt-chip">{objective.module_title}</span> : null}
                            {objective.subject ? <span className="lt-chip">{SUBJECTS.find((s) => s.value === objective.subject)?.label || objective.subject}</span> : null}
                            {objective.source === "weak_point" ? <span className="lt-chip">薄弱点</span> : null}
                            {typeof objective.mastery_level === "number" && objective.mastery_level > 0 ? (
                              <span>掌握度 L{objective.mastery_level}</span>
                            ) : null}
                          </div>
                          <div className="mt-1 text-[13.5px] font-medium">
                            <RichInlineMarkdown content={objective.title} />
                          </div>
                          {!profileLoading && selected.child_id===activeProfile.id && <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                            <StartNote profile={activeProfile.id} label="记笔记与排期" seed={{goal:{plan:selected.id,id:objective.id,title:objective.title},quote:objective.title,subject:SUBJECTS.find(s=>s.value===objective.subject)?.label||"综合"}}/>
                            {linked.filter(n=>n.goal?.plan===selected.id&&n.goal.id===objective.id).map((n,i)=><span key={n.id}><Link className="underline" href={noteHref(n.id)}>笔记 {i+1}</Link>{n.due&&<Link className="ml-2 underline" href={"/tutor/calendar?date="+n.due}>{n.due} · {n.done?"已复习":"待复习"}</Link>}</span>)}
                          </div>}
                          {objective.node_id ? (
                            <div className="mt-0.5 text-[10.5px] text-[var(--lt-muted)]">知识点：{objective.node_id}</div>
                          ) : null}
                        </div>
                        <span className="lt-chip">{statusLabel(objective.status)}</span>
                      </div>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {objective.status !== "mastered" ? (
                          <button
                            type="button"
                            className="lt-btn lt-btn-soft lt-btn-sm"
                            disabled={busy === `obj-${objective.id}`}
                            onClick={() => void changeStatus(objective.id, "mastered")}
                          >
                            <Check size={12} /> 标记已掌握
                          </button>
                        ) : null}
                        {objective.status !== "skipped" ? (
                          <button
                            type="button"
                            className="lt-btn lt-btn-soft lt-btn-sm"
                            disabled={busy === `obj-${objective.id}`}
                            onClick={() => void changeStatus(objective.id, "skipped")}
                          >
                            <SkipForward size={12} /> 跳过这个目标
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="lt-btn lt-btn-soft lt-btn-sm"
                            disabled={busy === `obj-${objective.id}`}
                            onClick={() => void changeStatus(objective.id, "pending")}
                          >
                            恢复
                          </button>
                        )}
                        <Link href={`/tutor/knowledge-map?kp=${encodeURIComponent(objective.node_id || objective.title)}`} className="lt-btn lt-btn-soft lt-btn-sm">
                          看知识地图
                        </Link>
                      </div>
                    </div>
                  ))}
                  {(selected.objectives || []).length === 0 ? (
                    <p className="text-[12px] text-[var(--lt-muted)]">这个计划还没有目标，在下面添加一个。</p>
                  ) : null}
                </div>
                <div className="mt-3 space-y-2">
                  <div className="flex flex-wrap gap-2">
                    <input data-voice="off"
                      value={newObjective}
                      onChange={(e) => setNewObjective(e.target.value)}
                      placeholder="添加一个学习目标，例如：掌握一元一次方程移项"
                      className="min-w-[200px] flex-1 rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface)] p-2 text-[12.5px]"
                    />
                    <button type="button" className="lt-btn lt-btn-soft" onClick={() => void handleAddObjective()} disabled={busy === "add" || !newObjective.trim()}>
                      <Plus size={14} /> 添加目标
                    </button>
                  </div>
                  <TutorInputAssist
                    disabled={busy === "add"}
                    photoTitle="拍目标"
                    photoHint="拍下课本小节、错题或手写目标，识别后填入。"
                    onText={(text) => setNewObjective((prev) => `${prev}${prev ? " " : ""}${text.replace(/\s+/g, " ").trim()}`)}
                  />
                </div>
              </section>
            </>
          )}
        </main>
      </div>
    </div>
  );
}

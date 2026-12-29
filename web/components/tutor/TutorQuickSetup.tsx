"use client";
/**
 * 学生端「快速配置」卡（2026-11-21）。
 *
 * 目的：把孩子/家长留在 LinKey 学生壳里完成模型接入，不再跳进上游
 * DeepTutor 的整套设置体系（那套页面有几十个入口，家长会迷路也会发问）。
 * 只暴露一个动作：粘贴火山方舟 AgentPlan 专属密钥 → 一键应用。
 * 开通流程在本页的图文教程里（/tutor/settings/help）。
 */

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { openExternalUrl } from "@/lib/open-external";
import {
  CheckCircle2,
  ExternalLink,
  KeyRound,
  Loader2,
  Sparkles,
  TriangleAlert,
} from "lucide-react";

const AGENT_PLAN_CONSOLE =
  "https://console.volcengine.com/ark/region:cn-beijing/subscription/agent-plan";

type ApplyState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "ok"; message: string }
  | { kind: "error"; message: string };

export default function TutorQuickSetup({
  configured,
  onApplied,
}: {
  /** 是否已经有可用的对话模型（active_profile_id 非空）。 */
  configured: boolean;
  /** @deprecated 模型由服务端计划统一路由，界面不再显示具体模型名。 */
  modelName?: string;
  /** 应用成功后让设置页刷新模型状态。 */
  onApplied?: () => void | Promise<void>;
}) {
  const [apiKey, setApiKey] = useState("");
  const [state, setState] = useState<ApplyState>({ kind: "idle" });

  const pending = useRef(false);
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (state.kind !== "loading") return;
    const timer = setTimeout(() => setSlow(true), 8000);
    return () => clearTimeout(timer);
  }, [state.kind]);

  const apply = async () => {
    if (pending.current) return;
    const key = apiKey.trim();
    if (!key) {
      setState({ kind: "error", message: "请先粘贴 AgentPlan 专属密钥（ark- 开头）。" });
      return;
    }
    if (key.length < 8 || key.length > 200) {
      setState({kind:"error", message:"密钥长度不正确，请重新复制完整的 Agent Plan 密钥。"});
      return;
    }
    pending.current = true;
    setSlow(false);
    setState({ kind: "loading" });
    try {
      const response = await fetch("/api/settings/agent-plan/apply", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_key: key }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data?.ok) {
        setState({
          kind: "error",
          message: "未能完成配置，请检查套餐密钥和网络连接后重试。",
        });
        return;
      }
      setApiKey("");
      setState({ kind: "ok", message: "配置已保存。回到首页试一道题吧。" });
      try { await onApplied?.(); } catch {
        setState({ kind: "ok", message: "配置已保存，请刷新页面确认状态。" });
      }
    } catch {
      setState({ kind: "error", message: "配置失败，请检查网络后重试。" });
    } finally {
      pending.current = false;
    }
  };

  return (
    <section className="lt-card p-5">
      <div className="flex items-start gap-3">
        <span
          className={`grid h-10 w-10 flex-none place-items-center rounded-xl ${
            configured
              ? "bg-[rgba(47,138,119,0.12)] text-[var(--lt-teal)]"
              : "bg-[rgba(225,91,56,0.12)] text-[var(--lt-coral)]"
          }`}
        >
          <Sparkles size={17} strokeWidth={1.9} />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="lt-section-title !mt-0">快速配置</h2>
          <p className="mt-1 text-[12px] leading-relaxed text-[var(--lt-muted)]">
            {configured ? (
              <>
                已配置。换密钥时把新的粘贴进来再点「更新密钥」即可。
              </>
            ) : (
              <>只需一个火山方舟 AgentPlan 密钥，讲题、读题、课件所需的模型位会一次性配好。</>
            )}
          </p>
        </div>
      </div>

      <div className="mt-4 flex flex-col gap-2 sm:flex-row">
        <label className="sr-only" htmlFor="agentplan-key">
          AgentPlan 专属密钥
        </label>
        <input
          id="agentplan-key"
          type="password"
          disabled={state.kind === "loading"}
          onKeyDown={e=>{if(e.key==="Enter"&&!e.nativeEvent.isComposing)void apply()}}
          value={apiKey}
          onChange={(event) => {setApiKey(event.target.value);setState({kind:"idle"})}}
          placeholder="AgentPlan 专属密钥（ark-…）"
          autoComplete="off"
          className="h-10 min-w-0 flex-1 rounded-xl border border-[var(--lt-line)] bg-white px-3 text-[13px] outline-none focus:border-[var(--lt-coral)]"
        />
        <button
          type="button"
          onClick={() => void apply()}
          disabled={state.kind === "loading"}
          className="lt-btn lt-btn-primary h-10 shrink-0 disabled:opacity-50"
        >
          {state.kind === "loading" ? <Loader2 size={14} className="animate-spin" /> : <KeyRound size={14} />}
          {state.kind==="loading" ? "正在配置…" : configured ? "更新密钥" : "一键应用"}
        </button>
      </div>

      {state.kind==="loading" && <p role="status" className="mt-3 text-sm">
        {slow ? "仍在等待验证或保存，请勿重复提交。若网络中断，请先刷新确认配置状态。" : "正在验证密钥并保存模型配置，请稍候。"}
      </p>}
      {state.kind==="ok" && <Link href="/tutor" className="lt-link mt-3 inline-block">回首页解题</Link>}
      {state.kind === "ok" ? (
        <p className="mt-3 flex items-center gap-1.5 text-[12px] text-[var(--lt-teal)]">
          <CheckCircle2 size={13} /> {state.message}
        </p>
      ) : null}
      {state.kind === "error" ? (
        <p role="alert" className="mt-3 flex items-center gap-1.5 text-[12px] text-[#b23a2c]">
          <TriangleAlert size={13} /> {state.message}
        </p>
      ) : null}

      <p className="mt-3 text-xs text-[var(--lt-muted)]">在线读题、讲解和配音可能消耗套餐额度。请遮住试卷上的姓名、学校与学号。</p>
      {!configured && <Link href="/tutor/offline" className="lt-link mt-2 inline-block">暂不配置，先体验离线实验与微课</Link>}
      <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-[var(--lt-line)] pt-3 text-[11.5px]">
        <Link
          href="/tutor/settings/help"
          className="inline-flex items-center gap-1 font-medium text-[var(--lt-coral)] underline-offset-2 hover:underline"
        >
          没有密钥？查看开通图文教程
          <KeyRound size={11} />
        </Link>
        <button
          type="button"
          onClick={() => openExternalUrl(AGENT_PLAN_CONSOLE)}
          className="inline-flex items-center gap-1 text-[var(--lt-muted)] underline-offset-2 hover:text-[var(--lt-ink-2)] hover:underline"
        >
          打开火山方舟订阅页
          <ExternalLink size={11} />
        </button>
      </div>
    </section>
  );
}

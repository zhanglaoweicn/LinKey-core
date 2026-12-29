"use client";
/**
 * LinkTutor · 设置（2026-11-17，linktutor 分支）。
 * 模型接入状态 / 完整设置入口 / 关于。学段、PIN、限额在家长视图内管理。
 */

import FamilyCheck from "./FamilyCheck";
import PrivacyCheck from "./PrivacyCheck";
import { confirmLearning } from "@/lib/confirm-learning";
import ServiceCheck from "./ServiceCheck";
import { useCallback, useEffect, useState } from "react";
import { BookOpen, Copy, Download, Info, Loader2, ScanLine } from "lucide-react";
import TutorQuickSetup from "@/components/tutor/TutorQuickSetup";
import { getActiveChildId, fetchProfiles } from "@/lib/tutor-profile-api";
import { createDataBackup } from "@/lib/homework-api";
import { readSeedEvents, seedEventCount } from "@/lib/seed-log";

interface StorageOverview {
  ok?: boolean;
  total_bytes?: number;
  video_lessons?: { count?: number; bytes?: number };
  chat_history?: { bytes?: number };
  items?: Array<{ key?: string; label?: string; bytes?: number; count?: number }>;
}

function formatBytes(bytes: unknown): string {
  const n = typeof bytes === "number" && Number.isFinite(bytes) ? Math.max(0, bytes) : 0;
  if (n >= 1024 * 1024 * 1024) return `${(n / 1024 / 1024 / 1024).toFixed(1)} GB`;
  if (n >= 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  if (n >= 1024) return `${Math.round(n / 1024)} KB`;
  return `${n} B`;
}

import TutorVoicePreview from "@/components/tutor/TutorVoicePreview";

interface SpeechChoice { id?: string; model?: string; voice?: string; speed?: number }

interface SettingsPayload {
  catalog?: {
    services?: Record<string, {
      active_profile_id?: string;
      active_model_id?: string;
      profiles?: Array<{ id?: string; name?: string; models?: SpeechChoice[] }>;
    }>;
  };
}

interface BaiduOcrStatus {
  ok?: boolean;
  channel?: string;
  engine?: string;
  engine_resolved?: string;
  configured?: boolean;
  credential_kind?: "qianfan" | "aip" | "missing";
  api_key_masked?: string;
  secret_key_masked?: string;
  qianfan_model?: string;
  timeout_s?: number;
  message?: string;
  detail?: string;
}

const OCR_ENGINE_LABELS: Record<string, string> = {
  auto: "自动",
  qianfan_unlimited: "千帆文档 OCR",
  paper_cut_edu: "试卷切题",
  paper_cut_vlm: "多模态切题 VLM",
};

const OCR_ENGINE_HINTS: Record<string, string> = {
  auto: "按 Key 形态自动选：bce-v3/ 单串 Key → 千帆文档 OCR；AK/SK → 试卷切题。",
  qianfan_unlimited: "整页转文字，不做题目切块；只支持 bce-v3/ 单串 Key，适合纯文字卷。",
  paper_cut_edu: "按题切块，带题目框/选项/答案；绝大多数印刷卷首选，需要 AK/SK。",
  paper_cut_vlm: "多模态切题，公式/LaTeX 质量更好，但密卷可能漏题；适合干净、公式多的卷面。",
};

export default function TutorSettingsPage() {
  const [loading, setLoading] = useState(true);
  const [llmOn, setLlmOn] = useState(false);
  const [agentVoice, setAgentVoice] = useState(false);
  const [speech, setSpeech] = useState<SpeechChoice>();
  const [serviceStatus, setServiceStatus] = useState<Record<string, boolean>>({});
  // 显示当前生效的 provider 名称：光看“已配置”分不清是 AgentPlan 还是旧直连。
  const [serviceProvider, setServiceProvider] = useState<Record<string, string>>({});
  const [profileName, setProfileName] = useState("");
  const [diagBusy, setDiagBusy] = useState(false);
  const [diagMsg, setDiagMsg] = useState("");
  const [diagFallback, setDiagFallback] = useState("");
  const [backupBusy, setBackupBusy] = useState(false);
  const [backupMsg, setBackupMsg] = useState("");
  const [storage, setStorage] = useState<StorageOverview | null>(null);
  const [storageBusy, setStorageBusy] = useState(false);
  const [storageMsg, setStorageMsg] = useState("");
  const [tutorStatus, setTutorStatus] = useState<{
    cloud_video_bank?: { enabled?: boolean; configured?: boolean; mode?: string };
  } | null>(null);
  // 读题 OCR（可选）：默认视觉模型直读；百度 OCR 对整卷切题更稳。
  const [ocr, setOcr] = useState<BaiduOcrStatus | null>(null);
  const [ocrLoading, setOcrLoading] = useState(true);
  const [ocrEngine, setOcrEngine] = useState("auto");
  const [ocrApiKey, setOcrApiKey] = useState("");
  const [ocrSecretKey, setOcrSecretKey] = useState("");
  const [ocrBusy, setOcrBusy] = useState(false);
  const [ocrTesting, setOcrTesting] = useState(false);
  const [ocrMsg, setOcrMsg] = useState("");

  const loadSettings = useCallback(async () => {
    try {
      const d = (await fetch("/api/settings").then((r) => r.json())) as SettingsPayload;
      const services = d.catalog?.services ?? {};
      const llm = services.llm;
      const tts = services.tts;
      setAgentVoice(tts?.active_profile_id === "voice-profile-agentplan" && tts.active_model_id === "tts-model-agentplan");
      setSpeech(tts?.profiles?.find(p => p.id === tts.active_profile_id)
        ?.models?.find(m => m.id === tts.active_model_id));
      setLlmOn(Boolean(llm?.active_profile_id));
      const serviceKeys = ["llm", "embedding", "search", "imagegen", "tts", "stt"];
      setServiceStatus(Object.fromEntries(
        serviceKeys.map((key) => [key, Boolean(services[key]?.active_profile_id)]),
      ));
      setServiceProvider(Object.fromEntries(
        serviceKeys.map((key) => {
          const svc = services[key];
          const active = svc?.profiles?.find((p) => p.id === svc.active_profile_id);
          return [key, active?.name || ""];
        }),
      ));
      setProfileName(llm?.active_model_id || "");
    } catch {
      /* 读不到就按未配置展示，用户仍可粘贴密钥 */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const loadOcr = useCallback(async () => {
    try {
      const res = await fetch("/api/settings/baidu-ocr");
      const d = (await res.json()) as BaiduOcrStatus;
      if (!res.ok || d.ok === false) return;
      setOcr(d);
      if (d.engine) setOcrEngine(d.engine);
    } catch {
      /* 读不到就按未配置展示，不影响其它设置 */
    } finally {
      setOcrLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadOcr();
  }, [loadOcr]);

  const loadStorage = useCallback(async () => {
    try {
      const res = await fetch("/api/system/storage", { cache: "no-store" });
      const d = (await res.json()) as StorageOverview;
      if (res.ok && d.ok !== false) setStorage(d);
    } catch {
      /* 存储统计失败不影响设置页其它功能 */
    }
  }, []);

  useEffect(() => {
    void loadStorage();
  }, [loadStorage]);

  useEffect(() => {
    let alive = true;
    void fetch("/api/tutor/settings/status", { cache: "no-store" })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (alive) setTutorStatus(data);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, []);

  const saveOcr = async () => {
    setOcrBusy(true);
    setOcrMsg("");
    try {
      // 用户不需要理解“通道”：填了 Key 就用 OCR，没填/清除就回退视觉模型。
      const body: Record<string, unknown> = {
        channel: "baidu_ocr",
        engine: ocrEngine,
      };
      if (ocrApiKey.trim()) body.api_key = ocrApiKey.trim();
      if (ocrSecretKey.trim()) body.secret_key = ocrSecretKey.trim();
      const res = await fetch("/api/settings/baidu-ocr", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const d = (await res.json()) as BaiduOcrStatus;
      if (!res.ok || d.ok === false) {
        throw new Error(d.message || d.detail || "保存失败");
      }
      setOcr(d);
      setOcrApiKey("");
      setOcrSecretKey("");
      setOcrMsg(d.message || "已保存。");
    } catch (err) {
      setOcrMsg(err instanceof Error ? err.message : "保存失败");
    } finally {
      setOcrBusy(false);
    }
  };

  const testOcr = async () => {
    setOcrTesting(true);
    setOcrMsg("");
    try {
      const res = await fetch("/api/settings/baidu-ocr/test", { method: "POST" });
      const d = (await res.json()) as BaiduOcrStatus;
      setOcrMsg(d.message || (d.ok ? "凭据有效。" : "凭据测试失败。"));
    } catch {
      setOcrMsg("测试失败：连不上本地服务。");
    } finally {
      setOcrTesting(false);
    }
  };

  const clearOcr = async () => {
    if (!await confirmLearning("确定清除百度 OCR 的 Key？清除后读题会回退到视觉模型。", "清除")) return;
    setOcrBusy(true);
    setOcrMsg("");
    try {
      const res = await fetch("/api/settings/baidu-ocr", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          clear_credentials: true,
          channel: "vision_llm",
          engine: ocrEngine,
        }),
      });
      const d = (await res.json()) as BaiduOcrStatus;
      if (!res.ok || d.ok === false) throw new Error(d.message || "清除失败");
      setOcr(d);
      setOcrMsg("已清除百度 OCR 的 Key。");
    } catch (err) {
      setOcrMsg(err instanceof Error ? err.message : "清除失败");
    } finally {
      setOcrBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--muted-foreground)]">
        <Loader2 size={16} className="animate-spin" /> 正在读取设置…
      </div>
    );
  }

  const copyDiagnostics = async () => {
    setDiagBusy(true);
    setDiagMsg("");
    try {
      const child = getActiveChildId();
      const [profiles, sessions, mistakes, settings, feedback] = await Promise.all([
        fetchProfiles().catch(() => null),
        fetch(`/api/homework/sessions?child_id=${encodeURIComponent(child)}`)
          .then((r) => r.json())
          .catch(() => null),
        fetch(`/api/homework/mistakes/summary?child_id=${encodeURIComponent(child)}`)
          .then((r) => r.json())
          .catch(() => null),
        fetch("/api/settings").then((r) => r.json()).catch(() => null),
        fetch("/api/homework/feedback/stats").then((r) => r.json()).catch(() => null),
      ]);
      const services = settings?.catalog?.services ?? {};
      const llm = services.llm;
      const providerOf = (key: string) => {
        const svc = services[key];
        const active = svc?.profiles?.find(
          (p: { id?: string; name?: string }) => p.id === svc.active_profile_id,
        );
        return active?.name || "";
      };
      const payload = {
        app: "LinKey",
        generated_at: new Date().toISOString(),
        user_agent: navigator.userAgent,
        language: navigator.language,
        active_child: child,
        llm_configured: Boolean(llm?.active_profile_id),
        llm_model: llm?.active_model_id || "",
        embedding_configured: Boolean(services.embedding?.active_profile_id),
        // 语音只带“是否配置 + provider 名称”，不带密钥：用来分辨 AgentPlan / 旧直连。
        tts_configured: Boolean(services.tts?.active_profile_id),
        tts_provider: providerOf("tts"),
        stt_configured: Boolean(services.stt?.active_profile_id),
        stt_provider: providerOf("stt"),
        profiles: profiles?.profiles?.length ?? null,
        sessions: Array.isArray(sessions?.archives) ? sessions.archives.length : null,
        mistakes: typeof mistakes?.total === "number" ? mistakes.total : null,
        event_count: seedEventCount(),
        answer_feedback_total: typeof feedback?.total === "number" ? feedback.total : null,
        answer_feedback_by_verdict: feedback?.by_verdict ?? null,
        recent_events: readSeedEvents(50),
        // 只带数量/状态，不包含题目、答案、Key。
      };
      const text = JSON.stringify(payload, null, 2);
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        setDiagMsg("已复制，发给我们即可。");
      } else {
        setDiagFallback(text);
        setDiagMsg("剪贴板不可用，请手动复制下面这段。");
      }
    } catch {
      setDiagMsg("复制失败，重启应用后再试一次。");
    } finally {
      setDiagBusy(false);
    }
  };

  const cleanupStorage = async () => {
    if (storageBusy) return;
    setStorageBusy(true);
    setStorageMsg("");
    try {
      const res = await fetch("/api/system/storage/cleanup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scope: "temp", temp_retention_days: 7 }),
      });
      const d = (await res.json()) as { ok?: boolean; freed_bytes?: number; error?: string };
      if (!res.ok || d.ok === false) throw new Error(d.error || "cleanup failed");
      setStorageMsg(`已清理临时缓存 ${formatBytes(d.freed_bytes || 0)}；生成课件、备份和对话记录未被改动。`);
      await loadStorage();
    } catch {
      setStorageMsg("清理失败，请稍后重试。");
    } finally {
      setStorageBusy(false);
    }
  };

  const deleteAllLessons = async () => {
    if (storageBusy) return;
    const count = storage?.video_lessons?.count ?? 0;
    if (!await confirmLearning(`确定删除全部 ${count} 节本地生成的解题课件吗？此操作不可恢复；错题、档案和设置不受影响。`)) {
      return;
    }
    setStorageBusy(true);
    setStorageMsg("");
    try {
      const res = await fetch("/api/system/storage/cleanup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scope: "video_lessons", keep_recent_lessons: 0 }),
      });
      const d = (await res.json()) as { ok?: boolean; freed_bytes?: number; error?: string };
      if (!res.ok || d.ok === false) throw new Error(d.error || "cleanup failed");
      setStorageMsg(`已删除生成课件，释放 ${formatBytes(d.freed_bytes || 0)}。`);
      await loadStorage();
    } catch {
      setStorageMsg("删除失败，请稍后重试。");
    } finally {
      setStorageBusy(false);
    }
  };

  const backupData = async () => {
    setBackupBusy(true);
    setBackupMsg("");
    try {
      const res = await createDataBackup();
      if (!res.ok || !res.path) throw new Error(res.error || "backup failed");
      const mb = typeof res.bytes === "number" ? (res.bytes / 1024 / 1024).toFixed(1) : "?";
      setBackupMsg(`已备份学习资料（${mb} MB），保存位置：${res.path}`);
    } catch {
      setBackupMsg("备份失败：先看看磁盘还有没有空间，然后重试。");
    } finally {
      setBackupBusy(false);
    }
  };

  // 千帆单串 Key 只需要 API Key；经典 OCR 需要 API Key + Secret Key。
  // 输入框里粘的是 bce-v3/… 时直接把 Secret 隐藏，用户不用猜“千帆入口在哪”。
  const qianfanKeyEntered =
    ocrApiKey.trim().startsWith("bce-v3/") ||
    (!ocrApiKey.trim() && ocr?.credential_kind === "qianfan");

  return (
    <div className="lt-page lt-page-narrow lt-scroll lk-settings">
      <header>
        <h1 className="lt-h1">设置</h1>
        <p className="lt-sub">手动练习和笔记可以直接用。需要在线讲解时，请家长完成快速配置，再到「能力状态」检查。</p>
      </header>

      <nav aria-label="设置分区" className="lk-settings-nav">
        {["快速配置", "读题 OCR", "能力状态", "学习数据", "关于"].map((name, i) =>
          <button type="button" key={name} onClick={() => {
            const section = document.getElementById("lk-settings-" + i);
            section?.focus({preventScroll:true});
            section?.scrollIntoView({block:"start"});
          }}>{name}</button>)}
      </nav>
      <div tabIndex={-1} id="lk-settings-0">
      <TutorQuickSetup
        configured={llmOn}
        modelName={profileName}
        onApplied={loadSettings}
      />
      </div>

      <section tabIndex={-1} id="lk-settings-1" className="lt-card p-5">
        <h2 className="lt-section-title"><ScanLine size={14} className="text-[var(--lt-indigo)]" strokeWidth={1.9} /> 读题 OCR（可选）</h2>
        <p className="mt-1 text-[11px] leading-relaxed text-[var(--lt-muted)]">
          默认用视觉模型读题。百度 OCR 对整卷切题更稳；没有 Key 也不影响使用。
        </p>
        {ocrLoading ? (
          <div className="mt-3 flex items-center gap-2 text-[12px] text-[var(--lt-muted)]">
            <Loader2 size={14} className="animate-spin" /> 正在读取 OCR 配置…
          </div>
        ) : (
          <div className="mt-3 space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-medium text-[var(--lt-muted)]">状态</span>
              <span className="lt-chip" data-tone={ocr?.configured ? "green" : "neutral"}>
                {ocr?.configured
                  ? `已配置 · ${ocr.credential_kind === "qianfan" ? "千帆 Key" : "AK/SK 密钥"}`
                  : "未配置（读题走视觉模型）"}
              </span>
              {ocr?.configured && ocr.api_key_masked ? (
                <span className="text-[10.5px] text-[var(--lt-muted)]">Key {ocr.api_key_masked}</span>
              ) : null}
            </div>

            <p className="text-[11.5px] leading-relaxed text-[var(--lt-ink-2)]">
              {ocr?.configured
                ? "已配置：读题会优先用百度 OCR；识别失败会自动回退视觉模型。"
                : "不填 Key 也能正常读题：系统会用视觉模型。填好 Key 并保存后才会启用百度 OCR。"}
            </p>

            <div className={qianfanKeyEntered ? "space-y-2" : "grid gap-2 sm:grid-cols-2"}>
              <label className="block text-[11px] font-medium text-[var(--lt-muted)]">
                <span>API Key（千帆 Key 或经典 AK）</span>
                <input
                  type="password"
                  autoComplete="new-password"
                  value={ocrApiKey}
                  onChange={(e) => setOcrApiKey(e.target.value)}
                  placeholder={ocr?.configured ? "留空表示不修改" : "粘贴 bce-v3/… 或经典 API Key"}
                  className="mt-1 w-full rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-2.5 py-1.5 text-[12px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
                />
                <span className="mt-1 block text-[10.5px] font-normal leading-relaxed text-[var(--lt-muted)]">
                  {qianfanKeyEntered
                    ? "检测到千帆单串 Key：只需要这一项，Secret Key 不用填。"
                    : ocrApiKey.trim()
                      ? "经典 OCR：还需要下面的 Secret Key，两个一起才有权限。"
                      : "千帆 Key（bce-v3/ 开头）直接填这里；经典 OCR 再填 Secret Key。"}
                </span>
              </label>
              {!qianfanKeyEntered ? (
                <label className="block text-[11px] font-medium text-[var(--lt-muted)]">
                  <span>Secret Key</span>
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={ocrSecretKey}
                    onChange={(e) => setOcrSecretKey(e.target.value)}
                    placeholder={ocr?.configured ? "留空表示不修改" : "经典 AK/SK 的 Secret Key"}
                    className="mt-1 w-full rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-2.5 py-1.5 text-[12px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
                  />
                </label>
              ) : null}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void saveOcr()}
                disabled={ocrBusy}
                className="lt-btn lt-btn-primary lt-btn-sm disabled:opacity-50"
              >
                {ocrBusy ? <Loader2 size={12} className="animate-spin" /> : null}
                保存 OCR 配置
              </button>
              <button
                type="button"
                onClick={() => void testOcr()}
                disabled={ocrTesting || !ocr?.configured}
                className="lt-btn lt-btn-soft lt-btn-sm disabled:opacity-50"
              >
                {ocrTesting ? <Loader2 size={12} className="animate-spin" /> : null}
                测试连接
              </button>
              {ocr?.configured ? (
                <button
                  type="button"
                  onClick={() => void clearOcr()}
                  disabled={ocrBusy}
                  className="lt-btn lt-btn-ghost lt-btn-sm text-[#b23a2c] disabled:opacity-50"
                >
                  清除 Key
                </button>
              ) : null}
            </div>

            {ocrMsg ? (
              <p className="text-[11.5px] leading-relaxed text-[var(--lt-teal)]">{ocrMsg}</p>
            ) : null}
            <p className="text-[11px] leading-relaxed text-[var(--lt-muted)]">
              千帆 Key 以 <span className="font-mono">bce-v3/</span> 开头，只需要 API Key；
              经典文字识别用 API Key + Secret Key 两个值。测试连接只验证凭据，不识别图片。
            </p>

            <details className="rounded-xl border border-[var(--lt-line-2)] bg-[var(--lt-surface-2)] px-3 py-2">
              <summary className="cursor-pointer text-[11px] font-medium text-[var(--lt-muted)]">
                高级选项（一般不用改）
              </summary>
              <div className="mt-2">
                <label className="block text-[11px] font-medium text-[var(--lt-muted)]">
                  <span>识别方式</span>
                  <select
                    value={ocrEngine}
                    onChange={(e) => setOcrEngine(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-2.5 py-1.5 text-[12px] text-[var(--lt-ink)] outline-none focus:border-[var(--lt-coral)]"
                  >
                    <option value="auto">自动（推荐）</option>
                    <option value="qianfan_unlimited">千帆文档 OCR</option>
                    <option value="paper_cut_edu">试卷切题（结构化）</option>
                    <option value="paper_cut_vlm">多模态切题 VLM</option>
                  </select>
                  <span className="mt-1 block text-[10.5px] font-normal leading-relaxed text-[var(--lt-muted)]">
                    {ocrEngine === "auto"
                      ? `按 Key 形态自动选${ocr?.engine_resolved ? `（当前：${OCR_ENGINE_LABELS[ocr.engine_resolved] || ocr.engine_resolved}）` : ""}：bce-v3/ 单串 Key → 千帆文档 OCR；AK/SK → 试卷切题。自动不会切到「多模态切题 VLM」——它可能漏题，只有明确需要时再手动选。`
                      : OCR_ENGINE_HINTS[ocrEngine]}
                  </span>
                </label>
                <p className="mt-1 text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
                  只有技术支持让你换时再改。正常使用保持「自动」即可。
                </p>
              </div>
            </details>
          </div>
        )}
      </section>

      <section tabIndex={-1} id="lk-settings-2" className="lt-card p-5">
        <h2 className="lt-section-title"><Info size={14} className="text-[var(--lt-teal)]" strokeWidth={1.9} /> 能力状态</h2>
        <p className="mt-1 text-[11px] leading-relaxed text-[var(--lt-muted)]">
          这里显示各服务的配置情况。实际可用性还取决于网络、密钥和套餐额度。
        </p>
        <div className="mt-3 flex flex-wrap gap-1.5">
          {([
            ["llm", "对话模型"],
            ["embedding", "语义检索"],
            ["search", "联网搜索"],
            ["imagegen", "图片生成"],
            ["tts", "语音合成"],
            ["stt", "语音识别"],
          ] as Array<[string, string]>).map(([key, label]) => (
            <span
              key={key}
              className="lt-chip"
              data-tone={serviceStatus[key] ? "green" : "neutral"}
              title={serviceStatus[key]
                ? `已配置：${serviceProvider[key] || "未知来源"}`
                : "未配置"}
            >
              {label} · {serviceStatus[key] ? (serviceProvider[key] || "已配置") : "未配置"}
            </span>
          ))}
        </div>
        <TutorVoicePreview key={JSON.stringify([serviceProvider.tts, speech?.model, speech?.voice, speech?.speed])}
          ready={!!serviceStatus.tts} model={speech} agentPlan={agentVoice} onSaved={loadSettings} />
        {tutorStatus?.cloud_video_bank ? (
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            <span
              className="lt-chip"
              data-tone={tutorStatus.cloud_video_bank.mode === "cloud-enabled" ? "green" : "neutral"}
              title="云端已有同题讲解视频时，生成前会先匹配，命中直接播放；当前为本地优先模式。"
            >
              云端视频题库 · {tutorStatus.cloud_video_bank.mode === "cloud-enabled" ? "已启用" : "本地模式"}
            </span>
            <span className="text-[10.5px] text-[var(--lt-muted)]">
              {tutorStatus.cloud_video_bank.mode === "cloud-enabled"
                ? "同题命中会直接播放云端视频课件。"
                : "默认只使用本机题库与本地生成；可在家校配置中打开云端共享开关。"}
            </span>
          </div>
        ) : null}
      </section>

      <ServiceCheck />
      <section tabIndex={-1} id="lk-settings-3" className="lt-card p-5">
        <h2 className="lt-section-title"><BookOpen size={14} className="text-[var(--lt-teal)]" strokeWidth={1.9} /> 学习数据</h2>
        <p className="mt-2 text-[12px] leading-relaxed text-[var(--lt-muted)]">
          学习记录保存在本机。使用在线解题、识图、语音或插图时，相关题目、图片、音频或讲稿会发送给所选服务商，可能消耗套餐额度。请先遮盖姓名和学校等信息。
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void backupData()}
            disabled={backupBusy}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-1.5 text-[11.5px] font-medium text-[var(--lt-ink-2)] transition hover:border-[var(--lt-teal)] hover:text-[var(--lt-teal)] disabled:opacity-50"
          >
            {backupBusy ? <Loader2 size={12} className="animate-spin" /> : <Download size={12} />}
            备份学习数据
          </button>
          <span className="text-[10.5px] text-[var(--lt-muted)]">换电脑或重装前存一份，省得错题本丢了。</span>
          <span className="rounded-full border border-[rgba(178,120,20,0.35)] bg-[rgba(255,248,232,0.9)] px-2 py-0.5 text-[10px] font-medium text-[#8a6727]">
            不备份模型配置。学习资料仍含个人信息，请勿转发。
          </span>
        </div>
        {backupMsg ? (
          <p className="mt-2 break-all text-[11.5px] leading-relaxed text-[var(--lt-teal)]">{backupMsg}</p>
        ) : null}
        <div className="mt-3 rounded-xl border border-[var(--lt-line-2)] bg-[var(--lt-surface-2)] px-3 py-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11.5px] font-medium text-[var(--lt-ink-2)]">本地存储占用</span>
            {storage ? (
              <span className="text-[11px] text-[var(--lt-muted)]">
                共 {formatBytes(storage.total_bytes)} · 生成课件 {storage.video_lessons?.count ?? 0} 节（
                {formatBytes(storage.video_lessons?.bytes)}）· 对话数据库 {formatBytes(storage.chat_history?.bytes)}
              </span>
            ) : (
              <span className="text-[11px] text-[var(--lt-muted)]">正在统计…</span>
            )}
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void cleanupStorage()}
              disabled={storageBusy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-1.5 text-[11.5px] font-medium text-[var(--lt-ink-2)] transition hover:border-[var(--lt-teal)] hover:text-[var(--lt-teal)] disabled:opacity-50"
            >
              {storageBusy ? <Loader2 size={12} className="animate-spin" /> : null}
              清理临时缓存
            </button>
            <button
              type="button"
              onClick={() => void deleteAllLessons()}
              disabled={storageBusy || (storage?.video_lessons?.count ?? 0) === 0}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[rgba(225,91,56,0.35)] bg-[var(--lt-surface)] px-3 py-1.5 text-[11.5px] font-medium text-[var(--lt-coral)] transition hover:bg-[rgba(225,91,56,0.06)] disabled:opacity-50"
            >
              删除全部生成课件
            </button>
            <span className="text-[10.5px] leading-relaxed text-[var(--lt-muted)]">
              清理临时缓存不会删除生成课件、备份或对话记录；生成的解题课件由你决定保留多久，只有点击“删除全部生成课件”并确认才会删除。
            </span>
          </div>
          {storageMsg ? (
            <p className="mt-1.5 text-[11px] leading-relaxed text-[var(--lt-teal)]">{storageMsg}</p>
          ) : null}
        </div>
        <details className="mt-3">
          <summary className="cursor-pointer text-[11px] text-[var(--lt-muted)]">备份存到哪了？以后怎么恢复？</summary>
          <div className="mt-1.5 space-y-1.5 text-[11px] leading-relaxed text-[var(--lt-muted)]">
            <p>
              备份是一个 zip 文件，放在本机数据目录的 <span className="font-mono">backups</span> 文件夹里。
              仅保存试卷、错题和练习记录。不含设置、对话数据库或课件。旧版备份可能包含密钥，请妥善保管。
            </p>
            <p>
              恢复前先备份现有资料并退出 LinKey。解压后按说明合并学习目录，不要覆盖设置。换电脑后需重新配置密钥。
            </p>
          </div>
        </details>
      </section>

      <section tabIndex={-1} id="lk-settings-4" className="lt-card p-5">
        <h2 className="lt-section-title"><Info size={14} className="text-[var(--lt-indigo)]" strokeWidth={1.9} /> 关于</h2>
        <FamilyCheck/>
        <PrivacyCheck/>
        <p className="mt-2 text-[12px] leading-relaxed text-[var(--lt-muted)]">
          LinKey · 方法&gt;答案。本地管理学习记录，在线模型由你选择。
        </p>
        <details className="mt-3 rounded-xl border border-[var(--lt-line-2)] bg-[var(--lt-surface)] px-3 py-2">
          <summary className="cursor-pointer text-[11.5px] font-medium text-[var(--lt-muted)]">
            遇到问题？复制一段本机信息发给我们
          </summary>
          <p className="mt-1.5 text-[11px] leading-relaxed text-[var(--lt-muted)]">
            先说清卡在哪一步，再点下面复制这段信息，一起发过来，我们就能直接对照排查。
            里面只有版本号和数量统计，没有题目、答案和密钥。
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void copyDiagnostics()}
              disabled={diagBusy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface)] px-3 py-1.5 text-[11.5px] font-medium text-[var(--lt-ink-2)] transition hover:border-[var(--lt-coral)] hover:text-[var(--lt-coral)] disabled:opacity-50"
            >
              {diagBusy ? <Loader2 size={12} className="animate-spin" /> : <Copy size={12} />}
              复制这段信息
            </button>
            {diagMsg ? <span className="text-[11px] text-[var(--lt-teal)]">{diagMsg}</span> : null}
          </div>
        </details>
      </section>

      {diagFallback ? (
        <div role="presentation" tabIndex={-1} className="lt-dialog-backdrop fixed inset-0 z-[80] flex items-center justify-center p-4" onClick={() => setDiagFallback("")} onKeyDown={(event) => { if (event.key === "Escape") setDiagFallback(""); }}>
          <div
            role="dialog"
            aria-modal="true"
            aria-label="排查信息"
            className="lt-card w-full max-w-[560px] p-5"
            onClick={(event) => event.stopPropagation()}
          >
            <h2 className="text-[16px] font-semibold">排查信息</h2>
            <p className="mt-1 text-[11.5px] text-[var(--lt-muted)]">剪贴板不可用，请手动全选复制下面这段内容。</p>
            <textarea
              readOnly
              value={diagFallback}
              onFocus={(event) => event.currentTarget.select()}
              className="lt-scroll mt-3 h-56 w-full resize-none rounded-xl border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-3 text-[11px] leading-relaxed text-[var(--lt-ink-2)] outline-none"
            />
            <div className="mt-3 flex justify-end">
              <button type="button" onClick={() => setDiagFallback("")} className="lt-btn lt-btn-primary lt-btn-sm">
                关闭
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

"use client";

import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { CheckCircle2, Loader2, TriangleAlert, Zap } from "lucide-react";

import { apiFetch, apiUrl } from "@/lib/api";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { SettingsPageHeader } from "@/components/settings/shared";

const AGENT_PLAN_PROFILE_ID = "llm-profile-agentplan";

type ApplyState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "ok"; message: string }
  | { kind: "error"; message: string };

export default function QuickSetupSettingsSection() {
  const { t } = useTranslation();
  const { catalog, reloadSettings, applying } = useSettings();
  const [apiKey, setApiKey] = useState("");
  const [state, setState] = useState<ApplyState>({ kind: "idle" });

  const configured = useMemo(
    () =>
      (catalog?.services?.llm?.profiles ?? []).some(
        (profile) => profile.id === AGENT_PLAN_PROFILE_ID,
      ),
    [catalog],
  );

  const apply = async () => {
    const key = apiKey.trim();
    if (!key) {
      setState({ kind: "error", message: t("Please paste your AgentPlan API key first.") });
      return;
    }
    setState({ kind: "loading" });
    try {
      const response = await apiFetch(apiUrl("/api/settings/agent-plan/apply"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_key: key }),
      });
      const data = await response.json();
      if (!response.ok || !data.ok) {
        setState({
          kind: "error",
          message: data.message || t("AgentPlan setup failed. Please try again."),
        });
        return;
      }
      setApiKey("");
      await reloadSettings();
      setState({ kind: "ok", message: data.message || t("AgentPlan is ready.") });
    } catch {
      setState({
        kind: "error",
        message: t("AgentPlan setup failed. Please try again."),
      });
    }
  };

  return (
    <div>
      <SettingsPageHeader
        title={t("Quick setup")}
        description={t(
          "Paste one AgentPlan API key and every model slot is wired up automatically — chat, background tasks, embeddings, web search, and image generation all ride the same plan.",
        )}
      />
      <section className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-5">
        <div className="flex items-start gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[var(--primary)]/10 text-[var(--primary)]">
            <Zap size={18} />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-sm font-semibold">
              {t("Volcengine AgentPlan")}
            </h2>
            <p className="mt-1 text-[13px] text-[var(--muted-foreground)]">
              {configured
                ? t("AgentPlan is configured. Applying a new key updates it in place.")
                : t("Subscribe at Volcengine Ark console, then paste the plan API key here.")}
            </p>
            <div className="mt-3 flex flex-col gap-2 sm:flex-row">
              <input
                type="password"
                className={`${inputClass} sm:max-w-md`}
                value={apiKey}
                onChange={(event) => setApiKey(event.target.value)}
                placeholder={t("AgentPlan API key (ark-…)")}
                aria-label={t("AgentPlan API key")}
                autoComplete="off"
              />
              <button
                type="button"
                onClick={apply}
                disabled={state.kind === "loading" || applying}
                className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 text-[13px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
              >
                {state.kind === "loading" ? (
                  <Loader2 size={14} className="animate-spin" />
                ) : null}
                {configured ? t("Update key") : t("Apply in one click")}
              </button>
            </div>
            {state.kind === "ok" ? (
              <p className="mt-3 flex items-center gap-1.5 text-[13px] text-emerald-600 dark:text-emerald-400">
                <CheckCircle2 size={14} />
                {state.message}
              </p>
            ) : null}
            {state.kind === "error" ? (
              <p className="mt-3 flex items-center gap-1.5 text-[13px] text-red-600 dark:text-red-400">
                <TriangleAlert size={14} />
                {state.message}
              </p>
            ) : null}
          </div>
        </div>
      </section>
      <section className="mt-4 rounded-xl border border-[var(--border)] bg-[var(--muted)]/25 p-4">
        <h3 className="text-[13px] font-medium">
          {t("What gets configured")}
        </h3>
        <ul className="mt-2 space-y-1 text-[13px] text-[var(--muted-foreground)]">
          <li>{t("Chat: DeepSeek V4.1 Flash (default), GLM-5.3 Flash (switchable)")}</li>
          <li>{t("Background tasks: GLM-5.3 Flash")}</li>
          <li>{t("Embeddings: Doubao Embedding Vision — existing knowledge bases will need re-indexing")}</li>
          <li>{t("Web search & image generation: Doubao search harness, Seedream 5.0 Pro")}</li>
        </ul>
        <p className="mt-2 text-[12px] text-[var(--muted-foreground)]">
          {t(
            "Other saved providers stay untouched — adjust them anytime on their own pages.",
          )}
        </p>
      </section>
    </div>
  );
}

const inputClass =
  "h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-[13px] outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)]";

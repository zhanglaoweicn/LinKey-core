"use client";

/**
 * 云端知识快照版本信号。
 *
 * 后端按固定间隔检查 `/v1/knowledge-snapshot/meta`，快照变化后才下载并替换
 * 本地 `knowledge-synced`。前端页面只轮询本地 sync/status 的 snapshot_id，
 * 版本变化时再重新拉取知识地图 / 知识卡 / 知识点库，避免无谓的大请求。
 */
import { useEffect, useState } from "react";
import { apiFetch, apiUrl } from "@/shared/api/client";

export function useKnowledgeSyncVersion(intervalMs = 10000): string {
  const [version, setVersion] = useState("");

  useEffect(() => {
    let cancelled = false;
    const check = () => {
      if (typeof document !== "undefined" && document.visibilityState !== "visible") {
        return;
      }
      void apiFetch(apiUrl("/api/knowledge-cards/sync/status"), { cache: "no-store" })
        .then((res) => (res.ok ? res.json() : null))
        .then((data: { snapshot_id?: string } | null) => {
          if (cancelled) return;
          const next = String(data?.snapshot_id || "");
          if (next) setVersion((prev) => (prev === next ? prev : next));
        })
        .catch(() => {
          /* 本地同步状态读取失败不影响页面使用当前数据 */
        });
    };

    check();
    const timer = window.setInterval(check, intervalMs);
    const onFocus = () => check();
    const onVisible = () => {
      if (document.visibilityState === "visible") check();
    };
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [intervalMs]);

  return version;
}

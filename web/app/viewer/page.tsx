"use client";
/**
 * /viewer — 同源产物的应用内全屏查看器（2026-11-16）。
 *
 * 背景：LinKey 的 Tauri WebView2 拦截 window.open 与 target=_blank（capabilities
 * 只授 core:default，opener 插件未授权）——产物卡片上的"在新标签页打开"
 * 在桌面壳里全部失效（标准浏览器正常，测试时易漏）。
 * 替代方案：应用内路由全屏承载，零系统依赖。
 *
 * 入参二选一：
 *   ?url=<同源路径>    仅接受 /files/、/api/ 开头的站内路径（防开放跳转）
 *   ?key=<storageKey>  SVG/HTML 卡片把产物 HTML 暂存 sessionStorage 后传键
 *
 * 顶部栏：返回（history.back）+ 标题 + 在系统浏览器打开（Tauri opener 可用
 * 后接入；当前隐藏）。
 */

import { Suspense, useEffect, useSyncExternalStore } from "react";
import { useSearchParams } from "next/navigation";
import { X } from "lucide-react";

const ALLOWED_PREFIXES = ["/files/", "/api/"];
const HTML_STORE_KEY = "linkey-viewer-html";

/** 产物 HTML 存在 sessionStorage：按外部存储读，避免 effect 里 setState 多渲染一帧。 */
const subscribeStore = () => () => {};
function readStoredHtml() {
  try {
    return sessionStorage.getItem(HTML_STORE_KEY) || "";
  } catch {
    /* 隐私模式等场景静默 */
    return "";
  }
}
const getServerHtml = () => "";

function ViewerInner() {
  const params = useSearchParams();
  const url = params.get("url") || "";
  const storageKey = params.get("key") || "";
  const titleParam = params.get("title") || "";
  const storedHtml = useSyncExternalStore(
    subscribeStore,
    () => (storageKey ? readStoredHtml() : ""),
    getServerHtml,
  );
  const html = storageKey ? storedHtml : "";

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") window.history.back();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const safeUrl =
    url && ALLOWED_PREFIXES.some((prefix) => url.startsWith(prefix)) ? url : "";

  const title = titleParam || (safeUrl && decodeURIComponent(safeUrl).split("/").filter(Boolean).pop()) || "查看器";

  return (
    <div className="flex h-full flex-col bg-[var(--background)]">
      <header className="lk-viewer-bar flex h-11 shrink-0 items-center gap-3 border-b border-[var(--border)] px-4">
        <button
          type="button"
          onClick={() => window.history.back()}
          className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--popover)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
        >
          <X size={15} strokeWidth={2.2} />
          关闭课件
        </button>
        <span className="truncate text-[13px] font-medium text-[var(--foreground)]">
          {title}
        </span>
      </header>
      <div className="min-h-0 flex-1">
        {html ? (
          <iframe
            title={title}
            srcDoc={html}
            sandbox="allow-scripts"
            className="h-full w-full border-0 bg-white"
          />
        ) : safeUrl ? (
          <iframe
            title={title}
            src={safeUrl}
            sandbox="allow-scripts allow-same-origin"
            className="h-full w-full border-0 bg-white"
          />
        ) : (
          <div className="flex h-full items-center justify-center text-[13px] text-[var(--muted-foreground)]">
            没有可显示的内容
          </div>
        )}
      </div>
    </div>
  );
}

export default function ViewerPage() {
  return (
    <Suspense fallback={
      <div className="flex h-full items-center justify-center text-[13px] text-[var(--muted-foreground)]">
        加载中…
      </div>
    }>
      <ViewerInner />
    </Suspense>
  );
}

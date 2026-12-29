"use client";
/**
 * 外链兜底桥（2026-11-22）。
 *
 * 桌面壳里 WebView2 的新窗口请求实测不会打开系统浏览器（target=_blank 点了
 * 没反应）。这里在文档级捕获点击：凡是 http(s) 且不是本机地址的链接，一律
 * 交给 Tauri opener 用系统浏览器打开，并阻止 WebView 自己导航。
 * 非桌面环境（普通浏览器）不做任何拦截。
 */

import { useEffect } from "react";
import { openExternalUrl } from "@/lib/open-external";

function isExternal(url: URL): boolean {
  return (
    (url.protocol === "http:" || url.protocol === "https:") &&
    !["127.0.0.1", "localhost", "::1", "[::1]"].includes(url.hostname)
  );
}

export default function ExternalLinkBridge() {
  useEffect(() => {
    const globals = window as unknown as {
      __TAURI__?: { opener?: { openUrl?: unknown }; core?: { invoke?: unknown } };
      __TAURI_INTERNALS__?: { invoke?: unknown };
    };
    const inTauri = Boolean(
      globals.__TAURI_INTERNALS__?.invoke ||
        globals.__TAURI__?.core?.invoke ||
        globals.__TAURI__?.opener?.openUrl,
    );
    if (!inTauri) return;

    const onClick = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0) return;
      const target = event.target as Element | null;
      const anchor = target?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!anchor) return;
      let url: URL;
      try {
        url = new URL(anchor.href, window.location.href);
      } catch {
        return;
      }
      if (!isExternal(url)) return;
      event.preventDefault();
      openExternalUrl(url.toString());
    };

    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, []);

  return null;
}

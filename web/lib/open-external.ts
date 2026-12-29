/**
 * 用系统浏览器打开外链（2026-11-22）。
 *
 * 桌面壳（Tauri）里 target="_blank" 走 WebView2 的新窗口事件，真机实测点了
 * 没反应。优先调用壳内的 `open_external` 命令（main.rs，用 opener 插件打开
 * 系统默认浏览器）；没有该命令时退回 Tauri opener 的 JS API；普通浏览器里
 * 退化为 window.open。
 */

interface TauriBridge {
  core?: {
    invoke?: (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;
  };
  opener?: {
    openUrl?: (url: string) => Promise<unknown>;
  };
}

interface TauriInternals {
  invoke?: (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;
}

export function openExternalUrl(url: string): void {
  if (typeof window === "undefined") return;
  const globals = window as unknown as {
    __TAURI__?: TauriBridge;
    __TAURI_INTERNALS__?: TauriInternals;
  };
  const tauri = globals.__TAURI__;
  const internals = globals.__TAURI_INTERNALS__;

  // withGlobalTauri=false still exposes the Tauri v2 IPC bridge on
  // window.__TAURI_INTERNALS__; prefer the shell's allow-listed command.
  if (internals?.invoke) {
    void internals.invoke("open_external", { url }).catch(() => {
      window.open(url, "_blank", "noopener,noreferrer");
    });
    return;
  }
  if (tauri?.core?.invoke) {
    void tauri.core.invoke("open_external", { url }).catch(() => {
      window.open(url, "_blank", "noopener,noreferrer");
    });
    return;
  }
  if (tauri?.opener?.openUrl) {
    void tauri.opener.openUrl(url).catch(() => {
      window.open(url, "_blank", "noopener,noreferrer");
    });
    return;
  }
  window.open(url, "_blank", "noopener,noreferrer");
}

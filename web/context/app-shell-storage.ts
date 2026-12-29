"use client";

import type { ResponseLanguage } from "@/i18n/languages";

import { browserStorage } from "@/shared/storage";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import {
  normalizeLanguage as normalizeAppLanguage,
  type AppLanguage,
} from "@/i18n/languages";

export type { AppLanguage } from "@/i18n/languages";

export type { ResponseLanguage } from "@/i18n/languages";

const SUPPORTED_RESPONSE_LANGUAGE_CODES: readonly ResponseLanguage[] = [
  "en",
  "zh",
  "zh-tw",
  "ja",
  "ko",
  "es",
  "fr",
  "de",
  "ru",
  "pt",
  "it",
  "ar",
  "pl",
  "uk",
  "ms",
  "vi",
  "tr",
];

export function isResponseLanguage(value: unknown): value is ResponseLanguage {
  return typeof value === "string" &&
    (SUPPORTED_RESPONSE_LANGUAGE_CODES as readonly string[]).includes(value);
}

const RESPONSE_LANGUAGE_ALIASES: Record<string, ResponseLanguage> = {
  "simplified chinese": "zh",
  "traditional chinese": "zh-tw",
  chinese: "zh",
  japanese: "ja",
  korean: "ko",
  spanish: "es",
  french: "fr",
  german: "de",
  russian: "ru",
  portuguese: "pt",
  "português": "pt",
  turkish: "tr",
  "türkçe": "tr",
  italian: "it",
  arabic: "ar",
  polish: "pl",
  ukrainian: "uk",
  malay: "ms",
  "bahasa melayu": "ms",
  vietnamese: "vi",
  "tiếng việt": "vi",
  "zh-cn": "zh",
};

export const ACTIVE_SESSION_STORAGE_KEY = "deeptutor.activeSessionId.tab";
export const LANGUAGE_STORAGE_KEY = "deeptutor-language";
export const RESPONSE_LANGUAGE_STORAGE_KEY = "deeptutor-response-language";
export const SIDEBAR_COLLAPSED_STORAGE_KEY = "deeptutor.sidebarCollapsed";
export const CHAT_RESPONSE_TIMEOUT_STORAGE_KEY =
  "deeptutor.chatResponseTimeout";
export const CODE_BLOCK_THEME_STORAGE_KEY = "deeptutor.code-block-theme";
export const CODE_BLOCK_SHOW_LINE_NUMBERS_STORAGE_KEY =
  "deeptutor.code-block-show-line-numbers";
export const CODE_BLOCK_WRAP_LONG_LINES_STORAGE_KEY =
  "deeptutor.code-block-wrap-long-lines";

// Mirror of the per-user ``chat_response_timeout`` UI preference. Cached in
// localStorage so the chat watchdog (a separate provider from Settings) can
// read it synchronously without its own fetch. Kept in sync on settings load.
export const DEFAULT_CHAT_RESPONSE_TIMEOUT_SECONDS = 180;
export const MIN_CHAT_RESPONSE_TIMEOUT_SECONDS = 30;
export const MAX_CHAT_RESPONSE_TIMEOUT_SECONDS = 1800;

export function clampChatResponseTimeout(seconds: number): number {
  if (!Number.isFinite(seconds)) return DEFAULT_CHAT_RESPONSE_TIMEOUT_SECONDS;
  return Math.min(
    MAX_CHAT_RESPONSE_TIMEOUT_SECONDS,
    Math.max(MIN_CHAT_RESPONSE_TIMEOUT_SECONDS, Math.round(seconds)),
  );
}

export function readStoredChatResponseTimeout(): number {
  if (typeof window === "undefined")
    return DEFAULT_CHAT_RESPONSE_TIMEOUT_SECONDS;
  try {
    const raw = browserStorage.readRaw(
      "local",
      CHAT_RESPONSE_TIMEOUT_STORAGE_KEY,
    );
    const parsed = raw ? Number.parseInt(raw, 10) : NaN;
    return Number.isFinite(parsed) && parsed > 0
      ? clampChatResponseTimeout(parsed)
      : DEFAULT_CHAT_RESPONSE_TIMEOUT_SECONDS;
  } catch {
    return DEFAULT_CHAT_RESPONSE_TIMEOUT_SECONDS;
  }
}

export function writeStoredChatResponseTimeout(seconds: number): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw(
      "local",
      CHAT_RESPONSE_TIMEOUT_STORAGE_KEY,
      String(clampChatResponseTimeout(seconds)),
    );
  } catch {
    // localStorage may be unavailable
  }
}

export const ACTIVE_SESSION_EVENT = "deeptutor:active-session";
export const LANGUAGE_EVENT = "deeptutor:language";
export const RESPONSE_LANGUAGE_EVENT = "deeptutor:response-language";
export const SIDEBAR_COLLAPSED_EVENT = "deeptutor:sidebar-collapsed";
export const CODE_BLOCK_SETTINGS_EVENT = "deeptutor:code-block-settings";

export function normalizeLanguage(
  value: string | null | undefined,
): AppLanguage {
  return normalizeAppLanguage(value);
}

export function resolveResponseLanguage(
  value: string | null | undefined,
  legacyLanguage: string | null | undefined = "zh",
): ResponseLanguage {
  const code = value?.trim().toLowerCase().replaceAll("_", "-");
  if ((SUPPORTED_RESPONSE_LANGUAGE_CODES as readonly string[]).includes(code ?? "")) {
    return code as ResponseLanguage;
  }
  const base = code?.split("-", 1)[0];
  if ((SUPPORTED_RESPONSE_LANGUAGE_CODES as readonly string[]).includes(base ?? "")) {
    return base as ResponseLanguage;
  }
  return RESPONSE_LANGUAGE_ALIASES[code ?? ""] ?? normalizeLanguage(legacyLanguage);
}

export function readStoredLanguage(): AppLanguage {
  if (typeof window === "undefined") return "zh";
  try {
    return normalizeLanguage(
      browserStorage.readRaw("local", LANGUAGE_STORAGE_KEY),
    );
  } catch {
    return "zh";
  }
}

/** Marker for the one-time "old English default → 中文 default" reset. */
const LANGUAGE_DEFAULT_MARKER_KEY = "deeptutor-language-default";
const LANGUAGE_DEFAULT_MARKER = "zh-1";

/**
 * Drop language values that are only the *old* default, once per browser.
 *
 * LinkTutor used to default to English and had no language control anywhere in
 * the student app, so a browser carrying `deeptutor-language=en` (or
 * `deeptutor-response-language=en`) never chose it — the app stamped it on the
 * first boot. Because the bootstrap only adopts the account's preference when
 * the browser has no value of its own, that stamped "en" then survived every
 * later upgrade and kept producing English narration for Chinese learners
 * whose settings file said zh.
 *
 * Clearing the two keys on the first run of a build that defaults to 中文 lets
 * the bootstrap adopt the account preference again, and the new language
 * control writes a deliberate choice from then on. Runs exactly once, so an
 * English choice made through the control is never wiped.
 */
export function migrateLegacyLanguageDefault(): void {
  if (typeof window === "undefined") return;
  try {
    // 讲解语言不再提供切换（面向国内 K12）：设置入口已撤，这里清掉历史残留，
    // 否则一台存过 en 的机器会永远按英文讲题，而界面上没有地方改回来。
    browserStorage.removeRaw("local", RESPONSE_LANGUAGE_STORAGE_KEY);
    if (
      browserStorage.readRaw("local", LANGUAGE_DEFAULT_MARKER_KEY) ===
      LANGUAGE_DEFAULT_MARKER
    ) {
      return;
    }
    const looksLikeOldDefault = (value: string | null) => {
      if (value === null) return true;
      const code = value.trim().toLowerCase().replaceAll("_", "-");
      return code === "" || code === "en" || code.startsWith("en-");
    };
    if (
      looksLikeOldDefault(
        browserStorage.readRaw("local", LANGUAGE_STORAGE_KEY),
      )
    ) {
      browserStorage.removeRaw("local", LANGUAGE_STORAGE_KEY);
    }
    if (
      looksLikeOldDefault(
        browserStorage.readRaw("local", RESPONSE_LANGUAGE_STORAGE_KEY),
      )
    ) {
      browserStorage.removeRaw("local", RESPONSE_LANGUAGE_STORAGE_KEY);
    }
    browserStorage.writeRaw(
      "local",
      LANGUAGE_DEFAULT_MARKER_KEY,
      LANGUAGE_DEFAULT_MARKER,
    );
    // Anything already mounted (a chat in progress reads the reply language on
    // every send) must not keep the value we just deleted.
    window.dispatchEvent(
      new CustomEvent(LANGUAGE_EVENT, { detail: { language: "zh" } }),
    );
    window.dispatchEvent(
      new CustomEvent(RESPONSE_LANGUAGE_EVENT, { detail: { language: "zh" } }),
    );
  } catch {
    // localStorage may be unavailable; defaults already resolve to 中文.
  }
}

/** Whether this browser has ever recorded a choice.
 *
 * ``readStoredLanguage`` cannot answer this: it normalizes a missing value to
 * the product default ("zh"), which is indistinguishable from an explicit
 * Chinese selection. The bootstrap needs the difference — it may only consult
 * the server-side preference when the browser has no choice of its own to
 * honour.
 */
export function hasStoredLanguage(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return browserStorage.readRaw("local", LANGUAGE_STORAGE_KEY) !== null;
  } catch {
    return false;
  }
}

export function writeStoredLanguage(language: AppLanguage): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw("local", LANGUAGE_STORAGE_KEY, language);
    window.dispatchEvent(
      new CustomEvent(LANGUAGE_EVENT, {
        detail: { language },
      }),
    );
  } catch {
    // localStorage may be unavailable
  }
}

/** Whether this browser has ever recorded a model-output-language choice.
 *
 * The mirror of {@link hasStoredLanguage}, and needed for the same reason but
 * on the other key. The two languages were split later than the interface one,
 * so a browser that predates the split has `deeptutor-language` and no
 * `deeptutor-response-language` — and gating adoption of the server's value on
 * `hasStoredLanguage` alone locks such a browser out of ever picking one up.
 */
export function hasStoredResponseLanguage(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return (
      browserStorage.readRaw("local", RESPONSE_LANGUAGE_STORAGE_KEY) !== null
    );
  } catch {
    return false;
  }
}

export function readStoredResponseLanguage(): ResponseLanguage {
  if (typeof window === "undefined") return "zh";
  try {
    const raw = browserStorage.readRaw("local", RESPONSE_LANGUAGE_STORAGE_KEY);
    // 讲解语言固定中文（面向国内 K12）：不再回落到界面语言。两者曾经共用
    // 一个值，界面一旦是 en（旧版本写进去的），讲解就跟着变英文，而设置页
    // 已经没有切换入口，用户改不回来。
    return raw ? resolveResponseLanguage(raw) : "zh";
  } catch {
    return "zh";
  }
}

export function writeStoredResponseLanguage(language: ResponseLanguage): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw("local", RESPONSE_LANGUAGE_STORAGE_KEY, language);
    window.dispatchEvent(
      new CustomEvent(RESPONSE_LANGUAGE_EVENT, {
        detail: { language },
      }),
    );
  } catch {
    // localStorage may be unavailable
  }
}

export function readStoredActiveSessionId(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return browserStorage.readRaw("session", `${ACTIVE_SESSION_STORAGE_KEY}:${activeWorkspaceId()}`);
  } catch {
    return null;
  }
}

export function writeStoredActiveSessionId(sessionId: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (sessionId) {
      browserStorage.writeRaw("session", `${ACTIVE_SESSION_STORAGE_KEY}:${activeWorkspaceId()}`, sessionId);
    } else {
      browserStorage.removeRaw("session", `${ACTIVE_SESSION_STORAGE_KEY}:${activeWorkspaceId()}`);
    }
    window.dispatchEvent(
      new CustomEvent(ACTIVE_SESSION_EVENT, {
        detail: { sessionId },
      }),
    );
  } catch {
    // sessionStorage may be unavailable
  }
}

export function readStoredSidebarCollapsed(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return (
      browserStorage.readRaw("local", SIDEBAR_COLLAPSED_STORAGE_KEY) === "1"
    );
  } catch {
    return false;
  }
}

export function writeStoredSidebarCollapsed(collapsed: boolean): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw(
      "local",
      SIDEBAR_COLLAPSED_STORAGE_KEY,
      collapsed ? "1" : "0",
    );
    window.dispatchEvent(
      new CustomEvent(SIDEBAR_COLLAPSED_EVENT, {
        detail: { collapsed },
      }),
    );
  } catch {
    // localStorage may be unavailable
  }
}

// Code block settings defaults
export const DEFAULT_CODE_BLOCK_THEME = "oneDark";
export const DEFAULT_CODE_BLOCK_SHOW_LINE_NUMBERS = false;
export const DEFAULT_CODE_BLOCK_WRAP_LONG_LINES = false;

export function normalizeCodeBlockTheme(
  value: string | null | undefined,
): string {
  if (!value || value.trim() === "") return DEFAULT_CODE_BLOCK_THEME;
  return value.trim();
}

export function readStoredCodeBlockTheme(): string {
  if (typeof window === "undefined") return DEFAULT_CODE_BLOCK_THEME;
  try {
    const raw = browserStorage.readRaw("local", CODE_BLOCK_THEME_STORAGE_KEY);
    return normalizeCodeBlockTheme(raw);
  } catch {
    return DEFAULT_CODE_BLOCK_THEME;
  }
}

export function writeStoredCodeBlockTheme(theme: string): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw(
      "local",
      CODE_BLOCK_THEME_STORAGE_KEY,
      normalizeCodeBlockTheme(theme),
    );
    window.dispatchEvent(
      new CustomEvent(CODE_BLOCK_SETTINGS_EVENT, {
        detail: { codeBlockTheme: normalizeCodeBlockTheme(theme) },
      }),
    );
  } catch {
    // localStorage may be unavailable
  }
}

export function normalizeCodeBlockShowLineNumbers(
  value: string | null | undefined,
): boolean {
  if (value === "true") return true;
  if (value === "false") return false;
  return DEFAULT_CODE_BLOCK_SHOW_LINE_NUMBERS;
}

export function readStoredCodeBlockShowLineNumbers(): boolean {
  if (typeof window === "undefined")
    return DEFAULT_CODE_BLOCK_SHOW_LINE_NUMBERS;
  try {
    const raw = browserStorage.readRaw(
      "local",
      CODE_BLOCK_SHOW_LINE_NUMBERS_STORAGE_KEY,
    );
    return normalizeCodeBlockShowLineNumbers(raw);
  } catch {
    return DEFAULT_CODE_BLOCK_SHOW_LINE_NUMBERS;
  }
}

export function writeStoredCodeBlockShowLineNumbers(show: boolean): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw(
      "local",
      CODE_BLOCK_SHOW_LINE_NUMBERS_STORAGE_KEY,
      String(show),
    );
    window.dispatchEvent(
      new CustomEvent(CODE_BLOCK_SETTINGS_EVENT, {
        detail: { codeBlockShowLineNumbers: show },
      }),
    );
  } catch {
    // localStorage may be unavailable
  }
}

export function normalizeCodeBlockWrapLongLines(
  value: string | null | undefined,
): boolean {
  if (value === "true") return true;
  if (value === "false") return false;
  return DEFAULT_CODE_BLOCK_WRAP_LONG_LINES;
}

export function readStoredCodeBlockWrapLongLines(): boolean {
  if (typeof window === "undefined") return DEFAULT_CODE_BLOCK_WRAP_LONG_LINES;
  try {
    const raw = browserStorage.readRaw(
      "local",
      CODE_BLOCK_WRAP_LONG_LINES_STORAGE_KEY,
    );
    return normalizeCodeBlockWrapLongLines(raw);
  } catch {
    return DEFAULT_CODE_BLOCK_WRAP_LONG_LINES;
  }
}

export function writeStoredCodeBlockWrapLongLines(wrap: boolean): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw(
      "local",
      CODE_BLOCK_WRAP_LONG_LINES_STORAGE_KEY,
      String(wrap),
    );
    window.dispatchEvent(
      new CustomEvent(CODE_BLOCK_SETTINGS_EVENT, {
        detail: { codeBlockWrapLongLines: wrap },
      }),
    );
  } catch {
    // localStorage may be unavailable
  }
}

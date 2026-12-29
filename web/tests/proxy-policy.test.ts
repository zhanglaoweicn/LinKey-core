import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { unstable_doesMiddlewareMatch } from "next/experimental/testing/server";
import { config as proxyConfig } from "../proxy";

// Unit tests for the pure middleware routing policy (web/lib/proxy-policy.ts).
// The policy is deliberately decoupled from `next/server`, so it can be
// exercised here without booting the Next runtime. proxy.ts itself is a thin
// adapter that maps these decisions onto NextResponse.

import {
  CODEX_CALLBACK_API_PATH,
  CODEX_CALLBACK_PATH,
  HANDOFF_PATH,
  classifyToken,
  isAuthExempt,
  isBackendPath,
  isCodexCallbackPath,
  isRetiredPagePath,
  isWebSocketPath,
  studentRedirectFor,
} from "../lib/proxy-policy";
import { prepareBackendForwardHeaders } from "../lib/backend-forward";

function makeToken(payload: Record<string, unknown>): string {
  const encode = (value: unknown) =>
    Buffer.from(JSON.stringify(value)).toString("base64url");
  return `${encode({ alg: "HS256" })}.${encode(payload)}.signature`;
}

test("isBackendPath matches /api and /ws paths only", () => {
  assert.equal(isBackendPath("/api/knowledge-bases"), true);
  assert.equal(isBackendPath("/ws/chat"), true);
  assert.equal(isBackendPath("/chat"), false);
  assert.equal(isBackendPath("/apidocs"), false); // no trailing slash → not backend
  assert.equal(isBackendPath("/logo.png"), false);
  assert.equal(isWebSocketPath("/ws"), true);
  assert.equal(isWebSocketPath("/ws/books"), true);
  assert.equal(isWebSocketPath("/ws-extra"), false);
});

test("large knowledge uploads bypass the buffering proxy", () => {
  const matches = (url: string) =>
    unstable_doesMiddlewareMatch({ config: proxyConfig, url });

  assert.equal(matches("http://localhost/api/knowledge-bases"), false);
  assert.equal(matches("http://localhost/api/knowledge-bases/list"), true);
  assert.equal(
    matches("http://localhost/api/knowledge-bases/my%20kb/upload"),
    false,
  );
  assert.equal(
    matches("http://localhost/api/knowledge-bases/my%20kb/files"),
    true,
  );
  assert.equal(matches("http://localhost/chat"), true);
});

test("backend proxy allows long-running agent requests", () => {
  const nextConfig = require(path.resolve(process.cwd(), "next.config.js")) as {
    experimental?: { proxyTimeout?: number };
  };
  assert.ok(
    (nextConfig.experimental?.proxyTimeout ?? 0) >= 30 * 60 * 1000,
    "proxyTimeout must accommodate long PageIndex and Co-Writer turns",
  );
});

test("isCodexCallbackPath matches only the exact public callback path", () => {
  assert.equal(CODEX_CALLBACK_PATH, "/auth/callback");
  assert.equal(CODEX_CALLBACK_API_PATH, "/api/auth/openai-codex/callback");
  assert.equal(isCodexCallbackPath("/auth/callback"), true);
  assert.equal(isCodexCallbackPath("/auth/callback/"), false);
  assert.equal(isCodexCallbackPath("/auth/callback/extra"), false);
  assert.equal(isCodexCallbackPath("/auth/callback-near"), false);
  assert.equal(isCodexCallbackPath("/Auth/callback"), false);
});

test("retired pages cannot fall through to colliding dynamic routes", () => {
  assert.equal(isRetiredPagePath("/partners/groups"), true);
  assert.equal(isRetiredPagePath("/partners/groups/new"), false);
  assert.equal(isRetiredPagePath("/partners/groups/group-1"), false);
  assert.equal(isRetiredPagePath("/partners/group-1"), false);
});

test("proxy rewrites the exact callback before backend routing and auth gating", () => {
  const source = readFileSync(path.resolve(process.cwd(), "proxy.ts"), "utf8");
  const callbackBranch = source.indexOf("if (isCodexCallbackPath(pathname))");
  const backendBranch = source.indexOf("if (isBackendPath(pathname))");
  const authGate = source.indexOf("if (!AUTH_ENABLED");

  assert.notEqual(callbackBranch, -1);
  assert.notEqual(backendBranch, -1);
  assert.notEqual(authGate, -1);
  assert.ok(callbackBranch < backendBranch);
  assert.ok(callbackBranch < authGate);
  assert.match(
    source,
    /NextResponse\.rewrite\(\s*new URL\(\s*CODEX_CALLBACK_API_PATH \+ search,\s*API_BASE_URL,?\s*\),?\s*\)/,
  );
});

test("legacy lockdown runs before backend routing and is env-gated", () => {
  const source = readFileSync(path.resolve(process.cwd(), "proxy.ts"), "utf8");
  const lockdown = source.indexOf("LINKEY_LEGACY_PAGES");
  const studentRedirect = source.indexOf("studentRedirectFor(pathname)");
  const backendBranch = source.indexOf("if (isBackendPath(pathname))");

  assert.notEqual(lockdown, -1, "lockdown env gate must exist in proxy.ts");
  assert.notEqual(studentRedirect, -1);
  assert.notEqual(backendBranch, -1);
  assert.ok(lockdown < backendBranch, "lockdown must run before backend rewrite");
  // 放行开关只在 proxy.ts 判断；策略函数保持纯净（不读 process.env）。
  const policy = readFileSync(
    path.resolve(process.cwd(), "lib/proxy-policy.ts"),
    "utf8",
  );
  assert.equal(policy.includes("process.env"), false);
});

test("isAuthExempt allows public static assets through the auth gate (issue #599)", () => {
  // The Next image optimizer re-fetches these over a cookie-less loopback; if
  // the gate blocked them the sidebar logo/banner would render broken.
  assert.equal(isAuthExempt("/logo.png"), true);
  assert.equal(isAuthExempt("/banner.png"), true);
  assert.equal(isAuthExempt("/logo_black.png"), true);
  assert.equal(isAuthExempt("/brand/color-logo.png"), true);
  assert.equal(isAuthExempt("/brand/color-word.png"), true);
  assert.equal(isAuthExempt("/brand/black-logo.png"), true);
  assert.equal(isAuthExempt("/brand/favicon-32x32.png"), true);
  assert.equal(isAuthExempt("/apple-touch-icon.png"), true);
  assert.equal(isAuthExempt("/provider-icons/openai.svg"), true);
  assert.equal(isAuthExempt("/pdfjs/wasm/openjpeg.wasm"), true);
});

test("isAuthExempt allows auth pages and Next internals", () => {
  assert.equal(isAuthExempt("/login"), true);
  assert.equal(isAuthExempt("/register"), true);
  assert.equal(isAuthExempt("/_next/data/build/chat.json"), true);
  assert.equal(isAuthExempt("/favicon-32x32.png"), true);
});

test("public handoff page is exempt without exposing protected route prefixes", () => {
  assert.equal(isAuthExempt(HANDOFF_PATH), true);
  assert.equal(isAuthExempt("/handoff/extra"), false);
  assert.equal(isAuthExempt("/handoff-lookalike"), false);
});

test("backend forwarding replaces client identity headers with frontend host", () => {
  const headers = prepareBackendForwardHeaders(
    new Headers({
      connection: "keep-alive, x-remove-me",
      cookie: "dt_token=session",
      forwarded: "for=1.2.3.4;host=attacker.example",
      host: "app.example",
      "x-forwarded-for": "1.2.3.4",
      "x-forwarded-host": "attacker.example",
      "x-forwarded-proto": "https",
      "x-real-ip": "1.2.3.4",
      "x-deeptutor-frontend-host": "attacker.example",
      "x-remove-me": "hop-by-hop",
    }),
  );

  assert.equal(headers.get("x-deeptutor-frontend-host"), "app.example");
  assert.equal(headers.get("cookie"), "dt_token=session");
  for (const name of [
    "connection",
    "forwarded",
    "x-forwarded-for",
    "x-forwarded-host",
    "x-forwarded-proto",
    "x-real-ip",
    "x-remove-me",
  ]) {
    assert.equal(headers.has(name), false, name);
  }
});

test("backend forwarding does not invent a frontend host from the Next URL", () => {
  const headers = prepareBackendForwardHeaders(new Headers({
    "x-forwarded-host": "app.example",
    "x-deeptutor-frontend-host": "app.example",
  }));
  assert.equal(headers.has("x-deeptutor-frontend-host"), false);
});

test("backend forwarding preserves only a valid WebSocket upgrade on /ws", () => {
  const source = new Headers({
    connection: "keep-alive, Upgrade, x-remove-me",
    upgrade: "websocket",
    host: "app.example",
    "sec-websocket-key": "test-key",
    "x-forwarded-for": "1.2.3.4",
    "x-remove-me": "hop-by-hop",
  });
  const websocket = prepareBackendForwardHeaders(source, {
    allowWebSocketUpgrade: true,
  });
  assert.equal(websocket.get("connection"), "Upgrade");
  assert.equal(websocket.get("upgrade"), "websocket");
  assert.equal(websocket.get("sec-websocket-key"), "test-key");
  assert.equal(websocket.get("x-deeptutor-frontend-host"), "app.example");
  assert.equal(websocket.has("x-forwarded-for"), false);
  assert.equal(websocket.has("x-remove-me"), false);

  const http = prepareBackendForwardHeaders(source);
  assert.equal(http.has("connection"), false);
  assert.equal(http.has("upgrade"), false);

  const invalid = prepareBackendForwardHeaders(
    new Headers({ connection: "Upgrade", upgrade: "h2c" }),
    { allowWebSocketUpgrade: true },
  );
  assert.equal(invalid.has("connection"), false);
  assert.equal(invalid.has("upgrade"), false);
});

test("isAuthExempt does NOT exempt protected app routes", () => {
  assert.equal(isAuthExempt("/chat"), false);
  assert.equal(isAuthExempt("/dashboard"), false);
  assert.equal(isAuthExempt("/space/agents"), false);
  assert.equal(isAuthExempt("/knowledge-bases"), false);
});

test("classifyToken reports missing for absent or empty cookie", () => {
  const now = 1_000_000_000_000;
  assert.equal(classifyToken(undefined, now), "missing");
  assert.equal(classifyToken("", now), "missing");
});

test("classifyToken reports malformed for non-JWT shapes", () => {
  const now = 1_000_000_000_000;
  assert.equal(classifyToken("a.b", now), "malformed"); // 2 segments
  assert.equal(classifyToken("a.b.c.d", now), "malformed"); // 4 segments
  // Valid 3-segment shape but the payload is not JSON → malformed.
  const notJson = `h.${Buffer.from("not-json").toString("base64url")}.s`;
  assert.equal(classifyToken(notJson, now), "malformed");
});

test("classifyToken honors expiry and accepts unexpired / expiry-less tokens", () => {
  const now = 1_000_000_000_000; // ms
  const nowSec = now / 1000;
  assert.equal(classifyToken(makeToken({ exp: nowSec + 3600 }), now), "valid");
  assert.equal(classifyToken(makeToken({ exp: nowSec - 1 }), now), "expired");
  assert.equal(classifyToken(makeToken({}), now), "valid"); // no exp claim
});

// ── LinKey 学生旧页整组封锁（2026-12-12 全面审计，升级 A4 逐条清单）──
// 审计结论：家长门户（/parent、/tutor/parent）自包含不链接旧页；冷启动落
// /tutor/lock（src-tauri/src/sidecar.rs start_path）；学生壳 21 条路由全部
// 自含。故 (workspace)+(utility)+(admin) 旧页对学生与家长都没有合法入口，
// 整组封死。/knowledge-bases 与 /settings 有更精确的学生壳落点，优先匹配。
// 上游 DeepTutor 开发需临时放行时设 LINKEY_LEGACY_PAGES=0（proxy.ts 读取，
// 策略函数保持纯净）。

test("studentRedirectFor sends the knowledge-bases deep link to the materials shelf", () => {
  assert.equal(studentRedirectFor("/knowledge-bases"), "/tutor/materials");
  assert.equal(studentRedirectFor("/knowledge-bases/xyz"), "/tutor/materials");
});

test("studentRedirectFor sends settings deep links to the tutor settings page", () => {
  assert.equal(studentRedirectFor("/settings"), "/tutor/settings");
  assert.equal(studentRedirectFor("/settings/model"), "/tutor/settings");
});

test("studentRedirectFor blocks every legacy (workspace)/(utility) route group wholesale", () => {
  for (const p of [
    "/chat",
    "/today",
    "/homework",
    "/mistakes",
    "/papers",
    "/courseware",
    "/learning",
    "/learning/mastery/abc/sessions",
    "/calendar",
    "/kanban",
    "/co-writer",
    "/whisper",
    "/partners",
    "/partners/xyz",
    "/space",
    "/space/skills",
    "/space/mcp",
    "/space/personas",
    "/personalization",
    "/profile",
    "/memory",
    "/notebooks",
    "/agents",
    "/guide",
    "/avatar-preview",
    "/session-handoff",
    "/admin",
  ]) {
    assert.equal(studentRedirectFor(p), "/tutor", `expected redirect for ${p}`);
  }
});

test("studentRedirectFor redirects the legacy workspace dashboard root", () => {
  assert.equal(studentRedirectFor("/"), "/tutor");
});

test("studentRedirectFor leaves tutor-shell, gate, viewer and backend paths alone", () => {
  assert.equal(studentRedirectFor("/tutor"), null);
  assert.equal(studentRedirectFor("/tutor/materials"), null);
  assert.equal(studentRedirectFor("/tutor/chat?x=1"), null);
  assert.equal(studentRedirectFor("/tutor/lock"), null);
  assert.equal(studentRedirectFor("/lock"), null); // 旧双门保留可达（无害，仅重定向到新门）
  assert.equal(studentRedirectFor("/parent"), null);
  assert.equal(studentRedirectFor("/viewer"), null);
  assert.equal(studentRedirectFor("/viewer?url=%2Ffiles%2Fa.pdf"), null);
  assert.equal(studentRedirectFor("/handoff"), null);
  assert.equal(studentRedirectFor("/login"), null);
  assert.equal(studentRedirectFor("/register"), null);
  assert.equal(studentRedirectFor("/api/knowledge-bases"), null); // 后端路径不拦
});

test("studentRedirectFor prefix match never bites lookalike paths", () => {
  assert.equal(studentRedirectFor("/chat-legacy"), null); // 无此路由，但不误伤
  assert.equal(studentRedirectFor("/partnerships"), null);
  assert.equal(studentRedirectFor("/settingsx"), null);
});

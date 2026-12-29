// Pure request-routing policy for the Next.js middleware (web/proxy.ts).
//
// This module deliberately carries NO dependency on `next/server`: it answers
// "what should happen to this request?" as plain, side-effect-free functions,
// while proxy.ts stays a thin adapter that turns those answers into
// NextResponse objects. Keeping the policy pure means the routing/auth rules
// can be unit-tested in the node harness without booting the Next runtime.

export const LOGIN_PATH = "/login";
export const HANDOFF_PATH = "/handoff";
export const COOKIE_NAME = "dt_token";
export const CODEX_CALLBACK_PATH = "/auth/callback";
export const CODEX_CALLBACK_API_PATH = "/api/auth/openai-codex/callback";
const RETIRED_PAGE_PATHS = new Set(["/partners/groups"]);

export function isCodexCallbackPath(pathname: string): boolean {
  return pathname === CODEX_CALLBACK_PATH;
}

/** Exact retired pages that would otherwise collide with a dynamic route. */
export function isRetiredPagePath(pathname: string): boolean {
  return RETIRED_PAGE_PATHS.has(pathname);
}

// ── LinKey 学生旧页整组封锁（2026-12-12 全面入口审计，升级 A4 逐条清单）──
//
// 审计结论（docs/evidence/2026-12-12-legacy-entry-audit.md）：
//   • 学生壳 /tutor/* 共 21 条路由，全部自含实现，无任何链向旧组的入口
//     （弹层/托盘/卡片均已 tutorMode 门控）；
//   • 家长门户（/parent、/tutor/parent、/tutor/report）自包含，不链接旧页；
//   • 桌面壳冷启动固定落 /tutor/lock（src-tauri/src/sidecar.rs start_path），
//     旧 /lock 双门仅作为遗留可达点保留（无害）；
//   • ChatMessageList 的 PartnerDraftCard（→/partners/:id）与 CreationDraftCard
//     （→/space/skills、/space/personas）是仅有的运行时旧页跳转，已在 UI 层
//     tutorMode 门控，这里作为网络层兜底。
//
// 故 (workspace)+(utility)+(admin) 旧页对学生与家长都没有合法入口，整组封死。
// /knowledge-bases 与 /settings 有更精确的学生壳落点，优先匹配。
// 上游 DeepTutor 开发需临时放行旧页时设 LINKEY_LEGACY_PAGES=0（由 proxy.ts
// 读取；本策略函数保持纯净，不做环境判断）。
const STUDENT_LEGACY_REDIRECTS: ReadonlyMap<string, string> = new Map([
  // 知识库管理台：学生的知识库入口是资料架（/tutor/materials）。
  ["/knowledge-bases", "/tutor/materials"],
  // 设置体系：学生的设置在学生壳内（/tutor/settings），不进上游设置页。
  ["/settings", "/tutor/settings"],
]);

const STUDENT_LEGACY_BLOCKED_PREFIXES: readonly string[] = [
  // (workspace) 组：chat / today / homework / mistakes / papers / courseware /
  // learning / calendar / kanban / co-writer / whisper / partners
  "/chat",
  "/today",
  "/homework",
  "/mistakes",
  "/papers",
  "/courseware",
  "/learning",
  "/calendar",
  "/kanban",
  "/co-writer",
  "/whisper",
  "/partners",
  // (utility) 组：agents / avatar-preview / guide / memory / notebooks /
  // personalization / profile / session-handoff / space
  //（knowledge-bases 与 settings 上面有专用落点，但前缀封也无害——先查专用表）
  "/agents",
  "/avatar-preview",
  "/guide",
  "/memory",
  "/notebooks",
  "/personalization",
  "/profile",
  "/session-handoff",
  "/space",
  // (admin) 组
  "/admin",
];

/** 学生/家长均禁入的旧页深链的重定向目标；学生壳、门、查看器等返回 null。 */
export function studentRedirectFor(pathname: string): string | null {
  for (const [prefix, target] of STUDENT_LEGACY_REDIRECTS) {
    if (pathname === prefix || pathname.startsWith(prefix + "/")) {
      return target;
    }
  }
  for (const prefix of STUDENT_LEGACY_BLOCKED_PREFIXES) {
    if (pathname === prefix || pathname.startsWith(prefix + "/")) {
      return "/tutor";
    }
  }
  // (workspace) 旧首页仪表盘（app/(workspace)/page.tsx）：整组封的一部分。
  if (pathname === "/") {
    return "/tutor";
  }
  return null;
}

// Paths whose responses come from the backend, not the Next app. The middleware
// rewrites these to DEEPTUTOR_API_BASE_URL so the browser can use frontend-
// relative URLs (e.g. `:3782/api/...` or `.../ws`) and let the rewrite
// bridge the origin gap.
export function isBackendPath(pathname: string): boolean {
  return (
    pathname.startsWith("/api/") ||
    isWebSocketPath(pathname) ||
    pathname.startsWith("/files/")
  );
}

export function isWebSocketPath(pathname: string): boolean {
  return pathname === "/ws" || pathname.startsWith("/ws/");
}

// Static assets served straight out of `web/public` (logos, favicons, fonts,
// provider icons, …). These must bypass the auth gate even in multi-user mode:
// the Next image optimizer re-fetches a referenced public image over a
// server-side loopback request that carries NO auth cookie, so gating the path
// bounces that fetch to /login and the `<Image>` renders as a broken icon
// (issue #599 — broken logo/banner after login). Public assets are
// non-sensitive by design, so allowing them through is safe.
const STATIC_ASSET =
  /\.(?:png|jpe?g|gif|svg|ico|webp|avif|woff2?|ttf|otf|txt|json|map|css|js|wasm)$/i;

// Paths the auth gate must never block: the auth pages themselves, Next.js
// internals, and public static assets (see STATIC_ASSET above).
export function isAuthExempt(pathname: string): boolean {
  return (
    pathname.startsWith(LOGIN_PATH) ||
    pathname.startsWith("/register") ||
    pathname === HANDOFF_PATH ||
    pathname.startsWith("/_next") ||
    pathname.startsWith("/favicon") ||
    STATIC_ASSET.test(pathname)
  );
}

export type TokenState = "missing" | "malformed" | "expired" | "valid";

// Classify the auth cookie WITHOUT trusting its signature — the middleware is a
// cheap front-line gate, not the authority (the backend does real verification
// on every API call). `nowMs` is injected rather than read from the clock so
// the classifier stays pure and testable.
export function classifyToken(
  token: string | undefined,
  nowMs: number,
): TokenState {
  if (!token) return "missing";

  // Expect a JWT: header.payload.signature
  const parts = token.split(".");
  if (parts.length !== 3) return "malformed";

  try {
    const payload = JSON.parse(
      Buffer.from(parts[1], "base64url").toString("utf-8"),
    );
    if (payload.exp && nowMs >= payload.exp * 1000) return "expired";
  } catch {
    return "malformed";
  }

  return "valid";
}

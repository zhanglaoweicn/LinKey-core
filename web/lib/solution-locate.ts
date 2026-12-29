/**
 * Pre-send “这道题以前解过” handoff helpers.
 *
 * A solution card points at the assistant message that produced it. When the
 * learner submits the same question again we jump to that message (possibly in
 * another conversation) and flash it, instead of spending another model turn.
 *
 * The target rides sessionStorage because the jump can cross routes and
 * remount ChatWorkspace. It is consumed once, only by the session it names.
 *
 * The skip marker is for explicit re-solve paths (the recall dialog's
 * “重新讲一遍”, or a paper problem that already passed through that dialog).
 * It is scoped to the exact text when known, so a stale marker cannot silently
 * disable the check for a different question typed later.
 */
import { browserStorage } from "@/shared/storage";

const PENDING_TARGET_KEY = "deeptutor.pendingConversationTarget";
const SKIP_NEXT_SEND_KEY = "deeptutor.skipSolutionLocate";
const TARGET_TTL_MS = 10 * 60 * 1000;
const SKIP_TTL_MS = 30 * 60 * 1000;

export interface PendingConversationTarget {
  sessionId: string;
  messageId?: string | number | null;
  at: number;
}

export function setPendingConversationTarget(input: {
  sessionId: string;
  messageId?: string | number | null;
}): void {
  if (typeof window === "undefined") return;
  const sessionId = String(input.sessionId || "").trim();
  if (!sessionId) return;
  try {
    browserStorage.writeRaw(
      "session",
      PENDING_TARGET_KEY,
      JSON.stringify({
        sessionId,
        messageId: input.messageId ?? null,
        at: Date.now(),
      }),
    );
  } catch {
    // Private-mode storage failure only costs the scroll-to-message landing;
    // the conversation still opens.
  }
}

export function consumePendingConversationTarget(
  sessionId: string,
): PendingConversationTarget | null {
  if (typeof window === "undefined") return null;
  const wanted = String(sessionId || "").trim();
  if (!wanted) return null;
  try {
    const raw = browserStorage.readRaw("session", PENDING_TARGET_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<PendingConversationTarget>;
    const entrySession = String(parsed?.sessionId || "").trim();
    const at = Number(parsed?.at || 0);
    const expired = !at || Date.now() - at > TARGET_TTL_MS;
    if (!entrySession || expired) {
      browserStorage.removeRaw("session", PENDING_TARGET_KEY);
      return null;
    }
    if (entrySession !== wanted) return null;
    browserStorage.removeRaw("session", PENDING_TARGET_KEY);
    return {
      sessionId: entrySession,
      messageId: parsed.messageId ?? null,
      at,
    };
  } catch {
    browserStorage.removeRaw("session", PENDING_TARGET_KEY);
    return null;
  }
}

/**
 * Let the next matching send bypass the pre-send locate check.
 *
 * With no `matchText` the very next send is skipped (synthetic auto-send click
 * happens immediately after marking). With `matchText`, only a send carrying
 * that exact text consumes it.
 */
export function markNextSendSkipsSolutionLocate(matchText?: string): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw(
      "session",
      SKIP_NEXT_SEND_KEY,
      JSON.stringify({ text: String(matchText ?? "").trim(), at: Date.now() }),
    );
  } catch {
    // Ignored: worst case the pre-send check runs and locates normally.
  }
}

export function consumeSkipSolutionLocate(...candidates: string[]): boolean {
  if (typeof window === "undefined") return false;
  try {
    const raw = browserStorage.readRaw("session", SKIP_NEXT_SEND_KEY);
    if (!raw) return false;
    const parsed = JSON.parse(raw) as { text?: string; at?: number };
    const at = Number(parsed?.at || 0);
    const expired = !at || Date.now() - at > SKIP_TTL_MS;
    if (expired) {
      browserStorage.removeRaw("session", SKIP_NEXT_SEND_KEY);
      return false;
    }
    const wanted = String(parsed?.text || "").trim();
    if (!wanted) {
      browserStorage.removeRaw("session", SKIP_NEXT_SEND_KEY);
      return true;
    }
    const texts = candidates.map((item) => String(item ?? "").trim()).filter(Boolean);
    if (texts.includes(wanted)) {
      browserStorage.removeRaw("session", SKIP_NEXT_SEND_KEY);
      return true;
    }
    return false;
  } catch {
    browserStorage.removeRaw("session", SKIP_NEXT_SEND_KEY);
    return false;
  }
}

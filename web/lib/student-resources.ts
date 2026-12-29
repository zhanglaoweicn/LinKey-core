/**
 * Student-shell resource allowlist (LinkTutor).
 *
 * The composer resource popup is a DeepTutor general-mode surface: chat
 * history, books, question banks, personas… none of those are decisions a
 * student should face mid-problem. The student shell keeps exactly three
 * entries — the textbook knowledge base, the mistake notebook, and plain
 * file attachments (plan-2026-12-11-kb-ask-linlaoshi.md, 任务 A1).
 *
 * Layered over the composer's two-tier popup:
 *  - layer 1 (`ComposerResources` items): knowledge / mistakes live here;
 *  - layer 2 (`ChatSpaceMenu`): only `attach` stays, everything else in
 *    `ITEM_ORDER` is hidden via `TUTOR_HIDDEN_SPACE_KEYS`.
 * Main-chat student mode renders no popup at all (`!tutorMode` gate), so
 * these lists only affect the side chat ("问林老师") surface.
 */

export const STUDENT_RESOURCE_KEYS = [
  'knowledge',
  'mistakes',
  'attach',
] as const

export type StudentResourceKey = (typeof STUDENT_RESOURCE_KEYS)[number]

const ALLOWED = new Set<string>(STUDENT_RESOURCE_KEYS)

export function isStudentResource(key: string): boolean {
  return ALLOWED.has(key)
}

/**
 * Keys of `ChatSpaceMenu`'s `ITEM_ORDER` hidden in the student shell.
 * `attach` stays; `knowledge`/`mistakes` are layer-1 items, not menu keys.
 */
export const TUTOR_HIDDEN_SPACE_KEYS = [
  'chat_history',
  'my_agents',
  'books',
  'reading',
  'notebooks',
  'question_bank',
  'persona',
  'memory',
] as const

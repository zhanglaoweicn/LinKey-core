/**
 * 学生壳知识库封装（零选择创建 + 收进知识库，plan 任务 B2）。
 *
 * 铁律：所有请求 payload 只带业务必需字段——`rag_provider`、
 * `embedding_model`、`search_mode` 一概不传，后端默认即
 * llamaindex 管线 + 套餐嵌入（services/embedding/plan_profile.py）。
 * 学生唯一感知的动作：点「收进知识库」→ 进度 → 完成。
 */

import { apiUrl } from '@/lib/api'

export const STUDENT_KB_NAME = '教材库'

/**
 * The learner's own KB. Each profile gets an isolated library so one child's
 * grade/subject material never leaks into another child's retrieval. The
 * backend assigns `kb_name`; the name fallback keeps legacy clients working.
 */
export function studentKbName(
  profile?: { kb_name?: string; name?: string } | null,
): string {
  const named = (profile?.kb_name || '').trim()
  if (named) return named
  const fallback = (profile?.name || '').trim()
  return fallback ? `${STUDENT_KB_NAME}·${fallback}` : STUDENT_KB_NAME
}

export interface StudentKbProgress {
  stage?: string
  message?: string
  error?: string
  error_code?: string
}

export interface StudentKbRef {
  name: string
  id?: string
  status?: string
  metadata?: {
    last_error?: string
    embedding_status?: string
    [key: string]: unknown
  }
  progress?: StudentKbProgress
  statistics?: {
    raw_documents?: number
    status?: string
    progress?: StudentKbProgress
    [key: string]: unknown
  }
}

/** Exact-name match against the KB list; preserves status/progress for error UX. */
export function findStudentKb(
  list: StudentKbRef[] | null | undefined,
  kbName: string = STUDENT_KB_NAME,
): StudentKbRef | null {
  if (!list?.length) return null
  const hit = list.find((kb) => kb.name === kbName)
  return hit ? { ...hit } : null
}

/** KB-level index failure message for the materials shelf; empty when healthy. */
export function studentKbFailureMessage(
  kb: StudentKbRef | null | undefined,
): string {
  if (!kb) return ''
  const status = String(kb.status || kb.statistics?.status || '').toLowerCase()
  const progress = kb.progress || kb.statistics?.progress || {}
  const stage = String(progress.stage || '').toLowerCase()
  if (status !== 'error' && status !== 'failed' && stage !== 'error' && stage !== 'failed') {
    return ''
  }
  const raw = String(
    progress.error || progress.message || kb.metadata?.last_error || '',
  ).trim()
  if (/InvalidSubscription|subscription|embedding|Cannot reach embedding API/i.test(raw)) {
    return '教材库索引失败：嵌入模型暂时不可用（套餐或配置问题）。请到「教材库」检查后重试。'
  }
  const firstLine = raw.split(String.fromCharCode(10))[0].trim()
  return firstLine
    ? `教材库索引失败：${firstLine.slice(0, 120)}`
    : '教材库索引失败，请到「教材库」查看详情并重试。'
}

/** Whether the KB is currently initializing/indexing (drives polling). */
export function studentKbIsProcessing(kb: StudentKbRef | null | undefined): boolean {
  if (!kb) return false
  const status = String(kb.status || kb.statistics?.status || '').toLowerCase()
  const stage = String(kb.progress?.stage || kb.statistics?.progress?.stage || '').toLowerCase()
  if (['ready', 'error', 'failed', 'needs_reindex'].includes(status)) return false
  if (['completed', 'error', 'failed', 'cancelled', ''].includes(stage)) {
    return ['initializing', 'processing', 'building', 'indexing', 'queued', 'running'].includes(status)
  }
  return true
}

/**
 * Normalize the KB list response. `/api/knowledge-bases/list` currently
 * returns a bare array; older/additional shapes wrap it in an object. Reading
 * only one shape made the second ingest believe 教材库 did not exist and try
 * to create it again ("already exists").
 */
export function parseKbList(body: unknown): StudentKbRef[] {
  if (Array.isArray(body)) return body as StudentKbRef[]
  if (body && typeof body === 'object') {
    const wrapped = (body as { knowledge_bases?: unknown }).knowledge_bases
    if (Array.isArray(wrapped)) return wrapped as StudentKbRef[]
  }
  return []
}

/**
 * Create-KB form: the name is the ONLY field. Provider / embedding /
 * search mode ride the backend defaults — see the module docblock.
 */
export function studentKbCreateForm(kbName: string = STUDENT_KB_NAME): FormData {
  const form = new FormData()
  form.append('name', kbName)
  return form
}

/**
 * Ingest payload for one material file. A brand-new student KB is created
 * by `POST /api/knowledge-bases` with the files attached (one-shot create
 * + index); an existing KB takes the `/api/knowledge-bases/{kb}/upload`
 * branch at the call site.
 */
export function studentKbIngestPayload(
  file: File,
  kbName: string = STUDENT_KB_NAME,
): {
  form: FormData
  path: string
} {
  // 后端 POST /api/knowledge-bases 的 name 是必填 Form 字段：只发 files
  // 会被 FastAPI 以 422「missing name」拒绝。复用创建表单的单一来源。
  const form = studentKbCreateForm(kbName)
  form.append('files', file)
  form.append('rel_paths', file.webkitRelativePath || '')
  return { form, path: '/api/knowledge-bases' }
}

/** Ingest-result variants for the materials shelf UI. */
export type IngestResult = { ok: true } | { ok: false; error: string }

/**
 * One-click ingest of a material file into the student KB:
 * list → same-name KB exists? → upload branch : create-with-files branch.
 * `listKbs` is injectable for tests; production passes the knowledge API
 * client's `listKnowledgeBases`.
 */
export async function ingestMaterialIntoStudentKb(
  file: File,
  deps?: {
    fetchFn?: typeof fetch
    listKbs?: () => Promise<StudentKbRef[]>
    /** 目标档案的教材库名；缺省用未隔离的旧库名 */
    kbName?: string
  },
): Promise<IngestResult> {
  const kbName = (deps?.kbName || '').trim() || STUDENT_KB_NAME
  const fetchFn = deps?.fetchFn ?? fetch
  const listKbs =
    deps?.listKbs ??
    (async () => {
      const res = await fetchFn(apiUrl('/api/knowledge-bases/list'), {
        cache: 'no-store',
      })
      if (!res.ok) throw new Error('知识库列表获取失败')
      return parseKbList(await res.json())
    })
  try {
    const existing = findStudentKb(await listKbs(), kbName)
    if (existing) {
      const form = new FormData()
      form.append('files', file)
      form.append('rel_paths', file.webkitRelativePath || '')
      const res = await fetchFn(
        apiUrl(`/api/knowledge-bases/${encodeURIComponent(existing.name)}/upload`),
        { method: 'POST', body: form },
      )
      if (!res.ok) throw new Error(await res.text().catch(() => ''))
      return { ok: true }
    }
    const { form, path } = studentKbIngestPayload(file, kbName)
    const res = await fetchFn(apiUrl(path), { method: 'POST', body: form })
    if (!res.ok) throw new Error(await res.text().catch(() => ''))
    return { ok: true }
  } catch (err) {
    return {
      ok: false,
      error: err instanceof Error && err.message ? err.message : '收进知识库失败，请重试',
    }
  }
}

/** Stable local identity for a material (badge persistence, single machine). */
export function materialKey(name: string, size: number, mtime: number): string {
  return `${name}:${size}:${mtime}`
}

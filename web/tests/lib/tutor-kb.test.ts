import assert from 'node:assert/strict'
import test from 'node:test'

import {
  STUDENT_KB_NAME,
  findStudentKb,
  ingestMaterialIntoStudentKb,
  parseKbList,
  studentKbCreateForm,
  studentKbFailureMessage,
  studentKbIngestPayload,
  studentKbName,
} from '../../lib/tutor-kb'

// 学生壳零选择创建知识库（plan-2026-12-11-kb-ask-linlaoshi.md 任务 B2）。
// 铁律：payload 里绝不出现 rag_provider / embedding_model / search_mode——
// 后端默认即 llamaindex + 套餐嵌入，任何显式值都会把选择权还给用户。

test('student KB has a fixed name 教材库', () => {
  assert.equal(STUDENT_KB_NAME, '教材库')
})

test('each learner profile resolves to its own KB name', () => {
  assert.equal(studentKbName({ kb_name: '教材库·小亮' }), '教材库·小亮')
  assert.equal(studentKbName({ name: '小亮' }), '教材库·小亮')
  assert.equal(studentKbName(null), STUDENT_KB_NAME)
})

test('findStudentKb matches by exact name, ignoring provenance labels', () => {
  const list = [
    { name: '工作笔记', id: 'a' },
    { name: '教材库', id: 'b', provenance_label: 'local' },
    { name: '教材库备份', id: 'c' },
  ]
  assert.equal(findStudentKb(list)?.id, 'b')
  assert.equal(findStudentKb([{ name: '教材库备份', id: 'c' }]), null)
  assert.equal(findStudentKb([]), null)
})

test('findStudentKb can match an isolated profile KB', () => {
  const list = [
    { name: '教材库', id: 'legacy' },
    { name: '教材库·小亮', id: 'xiaoliang' },
  ]
  assert.equal(findStudentKb(list, '教材库·小亮')?.id, 'xiaoliang')
  assert.equal(findStudentKb(list, '教材库·小明'), null)
})

test('create form carries ONLY the name — no provider, no embedding, no search mode', () => {
  const form = studentKbCreateForm()
  const keys = [...form.keys()]
  assert.deepEqual(keys, ['name'])
  assert.equal(form.get('name'), STUDENT_KB_NAME)
})

test('ingest payload carries name + files — provider/embedding stay default', () => {
  const file = new File(['pdf-bytes'], 'math.pdf', { type: 'application/pdf' })
  const { form, path } = studentKbIngestPayload(file)
  assert.equal(path, '/api/knowledge-bases')
  // name 是后端 Form(...) 必填项：缺了会被 422「Field required」拒绝，
  // 用户看到的就是资料架上的原始 JSON 报错。
  assert.deepEqual([...form.keys()], ['name', 'files', 'rel_paths'])
  assert.equal(form.get('name'), STUDENT_KB_NAME)
  assert.equal(form.get('files'), file)
  assert.equal(form.get('rel_paths'), '')
})

test('parseKbList accepts both the bare array and the wrapped shape', () => {
  const row = { name: '教材库', id: 'admin:kb:教材库' }
  assert.deepEqual(parseKbList([row]), [row])
  assert.deepEqual(parseKbList({ knowledge_bases: [row] }), [row])
  assert.deepEqual(parseKbList(null), [])
  assert.deepEqual(parseKbList({}), [])
})

test('ingest uploads to the active profile KB instead of creating it again', async () => {
  const calls: string[] = []
  const fetchFn = (async (input: RequestInfo | URL) => {
    calls.push(String(input))
    return new Response('{}', { status: 200 })
  }) as typeof fetch
  const profileKb = '教材库·小亮'
  const result = await ingestMaterialIntoStudentKb(
    new File(['bytes'], 'second.pdf', { type: 'application/pdf' }),
    {
      fetchFn,
      kbName: profileKb,
      listKbs: async () => [{ name: profileKb, id: 'kb-1' }],
    },
  )
  assert.equal(result.ok, true)
  assert.equal(calls.length, 1)
  assert.ok(calls[0].includes(encodeURIComponent(profileKb)))
  assert.ok(calls[0].includes('/upload'))
})

test('creating a profile KB sends that exact name', async () => {
  let sent: FormData | undefined
  const fetchFn = (async (_input: RequestInfo | URL, init?: RequestInit) => {
    sent = init?.body as FormData
    return new Response('{}', { status: 200 })
  }) as typeof fetch
  const result = await ingestMaterialIntoStudentKb(
    new File(['bytes'], 'first.pdf', { type: 'application/pdf' }),
    { fetchFn, kbName: '教材库·小明', listKbs: async () => [] },
  )
  assert.equal(result.ok, true)
  assert.equal(sent?.get('name'), '教材库·小明')
})

test('findStudentKb keeps KB-level failure state', () => {
  const list = [
    {
      name: '教材库',
      id: 'kb-1',
      status: 'error',
      progress: { stage: 'error', error: 'InvalidSubscription' },
    },
  ]
  const kb = findStudentKb(list)
  assert.equal(kb?.status, 'error')
  assert.match(studentKbFailureMessage(kb), /嵌入模型暂时不可用/)
})

test('studentKbFailureMessage is empty for a healthy KB', () => {
  assert.equal(studentKbFailureMessage({ name: '教材库', status: 'ready' }), '')
  assert.equal(studentKbFailureMessage(null), '')
})

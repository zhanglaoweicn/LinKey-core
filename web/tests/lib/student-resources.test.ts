import assert from 'node:assert/strict'
import test from 'node:test'

import {
  STUDENT_RESOURCE_KEYS,
  TUTOR_HIDDEN_SPACE_KEYS,
  isStudentResource,
} from '../../lib/student-resources'

// 学生壳资源弹层收敛（plan-2026-12-11-kb-ask-linlaoshi.md 任务 A1）。
// 学生侧聊只保留三类：知识库 / 错题本 / 上传附件；其余 DeepTutor
// 通用端决策项（聊天历史/书籍/阅读/题库/人格/记忆/智能体）全部隐藏。

test('student resource keys are exactly knowledge, mistakes, attach', () => {
  assert.deepEqual([...STUDENT_RESOURCE_KEYS].sort(), [
    'attach',
    'knowledge',
    'mistakes',
  ])
})

test('isStudentResource accepts the three student keys', () => {
  for (const key of STUDENT_RESOURCE_KEYS) {
    assert.equal(isStudentResource(key), true, `expected ${key} to pass`)
  }
})

test('isStudentResource rejects DeepTutor general-mode resource keys', () => {
  const rejected = [
    'books',
    'reading',
    'question_bank',
    'my_agents',
    'persona',
    'memory',
    'chat_history',
    'notebooks',
  ]
  for (const key of rejected) {
    assert.equal(isStudentResource(key), false, `expected ${key} to be rejected`)
  }
})

test('isStudentResource rejects arbitrary strings', () => {
  assert.equal(isStudentResource(''), false)
  assert.equal(isStudentResource('skills'), false)
  assert.equal(isStudentResource('KNOWLEDGE'), false) // 大小写敏感，防误放行
})

// ChatSpaceMenu 的 ITEM_ORDER 里学生壳只留 attach（knowledge 走第一层
// resourceItems，mistakes 同理），其余整项隐藏。
test('tutor hidden space keys cover every non-attach selectable key', () => {
  const hidden = new Set<string>(TUTOR_HIDDEN_SPACE_KEYS)
  for (const key of [
    'chat_history',
    'my_agents',
    'books',
    'reading',
    'notebooks',
    'question_bank',
    'persona',
    'memory',
  ]) {
    assert.equal(hidden.has(key), true, `expected ${key} to be hidden`)
  }
  assert.equal(hidden.has('attach'), false, 'attach must stay visible')
  assert.equal(hidden.has('knowledge'), false, 'knowledge lives in layer 1')
  assert.equal(hidden.has('mistakes'), false, 'mistakes lives in layer 1')
})

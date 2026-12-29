import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { ChatMessageList } from '@/features/chat/messages'
import type { StreamEvent } from '@/features/chat/model/protocol'
import { compactTracePreview } from '@/features/chat/trace/memory'
import { initI18n } from '@/i18n/init'

initI18n('en')

const intro = 'Let me clarify your learning goal.\n\n'
const followup = 'I will check your current topics.\n\n'
const answer = 'You are studying state machines.'

function event(
  type: StreamEvent['type'],
  metadata: Record<string, unknown>,
  content = ''
): StreamEvent {
  return {
    type,
    metadata,
    content,
    source: 'chat',
    stage: 'responding',
    session_id: 's1',
    turn_id: 't1',
    seq: 0,
    timestamp: 0,
  }
}

/**
 * The call itself, shaped the way the dispatcher shapes it: a
 * ``call_kind="tool_planning"`` / ``trace_group="tool_call"`` row naming the
 * tool, which is what turns it into an activity row rather than a bare stage
 * label.
 */
function asking(id: string, offset: number) {
  return event(
    'tool_call',
    {
      call_id: `trace-${id}`,
      trace_id: `trace-${id}`,
      label: 'Tool call',
      call_kind: 'tool_planning',
      trace_role: 'tool',
      trace_group: 'tool_call',
      tool_call_id: id,
      tool_name: 'ask_user',
      assistant_content_offset: offset,
      args: { questions: [{ prompt: `Which goal (${id})?` }] },
    },
    'ask_user'
  )
}

function question(id: string, offset: number) {
  return event('tool_result', {
    tool_call_id: id,
    assistant_content_offset: offset,
    tool_metadata: {
      ask_user: {
        questions: [
          {
            id,
            prompt: `Which goal (${id})?`,
            options: [{ label: 'Continue learning' }],
          },
        ],
      },
    },
  })
}

function resolved(id: string) {
  return event('progress', {
    ask_user_resolved: true,
    ask_user_tool_call_id: id,
    answers: [{ questionId: id, text: 'Continue learning' }],
  })
}

const pending = [
  event('content', { call_id: 'r1', call_kind: 'agent_loop_round' }, intro),
  asking('q1', intro.length),
  question('q1', intro.length),
]
const resumed = [
  ...pending,
  resolved('q1'),
  event('content', { call_id: 'r2', call_kind: 'agent_loop_round' }, followup),
  event(
    'tool_call',
    {
      call_id: 'topics',
      label: 'Current topics',
      assistant_content_offset: intro.length + followup.length,
    },
    'mastery_topics'
  ),
  event(
    'tool_result',
    {
      call_id: 'topics',
      assistant_content_offset: intro.length + followup.length,
    },
    'State machines'
  ),
]

function conversation(
  events: StreamEvent[],
  content: string,
  isStreaming: boolean,
  onSubmitUserReply = vi.fn()
) {
  return (
    <ChatMessageList
      messages={[{ id: 1, role: 'assistant', parentMessageId: null, content, events }]}
      isStreaming={isStreaming}
      onSubmitUserReply={onSubmitUserReply}
      onCopyAssistantMessage={async () => undefined}
      onRegenerateMessage={() => undefined}
    />
  )
}

describe('ask_user trace continuity', () => {
  const assistant = () => document.querySelectorAll('[data-chat-message-role="assistant"]')
  const submitButton = () => screen.queryByRole('button', { name: 'Submit' })
  it('submits the selected answer once and restores the completed message without reopening the question', async () => {
    const user = userEvent.setup()
    const submit = vi.fn(async () => true)
    const { rerender } = render(conversation(pending, intro, true, submit))
    await user.click(screen.getByRole('button', { name: /Continue learning/ }))
    await user.click(screen.getByRole('button', { name: 'Submit' }))
    expect(submit).toHaveBeenCalledTimes(1)
    expect(submit).toHaveBeenCalledWith(
      expect.objectContaining({
        answers: [{ questionId: 'q1', text: 'Continue learning' }],
      })
    )
    rerender(conversation(resumed, intro + followup, true, submit))
    expect(submitButton()).toBeNull()
    const done = [
      ...resumed,
      event('content', { call_id: 'r3', call_kind: 'agent_loop_round' }, answer),
      event('done', { status: 'completed' }),
    ]
    for (const events of [done, compactTracePreview(done).events]) {
      rerender(conversation(events, intro + followup + answer, false, submit))
      expect(assistant()).toHaveLength(1)
      expect(screen.getByText(answer)).toBeVisible()
      expect(submitButton()).toBeNull()
      expect(screen.queryByText('Which goal (q1)?')).toBeNull()
    }
  })
  it('keeps activity above a single pending clarification', () => {
    render(conversation(pending, intro, true))
    const question = screen.getByText('Which goal (q1)?')
    const activity = screen.getByRole('status')
    expect(
      activity.compareDocumentPosition(question) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy()
    expect(question).toBeVisible()
    expect(submitButton()).toBeVisible()
    expect(assistant()).toHaveLength(1)
  })
  it('keeps only the pending question interactive across consecutive clarifications', () => {
    const offset = intro.length + followup.length
    const events = [...resumed, asking('q2', offset), question('q2', offset)]
    const { rerender } = render(conversation(events, intro + followup, true))
    expect(screen.getByText('Which goal (q2)?')).toBeVisible()
    expect(screen.queryByText('Which goal (q1)?')).toBeNull()
    expect(submitButton()).toBeVisible()
    const done = [...events, resolved('q2')]
    rerender(conversation(done, intro + followup, true))
    expect(submitButton()).toBeNull()
    expect(assistant()).toHaveLength(1)
    expect(
      compactTracePreview(done)
        .events.filter(e => e.metadata?.ask_user_resolved)
        .map(e => e.metadata?.ask_user_tool_call_id)
    ).toEqual(['q1', 'q2'])
  })
  it('continues one activity when a turn starts directly with a question', () => {
    const first = [asking('q1', 0), question('q1', 0)]
    const { rerender } = render(conversation(first, '', true))
    expect(screen.getByText('Which goal (q1)?')).toBeVisible()
    const events = [
      ...first,
      resolved('q1'),
      event('content', { call_id: 'r2', call_kind: 'agent_loop_round' }, followup),
      event(
        'tool_call',
        { call_id: 'topics', label: 'Current topics', assistant_content_offset: followup.length },
        'mastery_topics'
      ),
    ]
    rerender(conversation(events, followup, true))
    expect(assistant()).toHaveLength(1)
    expect(screen.getByRole('status')).toBeVisible()
    expect(submitButton()).toBeNull()
  })
})

import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ChatMessageList } from '@/features/chat/messages'
import { initI18n } from '@/i18n/init'
import { problemKey, startHintMode } from '@/lib/ask-question'
import { setFeatureFlagsForTests } from '@/hooks/useFeatureFlags'
vi.mock('@/features/chat/messages/RelatedLessonCard', () => ({ default: () => null }))

initI18n('en')

beforeEach(() => {
  window.localStorage.clear()
  window.sessionStorage.clear()
  setFeatureFlagsForTests({
    knowledgeMicroLessons: true,
    problemVideoLessonUi: true,
    problemVideoLessonGeneration: true,
  })
})

afterEach(() => {
  setFeatureFlagsForTests(null)
  cleanup()
})

const question = 'Explain this problem step by step:\n求抛物线 y=x^2 的顶点。'

type FollowupHandler = (
  question: string,
  attachments: Array<{ type: string; base64?: string | null; url?: string | null }>,
) => void

function renderList(
  onExplainAgainAnimated?: FollowupHandler,
  capability: string | undefined = 'deep_solve',
  onGenerateVideoLesson?: FollowupHandler,
) {
  return render(
    <ChatMessageList
      messages={[
        {
          id: 1,
          role: 'user',
          content: question,
          parentMessageId: null,
          attachments: [
            { type: 'image', base64: 'image-bytes', mime_type: 'image/jpeg' },
          ],
        },
        {
          id: 2,
          role: 'assistant',
          parentMessageId: 1,
          capability,
          content: '这道题的顶点是原点。先把平方项配方，再读出顶点坐标。',
        },
      ]}
      isStreaming={false}
      onCopyAssistantMessage={async () => undefined}
      onRegenerateMessage={() => undefined}
      onExplainAgainAnimated={onExplainAgainAnimated}
      onGenerateVideoLesson={onGenerateVideoLesson}
    />,
  )
}

describe('animated re-explanation after a dialogue explanation', () => {
  // 2026-12-12 产品决策：math_animator（动画解题）从全站入口下线，
  // 表达力由视频解题覆盖，静态图保留画图解题。底层能力与历史消息渲染保留。
  it('no longer offers the manim re-explanation button', () => {
    renderList(vi.fn())

    expect(screen.queryByRole('button', { name: '动画再讲' })).toBeNull()
  })

  it('hides the courseware button when the local-only video UI switch is off', () => {
    setFeatureFlagsForTests({ problemVideoLessonUi: false })
    renderList(undefined, 'deep_solve', vi.fn())

    expect(screen.queryByRole('button', { name: '视频解题' })).toBeNull()
  })

  it('keeps the auto-routed diagram re-explanation available', async () => {
    const onRun = vi.fn()
    renderList(onRun)

    await userEvent.click(screen.getByRole('button', { name: '画图解题' }))

    expect(onRun).toHaveBeenCalledTimes(1)
    expect(onRun).toHaveBeenCalledWith(
      question,
      [expect.objectContaining({ type: 'image', base64: 'image-bytes' })],
      'auto',
    )
  })

  it('offers an animated courseware after the same explanation', async () => {
    const onVideo = vi.fn()
    renderList(undefined, 'deep_solve', onVideo)

    await userEvent.click(screen.getByRole('button', { name: '视频解题' }))

    expect(onVideo).toHaveBeenCalledTimes(1)
    expect(onVideo).toHaveBeenCalledWith(
      question,
      [expect.objectContaining({ type: 'image', base64: 'image-bytes' })],
    )
  })

  it('stays out of surfaces that do not offer the followup turn', () => {
    renderList()

    expect(screen.queryByRole('button', { name: '动画再讲' })).toBeNull()
  })
})

describe('follow-up actions after a process-mode attempt', () => {
  it('uses the original problem, not the student answer, after a guided attempt', async () => {
    const original = '解方程：2x + 3 = 11'
    startHintMode(problemKey(original))
    const onVideo = vi.fn()
    render(
      <ChatMessageList
        messages={[
          { id: 1, role: 'user', content: original },
          { id: 2, role: 'assistant', parentMessageId: 1, capability: 'chat', content: '先想想移项后得到什么。' },
          { id: 3, role: 'user', parentMessageId: 2, content: 'x = 4' },
          { id: 4, role: 'assistant', parentMessageId: 3, capability: 'chat', content: '得数对了，再把移项过程写清楚。' },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={async () => undefined}
        onRegenerateMessage={() => undefined}
        onGenerateVideoLesson={onVideo}
      />,
    )

    const buttons = screen.getAllByRole('button', { name: '视频解题' })
    await userEvent.click(buttons[buttons.length - 1])

    expect(onVideo).toHaveBeenLastCalledWith(original, [])
  })

  it('skips the attempt when a meta re-explain turn is the paired message', async () => {
    const original = '解方程：2x + 3 = 11'
    const onVideo = vi.fn()
    render(
      <ChatMessageList
        messages={[
          { id: 1, role: 'user', content: original },
          { id: 2, role: 'assistant', parentMessageId: 1, capability: 'chat', content: '先想想移项后得到什么。' },
          { id: 3, role: 'user', parentMessageId: 2, content: 'x = 4' },
          { id: 4, role: 'assistant', parentMessageId: 3, capability: 'chat', content: '得数对了。' },
          { id: 5, role: 'user', parentMessageId: 4, capability: 'visualize', content: ['请把这道题再讲一遍，重点把关键变化讲清楚。', '题目：x = 4'].join(String.fromCharCode(10)) },
          { id: 6, role: 'assistant', parentMessageId: 5, capability: 'visualize', content: '（已经用图示重新讲解）' },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={async () => undefined}
        onRegenerateMessage={() => undefined}
        onGenerateVideoLesson={onVideo}
      />,
    )

    const buttons = screen.getAllByRole('button', { name: '视频解题' })
    await userEvent.click(buttons[buttons.length - 1])

    expect(onVideo).toHaveBeenLastCalledWith(original, [])
  })
})

it("jumps to a completed explanation without dispatching another request", async()=>{
 const generate=vi.fn();
 const original="求 8 × 5";
 const events=[{type:"done" as const,timestamp:1,content:"",stage:"",source:"deep_solve",metadata:{}}];
 render(<ChatMessageList messages={[
 {id:1,role:"user",content:original,parentMessageId:null},
 {id:2,role:"assistant",content:"8 × 5 = 40",capability:"deep_solve",parentMessageId:1,events},
 {id:3,role:"user",content:original,parentMessageId:2},
 {id:4,role:"assistant",content:"长方形的面积是40。",capability:"visualize",parentMessageId:3}
 ]} isStreaming={false} onCopyAssistantMessage={async()=>undefined}
 onRegenerateMessage={generate} onExplainAgainAnimated={generate} onGenerateVideoLesson={generate}/>);
 await userEvent.click(screen.getByRole("button",{name:"回看对话解题"}));
 expect(document.activeElement?.getAttribute("data-chat-message-id")).toBe("2");
 expect(generate).not.toHaveBeenCalled();
})

it("opens only the exact preceding diagram while a video is streaming",async()=>{
 const generate=vi.fn();
 const view=(q:string)=><ChatMessageList messages={[
  {id:1,role:"user",content:"计算 8×5",parentMessageId:null},
  {id:2,role:"assistant",content:"已有图解",capability:"visualize",parentMessageId:1,
    events:[{type:"result",timestamp:1,stage:"result",source:"visualize",content:"",
      metadata:{render_type:"html",code:{content:"<div>面积</div>"}}}]},
  {id:3,role:"user",content:q,parentMessageId:2},
  {id:4,role:"assistant",content:"",parentMessageId:3,capability:"video_lesson"}
 ]} isStreaming={true} onCopyAssistantMessage={async()=>undefined}
 onRegenerateMessage={generate} onExplainAgainAnimated={generate} onGenerateVideoLesson={generate}/>;
 const {rerender}=render(view("计算 8×5"));
 await userEvent.click(screen.getByRole("button",{name:"等待时回看本题的画图解题"}));
 expect(document.activeElement?.getAttribute("data-chat-message-id")).toBe("2");
 expect(generate).not.toHaveBeenCalled();
 rerender(view("计算 8×6"));
 expect(screen.queryByText("等待时回看本题的画图解题")).toBeNull();
});

it("sends the new photo instead of going back to the older problem", async()=>{
 const onVideo=vi.fn();
 const photo={type:"image" as const,base64:"new-crop",mime_type:"image/jpeg"};
 render(<ChatMessageList messages={[
   {id:1,role:"user",content:"解方程 2x=8"},
   {id:2,role:"assistant",parentMessageId:1,capability:"chat",content:"两边除以2。"},
   {id:3,role:"user",parentMessageId:2,content:"再讲一遍",attachments:[photo]},
   {id:4,role:"assistant",parentMessageId:3,capability:"deep_solve",content:"这张新图中有一个三角形。"}
 ]} isStreaming={false} onCopyAssistantMessage={async()=>undefined}
 onRegenerateMessage={()=>undefined} onGenerateVideoLesson={onVideo}/>);
 const buttons=screen.getAllByRole("button",{name:"视频解题"});
 await userEvent.click(buttons[buttons.length-1]);
 expect(onVideo).toHaveBeenCalledWith("再讲一遍",[photo]);
});

import { cleanup, render, screen, fireEvent, waitFor } from '@testing-library/react'
import { it, expect, afterEach, vi } from 'vitest'
import MiniLessons from '@/components/tutor/MiniLessons'
const ctx = vi.hoisted(() => ({ child: 'A' }))
vi.mock('@/lib/tutor-profile-api', () => ({ getActiveChildId: () => ctx.child }))
vi.mock('@/lib/workspace-scope', () => ({ activeWorkspaceId: () => 'W' }))
afterEach(() => {
  cleanup()
  ctx.child = 'A'
  localStorage.clear()
})
it('links the experiment, requires independent practice and isolates profiles', async () => {
  const lab = vi.fn()
  render(<MiniLessons onLab={lab} />)
  const press = async (label: string) => fireEvent.click(await screen.findByText(label))
  await press('看例子')
  await press('做实验')
  await press('打开对应实验')
  expect(lab).toHaveBeenCalledWith('physics-044')
  await press('独立检测')
  await press('8 N')
  expect(screen.getByText('换题复测').hasAttribute('disabled')).toBe(true)
  await press('2 N')
  await press('换题复测')
  await press('2 倍')
  expect(screen.getByText(/2\/2/)).toBeTruthy()
  expect(localStorage.length).toBe(0)
  await press('在本机记住进度和收藏')
  await waitFor(() => expect(localStorage.length).toBe(1))
  ctx.child = 'B'
  await waitFor(() => expect(screen.queryByText(/2\/2/)).toBeNull())
  ctx.child = 'A'
  expect(await screen.findByText(/2\/2/)).toBeTruthy()
})
it('filters by topic and supports bookmarks without an AI account', async () => {
  render(<MiniLessons onLab={vi.fn()} />)
  fireEvent.click(await screen.findByText('收藏微课'))
  fireEvent.click(screen.getByText('只看收藏'))
  expect(screen.queryByText('滑轮省力也省功吗？')).toBeNull()
  fireEvent.click(screen.getByText('查看全部'))
  fireEvent.change(screen.getByLabelText('筛选微课'), { target: { value: '电路' } })
  expect(screen.queryByText('滑轮省力也省功吗？')).toBeNull()
  expect(screen.getByText('一盏灯灭了，另一盏呢？')).toBeTruthy()
})
it('keeps experiment notes scoped and only offers the delayed question after the deadline', async () => {
  const key = 'linkey.physics.v1.' + JSON.stringify(['W', 'A'])
  localStorage.setItem(
    key,
    JSON.stringify({
      'physics-044': { step: 2, passed: 2, saved: false, due: Date.now() + 3600000 },
    })
  )
  render(<MiniLessons onLab={vi.fn()} />)
  const note = await screen.findByLabelText('实验观察')
  fireEvent.change(note, { target: { value: '右臂加倍' } })
  const download = screen.getByText('导出实验报告')
  expect(download).toBeDisabled()
  fireEvent.change(screen.getByLabelText('我的结论'), { target: { value: '力减半' } })
  expect(download).toBeEnabled()
  expect(screen.queryByText('6 cm')).toBeNull()
  ctx.child = 'B'
  await waitFor(() => expect(screen.queryByDisplayValue('右臂加倍')).toBeNull())
  ctx.child = 'A'
  const data = JSON.parse(localStorage.getItem(key)!)
  data['physics-044'].due = Date.now() - 1
  localStorage.setItem(key, JSON.stringify(data))
  expect(await screen.findByDisplayValue('右臂加倍')).toBeTruthy()
  fireEvent.click(await screen.findByText('3 cm'))
  expect(screen.getByText(/再想一想/)).toBeVisible()
  fireEvent.click(screen.getByText('6 cm'))
  expect(screen.getByText(/复测已答对/)).toBeVisible()
  expect(JSON.parse(localStorage.getItem(key)!)['physics-044'].reviewed).toBeGreaterThan(0)
})

it.each([
  ['杠杆会向哪边转？', '6', '保持平衡', '左端', '4 N'],
  ['拉绳做的功去了哪里？', '40', '效率 60.0%', '60%', '20 J'],
  ['干路电流如何变化？', '0', '干路 0.2 A', '0.9 A', '0.5 A'],
])('records %s and schedules review', async (title, value, result, first, second) => {
  render(<MiniLessons onLab={vi.fn()} />)
  const press = async (t: string) => fireEvent.click(await screen.findByText(t))
  await press(title)
  await press('看例子')
  await press('做实验')
  fireEvent.change(screen.getByRole('slider'), { target: { value } })
  await press('记录到实验观察')
  expect((screen.getByLabelText('实验观察') as HTMLTextAreaElement).value).toContain(result)
  await press('独立检测')
  await press(first)
  await press('换题复测')
  await press(second)
  expect(screen.getByText(/2\/2/)).toBeTruthy()
})

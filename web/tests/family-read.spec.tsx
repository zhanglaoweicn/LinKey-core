import React from 'react'
import { it, expect, vi, afterEach } from 'vitest'
import { act, render, screen, fireEvent, cleanup } from '@testing-library/react'
import { homeRead, readWithin } from '@/lib/family-read'
import Report from '@/app/tutor/report/page'
const s = vi.hoisted(()=>({ id:'a',role:'parent', daily: vi.fn(), overview:vi.fn(), replace:vi.fn() }))
vi.mock('next/navigation',()=>({useRouter:()=>({replace:s.replace})}))
vi.mock('@/lib/session-role',()=>({useSessionRole:()=>s.role}))
vi.mock('@/lib/api',()=>({apiUrl:(p:string)=>p,apiFetch:s.overview}))
vi.mock('@/lib/seed-log',()=>({logSeedEvent:vi.fn()}))
vi.mock('@/lib/k12-study-api',()=>({fetchDailyReport:s.daily}))
vi.mock('@/lib/tutor-study-api',()=>({fetchTutorProfile:async()=>({})}))
vi.mock('@/components/tutor/TutorProfileProvider',()=>({useTutorProfile:()=>({activeProfile:{id:s.id,name:s.id}})}))
const ok=async()=>({ok:true,json:async()=>({ok:true,week:{problems_done:3}})})
afterEach(()=>{cleanup();s.role='parent';s.id='a';vi.useRealTimers();vi.resetAllMocks()})
it('bounds slow reads without treating zero as an error',async()=>{
 vi.useFakeTimers()
 const pending=homeRead(new Promise(()=>{}))
 await vi.advanceTimersByTimeAsync(5001)
 expect(await pending).toBeNull()
 expect(await homeRead(Promise.resolve(0))).toBe(0)
 expect(await homeRead(Promise.reject(new Error('offline')))).toBeNull()
 expect(vi.getTimerCount()).toBe(0)
})
it('does not retry or take late results',async()=>{
 vi.useFakeTimers()
 let resolve!:(n:number)=>void
 const result=readWithin(new Promise<number>(r=>{resolve=r}),50).catch(()=>-1)
 await vi.advanceTimersByTimeAsync(51)
 resolve(12)
 expect(await result).toBe(-1)
})
it('does not show missing data as an empty week and permits retry',async()=>{
 s.overview.mockResolvedValueOnce({ok:true,json:async()=>({ok:true})}).mockImplementation(ok)
 render(<Report/>)
 fireEvent.click(await screen.findByText('重新读取'))
 expect(await screen.findByText(/完成了 3 道题/)).toBeTruthy()
 expect(s.overview).toHaveBeenCalledTimes(2)
})
it('does not export a stale report when a retry fails',async()=>{
 s.overview.mockImplementation(ok)
 s.daily.mockResolvedValueOnce({html:'old'}).mockResolvedValueOnce({html:''})
 render(<Report/>)
 const b=await screen.findByRole('button',{name:'今日学习报告'})
 fireEvent.click(b)
 expect(await screen.findByTitle('今日学习报告')).toBeTruthy()
 fireEvent.click(b)
 expect((await screen.findByRole('alert')).textContent).toContain('本周报告仍可查看')
 expect(screen.queryByTitle('今日学习报告')).toBeNull()
})
it.each(['child','role'])('discards delayed daily report after %s changes',async(change)=>{
 s.overview.mockImplementation(ok)
 let resolve!:(v:unknown)=>void
 s.daily.mockImplementation(()=>new Promise(r=>{resolve=r}))
 const page=render(<Report/>)
 fireEvent.click(await screen.findByRole('button',{name:'今日学习报告'}))
 if(change==='child')s.id='b';else s.role='student'
 page.rerender(<Report/>)
 await act(async()=>resolve({html:'private content'}))
 s.role='parent'
 page.rerender(<Report/>)
 expect(await screen.findByText(s.id+'的本周报告')).toBeTruthy()
 expect(screen.queryByTitle('今日学习报告')).toBeNull()
})

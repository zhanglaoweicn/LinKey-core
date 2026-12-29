'use client'
/**
 * 资料架 / 教材库的同一级导航。
 *
 * 左侧导航只有「资料架」，右侧页面却叫「教材库」会让人以为进了另一个地方。
 * 这里把资料架收敛为两个页签：全部资料（原始文件）、教材库
 * （已收进知识库、问林老师可引用的资料）。
 *
 * 知识地图已于 2026-12-14 上提为「学习内容」的独立入口（ContentTabs），
 * 不再作为资料架的二级页签——它不是文档实体。
 */

import { useFeatureFlags } from '@/hooks/useFeatureFlags'
import Link from 'next/link'
import { usePathname } from 'next/navigation'

const TABS = [
  { href: '/tutor/materials', label: '全部资料' },
  { href: '/tutor/reading', label: '阅读中心' },
  { href: '/tutor/knowledge', label: '教材库' },
  { href: '/tutor/material-links', label: '资料与学情' },
] as const

export default function ShelfTabs() {
  const flags = useFeatureFlags()
  const pathname = usePathname() || ''
  return (
    <nav
      aria-label="资料架"
      className="flex flex-wrap items-center gap-1 border-b border-[var(--border)]"
    >
      {TABS.filter(tab => tab.href !== '/tutor/reading' || flags.tutorReadingCenter).map(tab => {
        const href = tab.href
        const active =
          tab.href === '/tutor/material-links' || tab.href === '/tutor/reading'
            ? pathname === tab.href
            : tab.href === '/tutor/materials'
              ? pathname.startsWith('/tutor/materials')
              : pathname.startsWith('/tutor/knowledge') &&
                !pathname.startsWith('/tutor/knowledge-map') &&
                !pathname.startsWith('/tutor/knowledge-lessons')
        return (
          <Link
            key={tab.href}
            href={href}
            aria-current={active ? 'page' : undefined}
            className={`-mb-px border-b-2 px-3 py-2 text-[14px] font-medium transition-colors ${
              active
                ? 'border-[var(--primary)] text-[var(--foreground)]'
                : 'border-transparent text-[var(--muted-foreground)] hover:text-[var(--foreground)]'
            }`}
          >
            {tab.label}
          </Link>
        )
      })}
    </nav>
  )
}

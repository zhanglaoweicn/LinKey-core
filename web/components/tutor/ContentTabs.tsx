"use client";
/**
 * 学习内容栏目的一级页签：微课 / 知识地图。
 *
 * 2026-12-14 IA 收敛前，「知识地图」藏在资料架的二级页签里，而「知识点」
 * 实际是知识点微课。现在两者上提为学习内容的同级入口，页内用这个页签
 * 保持同一套层级，不再借资料架的 ShelfTabs。
 */

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useFeatureFlags } from "@/hooks/useFeatureFlags";

const TABS = [
  {
    href: "/tutor/knowledge-lessons",
    label: "微课",
    match: ["/tutor/knowledge-lessons", "/tutor/courseware", "/tutor/kp"],
  },
  {
    href: "/tutor/knowledge-map",
    label: "知识地图",
    match: ["/tutor/knowledge-map"],
  },
] as const;

export default function ContentTabs() {
  const pathname = usePathname() || "";
  const flags = useFeatureFlags();
  const visibleTabs = TABS.filter(
    (tab) => tab.href !== "/tutor/knowledge-lessons" || flags.knowledgeMicroLessons,
  );
  if (visibleTabs.length < 2) return null;
  return (
    <nav
      aria-label="学习内容"
      className="flex items-center gap-1 border-b border-[var(--border)]"
    >
      {visibleTabs.map((tab) => {
        const active = tab.match.some(
          (area) => pathname === area || pathname.startsWith(`${area}/`),
        );
        return (
          <Link
            key={tab.href}
            href={tab.href}
            aria-current={active ? "page" : undefined}
            className={`-mb-px border-b-2 px-3 py-2 text-[12.5px] font-medium transition-colors ${
              active
                ? "border-[var(--primary)] text-[var(--foreground)]"
                : "border-transparent text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            }`}
          >
            {tab.label}
          </Link>
        );
      })}
    </nav>
  );
}

"use client";
/**
 * GateGuard（2026-11-16）：workspace 所有页面的身份门。
 *
 * 会话身份（sessionStorage linkey-role：student/parent）由 /lock 双门写入；
 * 本次会话未选身份（冷启动/新标签页/清存储）→ 一律重定向 /lock。
 * 放行后本组件不再干预（选过身份的会话内自由导航）。
 * /viewer 在 (workspace) 外，不经此门。
 */

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { Loader2 } from "lucide-react";
import { readSessionRole, useSessionRole } from "@/lib/session-role";

export default function GateGuard({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const role = useSessionRole();
  // LinKey（2026-12-12）：旧页整组封锁的客户端兜底。学生身份只允许学生壳
  // （/tutor/*）；(workspace)/(utility) 旧页对学生与家长都无合法入口
  // （家长门户 /parent、/tutor/parent 自包含），middleware 整组封之后本组件
  // 仅在 LINKEY_LEGACY_PAGES=0（上游开发放行）时仍能拦住学生误入。
  const allowed = role === "parent";

  // 兜底再查一次实时值：客户端路由切换时也拦一遍（原实现就是按 pathname 重查），
  // 中途身份被清掉不会留在页面里。
  useEffect(() => {
    const live = readSessionRole();
    if (live === "student") {
      router.replace("/tutor");
      return;
    }
    if (live !== "parent") router.replace("/lock");
  }, [pathname, router]);

  if (!allowed) {
    return (
      <div className="flex h-full items-center justify-center bg-[var(--background)]">
        <Loader2 size={18} className="animate-spin text-[var(--muted-foreground)]" />
      </div>
    );
  }
  return <>{children}</>;
}

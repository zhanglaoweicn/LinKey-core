"use client";
/**
 * LinkTutor 讲题页共用外壳（2026-12-02 去重）。
 *
 * `/tutor/chat` 与 `/tutor/chat/[sessionId]` 两个路由需要挂载完全相同的
 * provider 栈，之前两个 page.tsx 逐行复制，改一处就漂移。这里收敛成一份；
 * 路由参数 sessionId 由 ChatWorkspace 内部的 useChatRouteSession 读取，
 * 与页面组件无关，所以两个路由渲染同一个外壳即可。
 */

import { Suspense } from "react";
import AppShell from "@/components/layout/AppShell";
import ChatWorkspace from "@/features/chat/components/ChatWorkspace";
import { ChatRuntimeProvider } from "@/features/chat";
import { PageCustomizationProvider } from "@/context/PageCustomizationContext";
import { ReadingProvider } from "@/context/ReadingContext";
import { CapabilityAccessProvider } from "@/components/access/CapabilityAccessContext";
import CalendarRuntime from "@/features/calendar/components/CalendarRuntime";
import TaskBoardRuntime from "@/components/tasks/TaskBoardRuntime";
import { WorkspaceRuntimeBoundary } from "@/components/workspaces/WorkspaceRuntimeBoundary";

export default function TutorChatSurface() {
  return (
    <CapabilityAccessProvider>
      <PageCustomizationProvider>
        <Suspense>
          <WorkspaceRuntimeBoundary>
            <CalendarRuntime>
              <TaskBoardRuntime>
                <ChatRuntimeProvider>
                  <ReadingProvider>
                    <AppShell sidebar={null} pageBar={null} homeHref="/tutor" embedded>
                      <Suspense
                        fallback={
                          <div className="flex h-full items-center justify-center text-[13px] text-[var(--muted-foreground)]">
                            正在打开讲题…
                          </div>
                        }
                      >
                        <ChatWorkspace basePath="/tutor/chat" />
                      </Suspense>
                    </AppShell>
                  </ReadingProvider>
                </ChatRuntimeProvider>
              </TaskBoardRuntime>
            </CalendarRuntime>
          </WorkspaceRuntimeBoundary>
        </Suspense>
      </PageCustomizationProvider>
    </CapabilityAccessProvider>
  );
}

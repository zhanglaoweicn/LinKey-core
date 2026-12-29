import TutorChatSurface from "@/components/tutor/TutorChatSurface";

export const dynamic = "force-dynamic";

/**
 * LinkTutor 讲题页（带会话深链）。
 * sessionId 由 ChatWorkspace 的 useChatRouteSession 从路由读取并恢复会话，
 * 所以这里与 /tutor/chat 渲染同一个外壳。
 */
export default function TutorChatSessionPage() {
  return <TutorChatSurface />;
}

import TutorChatSurface from "@/components/tutor/TutorChatSurface";

export const dynamic = "force-dynamic";

/** LinkTutor 讲题页：复用聊天工作区，去掉旧侧栏，路由前缀走 /tutor/chat。 */
export default function TutorChatPage() {
  return <TutorChatSurface />;
}

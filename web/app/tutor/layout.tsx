import TutorShell from "@/components/tutor/TutorShell";
import { TutorProfileProvider } from "@/components/tutor/TutorProfileProvider";
import "./tutor-theme.css";
import "./learning-surfaces.css";
import "./constellation.css";
import "./first-use.css";

/**
 * LinkTutor 布局。主题锁定在根 ThemeScript 里按 /tutor 路径完成（首帧前
 * 执行），TutorShell 内还有一次挂载兜底；本地学习档案在这里注入上下文。
 */
export default function TutorLayout({ children }: { children: React.ReactNode }) {
  return (
    <TutorProfileProvider>
      <TutorShell>{children}</TutorShell>
    </TutorProfileProvider>
  );
}

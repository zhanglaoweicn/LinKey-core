"use client";
/**
 * StudentDashboard — 聊天空态的每日入口。
 *
 * 同一组件服务两套壳：
 * - workspace（旧 LinkKey）：/homework、/mistakes、/today/train；
 * - tutor（LinkTutor）：/tutor/chat（问一道题，自动开相机）、/tutor/mistakes、
 *   /tutor/training。
 * LinkTutor 里不能沿用旧路由，否则点“拍题”会掉回 LinkKey 的通用工作区。
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import { Camera, Dumbbell, NotebookText } from "lucide-react";
import { useTranslation } from "react-i18next";
import { listTrainingQueue } from "@/lib/homework-api";
import { getActiveChildId } from "@/lib/tutor-profile-api";
import { startAskQuestion } from "@/lib/ask-question";

export default function StudentDashboard({
  variant = "workspace",
}: {
  variant?: "workspace" | "tutor";
}) {
  const { t } = useTranslation();
  const isTutor = variant === "tutor";
  const [due, setDue] = useState<number | null>(null);

  useEffect(() => {
    let alive = true;
    // 口径与训练页同源（到期 + 从未排期）；LinkTutor 按当前档案，不写死 default。
    listTrainingQueue(isTutor ? getActiveChildId() : "default")
      .then((queue) => {
        if (alive) setDue(queue.length);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [isTutor]);

  return (
    <div className="mx-auto w-full max-w-[768px] px-6 pb-2">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Link
          href={isTutor ? "/tutor/chat" : "/homework"}
          prefetch={false}
          onClick={isTutor ? () => startAskQuestion() : undefined}
          className="group flex flex-col gap-2 rounded-2xl border border-[var(--border)] bg-[var(--popover)] p-4 transition-[border-color,transform] hover:border-[var(--primary)] active:scale-[0.98]"
        >
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-[var(--primary)]/12 text-[var(--primary)]">
            <Camera size={20} strokeWidth={1.8} />
          </span>
          <span className="text-[15px] font-semibold text-[var(--foreground)]">
            {isTutor ? "问一道题" : t("Homework capture")}
          </span>
          <span className="text-[12px] leading-relaxed text-[var(--muted-foreground)]">
            {isTutor ? "拍下不会的题，先提示再讲解" : t("Shoot a problem, get it explained step by step")}
          </span>
        </Link>

        <Link
          href={isTutor ? "/tutor/mistakes" : "/mistakes"}
          prefetch={false}
          className="group flex flex-col gap-2 rounded-2xl border border-[var(--border)] bg-[var(--popover)] p-4 transition-[border-color,transform] hover:border-[var(--primary)] active:scale-[0.98]"
        >
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-[var(--primary)]/12 text-[var(--primary)]">
            <NotebookText size={20} strokeWidth={1.8} />
          </span>
          <span className="text-[15px] font-semibold text-[var(--foreground)]">
            {t("Mistake notebook")}
          </span>
          <span className="text-[12px] leading-relaxed text-[var(--muted-foreground)]">
            {t("Wrong answers, gathered by knowledge point")}
          </span>
        </Link>

        <Link
          href={isTutor ? "/tutor/training" : "/today/train"}
          prefetch={false}
          className="group flex flex-col gap-2 rounded-2xl border border-[var(--border)] bg-[var(--popover)] p-4 transition-[border-color,transform] hover:border-[var(--primary)] active:scale-[0.98]"
        >
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-[var(--primary)]/12 text-[var(--primary)]">
            <Dumbbell size={20} strokeWidth={1.8} />
          </span>
          <span className="flex items-center gap-2 text-[15px] font-semibold text-[var(--foreground)]">
            {t("Today's training")}
            {due !== null && due > 0 ? (
              <span className="rounded-full bg-[var(--primary)]/15 px-1.5 py-0.5 text-[10px] font-medium text-[var(--primary)]">
                {due}
              </span>
            ) : null}
          </span>
          <span className="text-[12px] leading-relaxed text-[var(--muted-foreground)]">
            {due === null
              ? t("Train your mistakes")
              : due > 0
                ? t(`${due} 道错题到了复习时间`)
                : t("All caught up, see you tomorrow")}
          </span>
        </Link>
      </div>
    </div>
  );
}

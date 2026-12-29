import { Skeleton } from "@/shared/ui/Skeleton";

/**
 * 工作区路由加载骨架（2026-11-17）：替代各页裸 Loader 白屏，
 * 首屏结构先出现，内容随后填充（CLS 可控）。
 */
export default function WorkspaceLoading() {
  return (
    <div className="flex h-full w-full flex-col gap-4 p-6" aria-busy="true" aria-label="正在加载">
      <div className="space-y-2">
        <Skeleton className="h-6 w-40" />
        <Skeleton className="h-3.5 w-72" />
      </div>
      <div className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-20 rounded-xl" />
        ))}
      </div>
      <div className="mt-2 space-y-2.5">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-16 rounded-xl" />
        ))}
      </div>
    </div>
  );
}

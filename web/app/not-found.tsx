import Link from "next/link";

/** 404 兜底（2026-11-17）：此前未知路径落到 Next 默认页，与产品气质脱节。 */
export default function NotFound() {
  return (
    <div className="flex h-dvh items-center justify-center bg-[var(--background)] px-6">
      <div className="text-center">
        <p className="text-[13px] font-medium tracking-widest text-[var(--primary)]">404</p>
        <h1 className="mt-2 text-[17px] font-semibold text-[var(--foreground)]">这个页面不存在</h1>
        <p className="mt-1.5 text-[12.5px] text-[var(--muted-foreground)]">
          可能是链接过期，或者这项功能已经移到别处。
        </p>
        <Link
          href="/today"
          className="mt-5 inline-flex min-h-9 items-center rounded-lg bg-[var(--primary)] px-5 py-2 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-transform active:scale-95"
        >
          回首页
        </Link>
      </div>
    </div>
  );
}

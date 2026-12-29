"use client";

import Link from "next/link";
import { Lock } from "lucide-react";

/**
 * Shown when a feature route is opened directly while its local switch is off.
 * Backend routes remain in place; flip the flag to bring the page back.
 */
export default function FeatureDisabled({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="lt-page lt-page-narrow lt-scroll items-center justify-center">
      <div className="lt-empty">
        <span className="lt-empty-icon">
          <Lock size={22} />
        </span>
        <div className="text-[14px] font-semibold">{title}</div>
        <p className="max-w-[46ch] text-[12px] leading-relaxed text-[var(--lt-muted)]">
          {description}
        </p>
        <Link href="/tutor" className="lt-btn lt-btn-soft lt-btn-sm mt-1">
          返回今日学习
        </Link>
      </div>
    </div>
  );
}

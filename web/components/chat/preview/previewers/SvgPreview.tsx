"use client";

import { Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useBinarySource } from "./useBinarySource";

/**
 * SVG preview rendered with a native <img> (matches ChatComposer's pending
 * SVG chip). The file endpoint serves SVG as an opaque attachment, so fetch
 * the bytes and rebuild an image/svg+xml blob URL here. Scripts inside an SVG
 * do not execute under the <img> context, so this remains safe while keeping
 * the original preview experience intact.
 */
export default function SvgPreview({
  url,
  filename,
}: {
  url: string;
  filename: string;
}) {
  const { t } = useTranslation();
  const state = useBinarySource(url, "image/svg+xml");

  if (state.kind === "loading") {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-[12px] text-[var(--muted-foreground)]">
        <Loader2 size={14} className="animate-spin" />
        <span>{t("Loading preview…")}</span>
      </div>
    );
  }

  if (state.kind === "error" || !state.objectUrl) {
    return (
      <div className="flex h-full items-center justify-center px-6 text-center text-[12px] text-[var(--muted-foreground)]">
        {state.kind === "error" ? state.message : t("Preview is not available for this file type.")}
      </div>
    );
  }

  return (
    <div className="flex h-full w-full items-center justify-center bg-[var(--muted)]/30 p-6">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={state.objectUrl}
        alt={filename}
        className="max-h-full max-w-full object-contain"
      />
    </div>
  );
}

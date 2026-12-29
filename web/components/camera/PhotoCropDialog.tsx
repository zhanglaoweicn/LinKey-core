"use client";
/**
 * 统一的拍照后裁切弹窗。
 *
 * 拍题弹窗、今日训练、视频课件、拍整页都复用同一套 ShotCropper：
 * - 拖空白处新框、拖框内移动、8 个手柄调整；
 * - “使用整页”跳过裁切；
 * - “使用框选区”按框裁出 JPEG。
 */

import { useState } from "react";
import { Crop, X } from "lucide-react";
import ShotCropper, { type NormalizedBox } from "@/components/homework/ShotCropper";
import PageDeskew from "@/components/homework/PageDeskew";

export default function PhotoCropDialog({
  open,
  src,
  title = "框选要用的区域",
  hint = "只保留框里的内容；不框就直接使用整张照片。",
  wholeLabel = "使用整页",
  confirmLabel = "使用框选区",
  onCancel,
  onConfirm,
  initialTab = "crop",
  deskewOnly = false,
}: {
  open: boolean;
  src: string;
  title?: string;
  hint?: string;
  wholeLabel?: string;
  confirmLabel?: string;
  onCancel: () => void;
  onConfirm: (cropped: string | null, box: NormalizedBox | null) => void;
  /** 打开时停在哪个页签：拍歪了就直达"拉正"。 */
  initialTab?: "crop" | "deskew";
  /** 只做拉正（不改框选）：拉正完成即回传结果并关闭。 */
  deskewOnly?: boolean;
}) {
  // 拉正后的图留在弹窗内：切到"框选"时用的是拉正结果，取消则整张丢弃。
  const [workingSrc, setWorkingSrc] = useState(src);
  const [tab, setTab] = useState<"crop" | "deskew">(initialTab);

  // 换图或换"打开时停在哪个页签"就重置内部状态。用「渲染中调整 state」而不是
  // effect：effect 里重置会先渲染一帧旧图（闪一下上一张照片），是多一次级联渲染。
  const seed = `${src}|${initialTab}`;
  const [seededFor, setSeededFor] = useState(seed);
  if (seededFor !== seed) {
    setSeededFor(seed);
    setWorkingSrc(src);
    setTab(initialTab);
  }

  if (!open || !src) return null;
  return (
    <div className="lt-app lt-dialog-backdrop fixed inset-0 z-[90] flex items-center justify-center p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="lt-card flex h-[min(90vh,900px)] max-h-[94vh] w-full max-w-[min(1120px,94vw)] flex-col overflow-hidden"
      >
        <div className="flex items-start gap-3 border-b border-[var(--lt-line)] px-5 py-4">
          <div className="min-w-0 flex-1">
            <h2 className="text-[16px] font-semibold">{title}</h2>
            <p className="mt-0.5 text-[11.5px] leading-relaxed text-[var(--lt-muted)]">
              {deskewOnly
                ? hint
                : tab === "deskew"
                  ? "纸拍歪了？把四个圆点拖到卷子的四个角，拉正后再框选。"
                  : hint}
            </p>
            {deskewOnly ? null : (
            <div className="mt-2 inline-flex items-center gap-0.5 rounded-lg border border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-0.5">
              <button
                type="button"
                onClick={() => setTab("crop")}
                aria-pressed={tab === "crop"}
                className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11.5px] transition-colors ${
                  tab === "crop" ? "bg-[var(--lt-surface)] text-[var(--lt-ink)] shadow-sm" : "text-[var(--lt-muted)]"
                }`}
              >
                <Crop size={12} /> 框选
              </button>
              <button
                type="button"
                onClick={() => setTab("deskew")}
                aria-pressed={tab === "deskew"}
                className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11.5px] transition-colors ${
                  tab === "deskew" ? "bg-[var(--lt-surface)] text-[var(--lt-ink)] shadow-sm" : "text-[var(--lt-muted)]"
                }`}
              >
                拉正
              </button>
            </div>
            )}
          </div>
          <button
            type="button"
            aria-label="关闭"
            onClick={onCancel}
            className="grid h-8 w-8 flex-none place-items-center rounded-lg text-[var(--lt-muted)] hover:bg-[var(--lt-surface-2)]"
          >
            <X size={16} />
          </button>
        </div>
        <div
          className={`min-h-0 flex-1 p-4 ${
            tab === "crop" ? "flex flex-col" : "lt-scroll overflow-y-auto"
          }`}
        >
          {tab === "deskew" ? (
            <PageDeskew
              src={workingSrc}
              onApply={(next) => {
                if (deskewOnly) {
                  onConfirm(next, null);
                  return;
                }
                setWorkingSrc(next);
                setTab("crop");
              }}
            />
          ) : (
            <ShotCropper
              key={workingSrc}
              src={workingSrc}
              alt={title}
              fill
              wholeLabel={wholeLabel}
              confirmLabel={confirmLabel}
              onConfirm={(box, cropped) => onConfirm(cropped, box)}
            />
          )}
        </div>
      </div>
    </div>
  );
}

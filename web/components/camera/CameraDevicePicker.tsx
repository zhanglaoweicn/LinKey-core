"use client";
/** 统一的摄像头选择器：所有拍照入口共用同一份设备列表和选择。 */

import { Camera } from "lucide-react";

export function CameraDevicePicker({
  devices,
  deviceId,
  onChange,
  disabled = false,
  starting = false,
  className = "",
}: {
  devices: MediaDeviceInfo[];
  deviceId: string;
  onChange: (deviceId: string) => void;
  disabled?: boolean;
  starting?: boolean;
  className?: string;
}) {
  const emptyLabel = starting ? "正在识别摄像头…" : "未找到摄像头";
  return (
    <label className={`inline-flex min-w-0 items-center gap-1.5 text-[11.5px] text-[var(--lt-muted,var(--muted-foreground))] ${className}`}>
      <Camera size={12} className="shrink-0" />
      <select
        value={deviceId}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled || devices.length === 0}
        aria-label="摄像设备"
        className="h-7 max-w-[220px] rounded-lg border border-[var(--lt-line,var(--border))] bg-[var(--lt-surface,var(--background))] px-2 text-[11.5px] text-[var(--lt-ink-2,var(--foreground))] outline-none disabled:opacity-60"
      >
        {devices.length > 0 && !devices.some(d => d.deviceId === deviceId) && <option value={deviceId} disabled>请选择摄像头</option>}
        {devices.length === 0 ? <option value="">{emptyLabel}</option> : null}
        {devices.map((device, index) => (
          <option key={device.deviceId || `camera-${index}`} value={device.deviceId}>
            {device.label || `摄像头 ${index + 1}`}
          </option>
        ))}
      </select>
    </label>
  );
}

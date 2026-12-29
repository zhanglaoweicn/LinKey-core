"use client";
/**
 * 根级错误边界：布局层崩溃（Provider 挂载失败等）时的最后兜底。
 * 只能内联样式——此时全局 CSS/主题可能都不可用。
 */

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="zh-CN">
      <body style={{ margin: 0, background: "#1a1918", color: "#e8e4de", fontFamily: "system-ui, sans-serif" }}>
        <div
          style={{
            minHeight: "100dvh",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: 24,
          }}
        >
          <div style={{ maxWidth: 420, textAlign: "center" }}>
            <h1 style={{ fontSize: 16, fontWeight: 600, margin: 0 }}>应用启动异常</h1>
            <p style={{ fontSize: 13, lineHeight: 1.7, color: "#9b9590", marginTop: 8 }}>
              LinKey 在加载界面时出错。你的学习数据保存在本机，不会丢失。
            </p>
            {error?.digest ? (
              <p style={{ fontSize: 11, color: "#6e6a64", marginTop: 8 }}>错误编号：{error.digest}</p>
            ) : null}
            <button
              type="button"
              onClick={() => reset()}
              style={{
                marginTop: 16,
                minHeight: 36,
                padding: "8px 18px",
                borderRadius: 8,
                border: "none",
                background: "#d4734b",
                color: "#1a1918",
                fontSize: 13,
                fontWeight: 500,
                cursor: "pointer",
              }}
            >
              重试
            </button>
          </div>
        </div>
      </body>
    </html>
  );
}

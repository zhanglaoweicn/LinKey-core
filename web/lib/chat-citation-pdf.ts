/** Only same-origin managed PDF routes may enter the local file viewer. */
export function citationPdf(href: string, origin: string, child?: string) {
  try {
    if (!/^(?:\/(?!\/)|https?:\/\/)/i.test(href) || /[\\\r\n\t]/.test(href)) return;
    let url = new URL(href, origin);
    if (url.origin !== origin || url.username || url.password) return;
    if (url.pathname === "/viewer") {
      const nested = url.searchParams.get("url");
      if (!nested?.startsWith("/api/") || /[\\\r\n\t]/.test(nested)) return;
      url = new URL(nested, origin);
    }
    if (!/^\/api\/knowledge-bases\/[^/]+\/files\/.+\.pdf$/i.test(url.pathname)) return;
    const parts = url.pathname.split("/").map(decodeURIComponent);
    if (parts.some(p => p === ".." || p === "." || /[\\/\x00-\x1f]/.test(p))) return;
    if (child) url.searchParams.set("citation_child", child);
    const path = url.pathname + url.search + url.hash;
    return { type: "pdf", filename: parts.at(-1), mime_type: "application/pdf", url: path, id: "citation:" + path };
  } catch {
    return;
  }
}

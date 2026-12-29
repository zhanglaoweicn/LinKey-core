import { apiFetch, apiUrl } from "@/lib/api";

const BASE = "/api/visualizers";

export interface VisualizerCatalogItem {
  id: string;
  version: string;
  display_name: string;
  description: string;
  render_target: "native" | "iframe" | "artifact";
  native_renderer: string;
  origin: "core" | "bundled" | "user";
  installed: boolean;
  enabled: boolean;
  uninstallable: boolean;
  agentic: boolean;
}

async function json<T>(response: Response): Promise<T> {
  const payload = (await response.json().catch(() => ({}))) as Record<
    string,
    unknown
  >;
  if (!response.ok) {
    throw new Error(
      String(payload.detail ?? `Request failed (${response.status})`),
    );
  }
  return payload as T;
}

export async function listVisualizers(): Promise<VisualizerCatalogItem[]> {
  const result = await json<{ visualizers: VisualizerCatalogItem[] }>(
    await apiFetch(apiUrl(`${BASE}/list`), { cache: "no-store" }),
  );
  return result.visualizers;
}

// No lifecycle calls here on purpose: installing, enabling, disabling and
// uninstalling visualization types are all product decisions now. The catalog
// ships pre-provisioned, so the only thing this client does is read it. That
// also removes the zip-upload path, which used to let anyone hand the app an
// arbitrary iframe bundle (its own JavaScript included).
//
// The server keeps /bundled/{id}/install, /enable, /disable and DELETE for
// out-of-band provisioning, and refuses /import unless an operator sets
// DEEPTUTOR_ALLOW_VISUALIZER_IMPORT for one process.

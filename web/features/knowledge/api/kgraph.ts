import { apiFetch, apiUrl } from "@/lib/api";

export interface KGraphNode {
  id: string;
  name: string;
  subject: string;
  stage: string;
  grade: string;
  chapter?: string;
  exam_weight?: number;
}

export interface KGraphEdge {
  source: string;
  target: string;
  strength?: string;
}

export interface KGraphPayload {
  available: boolean;
  nodes: KGraphNode[];
  edges: KGraphEdge[];
  total: number;
  /** Number of curriculum nodes in the requested stage/subject scope. */
  stage_total?: number;
  /** Number of nodes in the whole local/synced graph across all stages. */
  library_total?: number;
  /** Number of scope nodes that participate in at least one prerequisite edge. */
  linked_total?: number;
  /** Prerequisite nodes pulled in from another stage as context. */
  context_total?: number;
  subjects: string[];
  stages: string[];
}

export async function getKnowledgeGraph(params: {
  stage?: string;
  subject?: string;
  withEdges?: boolean;
}): Promise<KGraphPayload> {
  const search = new URLSearchParams();
  if (params.stage) search.set("stage", params.stage);
  if (params.subject) search.set("subject", params.subject);
  search.set("with_edges", params.withEdges === false ? "false" : "true");
  const res = await apiFetch(apiUrl(`/api/kgraph?${search.toString()}`), {
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`Failed to load knowledge map (${res.status})`);
  return (await res.json()) as KGraphPayload;
}

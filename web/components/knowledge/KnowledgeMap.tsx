"use client";
/**
 * 学生壳「知识地图」：直接复用 knowledge/kgraph 的知识点与先修关系
 * （689 个节点 / 251 条边，随 k12 索引更新），不做文档实体抽取、不调用模型。
 *
 * 默认只看当前学段、并且只显示有先修关系的节点，避免 601 个孤立点
 * 铺成一团；按学科分色，点节点看详情/前后置知识点。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { BookOpen, Eye, EyeOff, Loader2, Maximize2, Search, Sparkles } from "lucide-react";
import type * as Cytoscape from "cytoscape";
import {
  getKnowledgeGraph,
  type KGraphNode,
  type KGraphPayload,
} from "@/features/knowledge/api/kgraph";
import { setPendingPromptPayload } from "@/lib/pending-prompt";
import { applySolveMode } from "@/lib/solve-modes";
import { useKnowledgeSyncVersion } from "@/hooks/useKnowledgeSyncVersion";

type Core = Cytoscape.Core;

const SUBJECTS = [
  { id: "", label: "全部" },
  { id: "math", label: "数学" },
  { id: "physics", label: "物理" },
  { id: "chemistry", label: "化学" },
  { id: "biology", label: "生物" },
  { id: "geography", label: "地理" },
  { id: "science", label: "科学" },
  { id: "chinese", label: "语文" },
  { id: "english", label: "英语" },
] as const;

const SUBJECT_COLORS: Record<string, string> = {
  math: "#3b82f6",
  physics: "#f59e0b",
  chemistry: "#10b981",
  biology: "#8b5cf6",
  geography: "#14b8a6", science: "#0284c7", chinese: "#be5252", english: "#7c3aed",
};

const SUBJECT_LABELS: Record<string, string> = {
  math: "数学",
  physics: "物理",
  chemistry: "化学",
  biology: "生物",
  geography: "地理", science: "科学", chinese: "语文", english: "英语",
};

type HullPoint = { x: number; y: number; radius?: number };

/**
 * 参考 WeKnora 的 graphClusterOutline：把每个节点圆盘外扩后采样，
 * 求凸包，再用限幅三次贝塞尔画成圆润的闭合轮廓。
 * 这里输入已经是屏幕坐标，所以 gutter 直接按像素给。
 */
function clusterOutline(points: HullPoint[], padding = 18): string {
  if (points.length < 2) return "";
  // 大图簇内节点较多时降低采样密度，避免每次重绘构造数万个凸包采样点。
  const samples = points.length > 80 ? 8 : 20;
  const expanded = points
    .flatMap((point) => {
      const radius = Math.max(0, point.radius ?? 0) + padding;
      return Array.from({ length: samples }, (_, index) => {
        const angle = (index * 2 * Math.PI) / samples;
        return {
          x: point.x + Math.cos(angle) * radius,
          y: point.y + Math.sin(angle) * radius,
        };
      });
    })
    .sort((a, b) => a.x - b.x || a.y - b.y);

  const unique = expanded.filter(
    (point, index) =>
      !index ||
      point.x !== expanded[index - 1]!.x ||
      point.y !== expanded[index - 1]!.y,
  );
  const cross = (origin: HullPoint, a: HullPoint, b: HullPoint) =>
    (a.x - origin.x) * (b.y - origin.y) -
    (a.y - origin.y) * (b.x - origin.x);
  const half = (list: HullPoint[]) => {
    const hull: HullPoint[] = [];
    for (const point of list) {
      while (
        hull.length > 1 &&
        cross(hull[hull.length - 2]!, hull[hull.length - 1]!, point) <= 0
      ) {
        hull.pop();
      }
      hull.push(point);
    }
    hull.pop();
    return hull;
  };
  const hull = [...half(unique), ...half([...unique].reverse())];
  if (hull.length < 3) return "";

  const at = (index: number) => hull[(index + hull.length) % hull.length]!;
  const fmt = (point: HullPoint) =>
    `${Math.round(point.x * 10) / 10},${Math.round(point.y * 10) / 10}`;
  const tangent = (from: HullPoint, to: HullPoint, length: number) => {
    const dx = to.x - from.x;
    const dy = to.y - from.y;
    const norm = Math.hypot(dx, dy) || 1;
    return { x: (dx / norm) * length, y: (dy / norm) * length };
  };

  const path = [`M${fmt(hull[0]!)}`];
  hull.forEach((point, index) => {
    const next = at(index + 1);
    const reach = Math.hypot(next.x - point.x, next.y - point.y) * 0.36;
    const out = tangent(at(index - 1), next, reach);
    const into = tangent(point, at(index + 2), reach);
    path.push(
      `C${fmt({ x: point.x + out.x, y: point.y + out.y })} ${fmt({
        x: next.x - into.x,
        y: next.y - into.y,
      })} ${fmt(next)}`,
    );
  });
  return `${path.join(" ")} Z`;
}

export default function KnowledgeMap({
  stage,
  focusId,
}: {
  stage: string;
  focusId?: string;
}) {
  const router = useRouter();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const hullSvgRef = useRef<SVGSVGElement | null>(null);
  const cyRef = useRef<Core | null>(null);
  const showArrowsRef = useRef(false);
  const pendingFocusRef = useRef<string | null>(null);
  const lastFocusAppliedRef = useRef<string | null>(null);
  const focusSyncedRef = useRef<string | null>(null);
  const [data, setData] = useState<KGraphPayload | null>(null);
  // 学科过滤改为图例里的多选：默认五科全开，点图例项取消/恢复。
  const [visibleSubjects, setVisibleSubjects] = useState<Set<string>>(
    () => new Set(SUBJECTS.filter((item) => item.id).map((item) => item.id)),
  );
  // 默认只看有先修关系的精简子图：全量 2000+ 孤立知识点同屏渲染会拖慢加载/拖动/点选。
  // 取消勾选可查看全部知识点。
  const [showLinkedOnly, setShowLinkedOnly] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [showArrows, setShowArrows] = useState(false);
  const syncVersion = useKnowledgeSyncVersion();
  const syncVersionSeenRef = useRef("");

  // 云端知识点/知识卡更新并同步到本地快照后，静默刷新图谱数据，
  // 不重置当前选中的知识点、搜索词和缩放状态。
  useEffect(() => {
    if (!syncVersion) return;
    if (!syncVersionSeenRef.current) {
      syncVersionSeenRef.current = syncVersion;
      return;
    }
    if (syncVersion === syncVersionSeenRef.current) return;
    syncVersionSeenRef.current = syncVersion;
    if (!stage) return;
    void getKnowledgeGraph({ stage, subject: "", withEdges: false })
      .then((payload) => {
        if (payload.available) {
          setData(payload);
          setError("");
        }
      })
      .catch(() => {
        /* 保底保留当前图谱，不打断阅读 */
      });
  }, [syncVersion, stage]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setSelectedId(null);
    setQuery("");
    focusSyncedRef.current = null;
    pendingFocusRef.current = null;
    lastFocusAppliedRef.current = null;
    if (!stage) {
      setData(null);
      setError("");
      setLoading(false);
      return;
    }
    // 后端会把当前学段节点的跨学段先修节点一并作为上下文返回，
    // 否则高中节点依赖初中先修的关系会在筛选时被静默丢掉。
    void getKnowledgeGraph({ stage, subject: "", withEdges: false })
      .then((payload) => {
        if (cancelled) return;
        if (!payload.available) {
          setData(null);
          setError("知识地图数据暂不可用，请稍后重试。");
          return;
        }
        setData(payload);
        setError("");
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setData(null);
          setError(err instanceof Error ? err.message : "知识地图加载失败");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [stage]);

  const linkedIds = useMemo(() => {
    const ids = new Set<string>();
    for (const edge of data?.edges ?? []) {
      ids.add(edge.source);
      ids.add(edge.target);
    }
    return ids;
  }, [data]);

  // 图例多选 + “只看有先修关系”的可见子图：节点按学科过滤，边只保留两端都可见的。
  const filteredData = useMemo(() => {
    if (!data) return null;
    const subjectNodes = data.nodes.filter((node) => visibleSubjects.has(node.subject));
    const nodes = showLinkedOnly
      ? subjectNodes.filter((node) => linkedIds.has(node.id))
      : subjectNodes;
    const ids = new Set(nodes.map((node) => node.id));
    const edges = data.edges.filter(
      (edge) => ids.has(edge.source) && ids.has(edge.target),
    );
    return { ...data, nodes, edges };
  }, [data, visibleSubjects, showLinkedOnly, linkedIds]);

  // 从摘要跳过来时，目标知识点可能因为没有先修关系/学科过滤被隐藏；
  // 每个 focusId 只自动放开一次，之后不再干扰用户手动切换学科。
  useEffect(() => {
    if (!focusId || !data || loading) return;
    const syncKey = `${stage}:${focusId}`;
    if (focusSyncedRef.current === syncKey) return;
    const target = data.nodes.find((node) => node.id === focusId);
    if (!target) {
      focusSyncedRef.current = syncKey;
      return;
    }
    focusSyncedRef.current = syncKey;
    if (!visibleSubjects.has(target.subject)) {
      setVisibleSubjects(
        new Set(SUBJECTS.filter((item) => item.id).map((item) => item.id)),
      );
    }
    if (!linkedIds.has(target.id)) {
      setShowLinkedOnly(false);
    }
  }, [data, focusId, loading, stage, visibleSubjects, linkedIds]);

  useEffect(() => {
    if (!filteredData || !containerRef.current || filteredData.nodes.length === 0) return;
    let cy: Core | null = null;
    let cancelled = false;
    let hullRaf = 0;
    let hullTimer = 0;

    // 2026-12-14：参考知识图谱的簇状视图——按“学科·年级”聚成团，
    // 章节留在右侧详情里。53 个章节各自成团会碎成小方块，学科·年级
    // 的团块更大、更接近参考图的整体观感。
    const clusterIdFor = (node: KGraphNode) =>
      `cluster:${node.subject}:${node.grade || "na"}`;
    const clusters = new Map<string, { id: string; label: string; color: string }>();
    for (const node of filteredData.nodes) {
      const id = clusterIdFor(node);
      if (clusters.has(id)) continue;
      clusters.set(id, {
        id,
        label: `${SUBJECT_LABELS[node.subject] || node.subject}${
          node.grade ? ` · ${node.grade}` : ""
        }`,
        color: SUBJECT_COLORS[node.subject] || "#64748b",
      });
    }

    void Promise.all([import("cytoscape"), import("cytoscape-fcose")]).then(
      ([{ default: cytoscape }, fcoseModule]) => {
        if (cancelled || !containerRef.current) return;
        const fcose =
          (fcoseModule as { default?: unknown }).default ?? fcoseModule;
        (cytoscape as unknown as { use: (ext: unknown) => void }).use(fcose);
        // 同步完整目录后单学段可能有上千个知识点，fcose 迭代会卡死；
        // 大图改用确定性的簇内网格 + 簇间网格布局，小图保留 fcose 有机布局。
        const largeGraph = filteredData.nodes.length > 600;
        const enableHoverDim = filteredData.nodes.length <= 400;
        const presetPositions = new Map<string, { x: number; y: number }>();
        if (largeGraph) {
          const groups = new Map<string, KGraphNode[]>();
          for (const node of filteredData.nodes) {
            const id = clusterIdFor(node);
            const list = groups.get(id);
            if (list) list.push(node);
            else groups.set(id, [node]);
          }
          const spacing = 58;
          const clusterGap = 90;
          const maxRowWidth = 3200;
          let cursorX = 0;
          let cursorY = 0;
          let rowHeight = 0;
          for (const [clusterId, members] of groups.entries()) {
            const cols = Math.max(1, Math.ceil(Math.sqrt(members.length)));
            const rows = Math.ceil(members.length / cols);
            const boxW = cols * spacing;
            const boxH = rows * spacing;
            if (cursorX > 0 && cursorX + boxW > maxRowWidth) {
              cursorX = 0;
              cursorY += rowHeight + clusterGap;
              rowHeight = 0;
            }
            members.forEach((member, index) => {
              const col = index % cols;
              const row = Math.floor(index / cols);
              presetPositions.set(member.id, {
                x: cursorX + col * spacing + spacing / 2,
                y: cursorY + row * spacing + spacing / 2,
              });
            });
            presetPositions.set(clusterId, {
              x: cursorX + boxW / 2,
              y: cursorY + boxH / 2,
            });
            cursorX += boxW + clusterGap;
            rowHeight = Math.max(rowHeight, boxH);
          }
        }
        cy = cytoscape({
        container: containerRef.current,
        elements: [
          ...Array.from(clusters.values()).map((cluster) => ({
            data: {
              id: cluster.id,
              label: cluster.label,
              color: cluster.color,
            },
            ...(presetPositions.has(cluster.id)
              ? { position: presetPositions.get(cluster.id) }
              : {}),
            classes: "cluster",
          })),
          ...filteredData.nodes.map((node) => {
            const parent = clusterIdFor(node);
            const isContext = Boolean(stage && node.stage && node.stage !== stage);
            return {
              data: {
                id: node.id,
                label: node.name,
                color: SUBJECT_COLORS[node.subject] || "#64748b",
                weight: node.exam_weight ?? 1,
                ...(parent ? { parent } : {}),
              },
              ...(presetPositions.has(node.id)
                ? { position: presetPositions.get(node.id) }
                : {}),
              classes: [
                (node.exam_weight ?? 1) >= 3 ? "hub" : "",
                isContext ? "context" : "",
              ]
                .filter(Boolean)
                .join(" "),
            };
          }),
          ...filteredData.edges.map((edge) => ({
            data: {
              id: `${edge.source}->${edge.target}`,
              source: edge.source,
              target: edge.target,
            },
          })),
        ],
        style: [
          {
            // 叶子节点：父节点（章节簇）由下面的 node.cluster 接管，
            // 否则 mapData(weight) 会在没有 weight 的簇上告警并覆盖自动尺寸。
            selector: "node:childless",
            style: {
              "background-color": "data(color)",
              label: "data(label)",
              color: "#475569",
              "font-size": "mapData(weight, 1, 3, 9, 12.5)",
              "font-weight": 500,
              "text-valign": "bottom",
              "text-margin-y": 5,
              "text-wrap": "wrap",
              "text-max-width": "96",
              "min-zoomed-font-size": 5,
              width: "mapData(weight, 1, 3, 12, 30)",
              height: "mapData(weight, 1, 3, 12, 30)",
              "border-width": 1.5,
              "border-color": "#ffffff",
              "overlay-opacity": 0,
            },
          },
          {
            selector: "node.hub",
            style: {
              "border-width": 2,
              "font-weight": 700,
            },
          },
          {
            // 当前学段之外的先修节点：虚线边框 + 略淡，提示是跨学段前置。
            selector: "node.context",
            style: {
              "border-style": "dashed",
              "border-color": "#64748b",
              "border-width": 2,
              opacity: 0.9,
            },
          },
          {
            selector: "node:selected",
            style: {
              "border-width": 3,
              "border-color": "#0f172a",
            },
          },
          {
            selector: "node.dimmed",
            style: {
              opacity: 0.12,
              "text-opacity": 0.1,
            },
          },
          {
            // 簇本体交给下面的 SVG 有机轮廓；Cytoscape 父节点只负责
            // 参与 fcose 布局，视觉上完全透明（标题也由 SVG 画）。
            selector: "node.cluster",
            style: {
              "background-opacity": 0,
              "border-width": 0,
              shape: "round-rectangle",
              label: "",
              padding: "18px",
              "overlay-opacity": 0,
            },
          },
          {
            selector: "edge",
            style: {
              width: 0.8,
              "line-color": "#cbd5e1",
              "target-arrow-color": "#cbd5e1",
              "target-arrow-shape": "none",
              "curve-style": "bezier",
              "arrow-scale": 0.7,
              opacity: 0.55,
            },
          },
          {
            selector: "edge.dimmed",
            style: { opacity: 0.06 },
          },
        ],
        layout: (largeGraph
          ? {
              name: "preset",
              fit: false,
              padding: 40,
            }
          : {
              // fcose 对 compound（章节簇）支持更好：簇内聚、簇间留白。
              name: "fcose",
              quality: "default",
              randomize: true,
              fit: false,
              padding: 40,
              nodeRepulsion: 14000,
              idealEdgeLength: 80,
              edgeElasticity: 0.45,
              nestingFactor: 1.1,
              gravity: 0.2,
              nodeSeparation: 50,
              numIter: 1500,
              tile: false,
            }) as unknown as Cytoscape.LayoutOptions,
        wheelSensitivity: 0.2,
        ...(largeGraph
          ? {
              // 大图缩放/拖动期间用视口纹理缓存并隐藏边，交互后恢复清晰渲染。
              textureOnViewport: true,
              hideEdgesOnViewport: true,
              pixelRatio: 1,
              autoungrabify: true,
            }
          : {}),
      });
      const graph = cy;
      graph.on("tap", "node", (event) => {
        // 章节簇只做背景，不进入知识点详情。
        if (event.target.isParent()) return;
        setSelectedId(String(event.target.id()));
      });
      graph.on("tap", (event) => {
        if (event.target === graph) setSelectedId(null);
      });
      // 悬停聚焦：其余节点/边淡化，保留当前节点与一跳邻居。
      // 大图每次 mouseover 全量改 2000+ 元素 class 会明显卡顿，仅在精简图启用。
      if (enableHoverDim) {
        graph.on("mouseover", "node", (event) => {
          const node = event.target;
          if (node.isParent()) return;
          const keep = node.closedNeighborhood();
          graph.elements().not(":parent").addClass("dimmed");
          keep.removeClass("dimmed");
        });
        graph.on("mouseout", "node", (event) => {
          if (event.target.isParent()) return;
          graph.elements().removeClass("dimmed");
        });
      }

      // 有机簇轮廓：把每个父节点下的子节点圆盘外扩后做凸包，
      // 画在 Cytoscape 画布下方的 SVG 层里。视图变化时按帧重绘。
      const SVG_NS = "http://www.w3.org/2000/svg";
      const svg = hullSvgRef.current;
      const drawHulls = () => {
        if (!svg) return;
        const width = Math.max(1, svg.clientWidth);
        const height = Math.max(1, svg.clientHeight);
        svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
        while (svg.firstChild) svg.removeChild(svg.firstChild);

        const labelRows: Array<{
          label: string;
          color: string;
          top: number;
          left: number;
          right: number;
          count: number;
        }> = [];
        graph.nodes(":parent").forEach((parent) => {
          const children = parent.children();
          if (children.length === 0) return;
          const points: HullPoint[] = [];
          children.forEach((child) => {
            const position = child.renderedPosition();
            points.push({
              x: position.x,
              y: position.y,
              radius: child.renderedOuterWidth() / 2,
            });
          });
          const outline = clusterOutline(points, 18);
          if (!outline) return;
          const color = String(parent.data("color") || "#64748b");
          const path = document.createElementNS(SVG_NS, "path");
          path.setAttribute("d", outline);
          path.setAttribute("fill", color);
          path.setAttribute("fill-opacity", "0.06");
          path.setAttribute("stroke", color);
          path.setAttribute("stroke-opacity", "0.22");
          path.setAttribute("stroke-width", "1");
          svg.appendChild(path);

          const label = String(parent.data("label") || "");
          if (!label) return;
          labelRows.push({
            label,
            color,
            top: Math.min(
              ...points.map((point) => point.y - (point.radius ?? 0)),
            ),
            left: Math.min(
              ...points.map((point) => point.x - (point.radius ?? 0)),
            ),
            right: Math.max(
              ...points.map((point) => point.x + (point.radius ?? 0)),
            ),
            count: children.length,
          });
        });

        // 簇标题按节点数优先放置，跳过与已放置标题重叠的标签，
        // 避免缩小时多个“学科·年级”文字叠成一团。
        labelRows.sort((a, b) => b.count - a.count);
        const placedLabels: Array<{ x1: number; y1: number; x2: number; y2: number }> = [];
        for (const row of labelRows) {
          const x = (row.left + row.right) / 2;
          const y = row.top - 2;
          const width = Math.max(48, row.label.length * 13);
          const rect = {
            x1: x - width / 2 - 4,
            x2: x + width / 2 + 4,
            y1: y - 15,
            y2: y + 3,
          };
          const overlaps = placedLabels.some(
            (other) =>
              !(
                rect.x2 < other.x1 ||
                rect.x1 > other.x2 ||
                rect.y2 < other.y1 ||
                rect.y1 > other.y2
              ),
          );
          if (overlaps) continue;
          placedLabels.push(rect);
          const text = document.createElementNS(SVG_NS, "text");
          text.setAttribute("x", String(x));
          // 放在节点上沿之上：不与节点标签打架。
          text.setAttribute("y", String(y));
          text.setAttribute("text-anchor", "middle");
          text.setAttribute("font-size", "13");
          text.setAttribute("font-weight", "700");
          text.setAttribute("fill", row.color);
          text.setAttribute("fill-opacity", "0.9");
          text.setAttribute("paint-order", "stroke");
          text.setAttribute("stroke", "#fffdf7");
          text.setAttribute("stroke-width", "3");
          text.setAttribute("stroke-linejoin", "round");
          text.textContent = row.label;
          svg.appendChild(text);
        }
      };
      const scheduleHulls = () => {
        if (!svg) return;
        if (largeGraph) {
          // 大图拖动/缩放时先隐藏簇轮廓（屏幕坐标需重算），停稳后再重绘，
          // 避免每帧对 2000+ 节点做凸包与排序。
          svg.style.opacity = "0";
          window.clearTimeout(hullTimer);
          hullTimer = window.setTimeout(() => {
            hullTimer = 0;
            drawHulls();
            svg.style.opacity = "1";
          }, 140);
          return;
        }
        if (hullRaf) return;
        hullRaf = requestAnimationFrame(() => {
          hullRaf = 0;
          drawHulls();
        });
      };
      graph.on("viewport", scheduleHulls);
      graph.on("layoutstop", scheduleHulls);
      graph.on("drag free", "node", scheduleHulls);
      scheduleHulls();

      // fcose 的 fit 会在布局结束时把缩放重置；这里等 layoutstop 再取景，
      // 保证默认视图真的放大到可读字号（超出画布可拖动）。
      let framed = false;
      const frame = () => {
        if (framed) return;
        framed = true;
        // 优先处理搜索结果/跳转指定的一次性聚焦；初始 focusId 只应用一次，
        // 避免用户后续切换筛选时又被拉回旧节点。
        const pending = pendingFocusRef.current;
        const initialFocus =
          !pending && focusId && lastFocusAppliedRef.current !== focusId
            ? focusId
            : null;
        const requested = pending || initialFocus;
        if (requested) {
          const ele = graph.getElementById(requested);
          if (ele.length > 0) {
            if (pending) pendingFocusRef.current = null;
            if (initialFocus) lastFocusAppliedRef.current = initialFocus;
            graph.center(ele);
            graph.zoom(1.4);
            ele.select();
            setSelectedId(requested);
            return;
          }
          if (pending) pendingFocusRef.current = null;
        }
        graph.fit(undefined, 30);
        // 相对适屏再放大 15%：既不缩成小点，也不会只剩一个簇。
        graph.zoom(graph.zoom() * 1.15);
        graph.center();
        // 给簇标题留一点顶部余量，避免最上面一行的标题被视口裁掉。
        graph.panBy({ x: 0, y: 14 });
      };
      // 必须等布局结束再取景：布局前所有节点堆在原点，fit 会把缩放推到极大。
      graph.one("layoutstop", frame);
      cy.edges().style(
        "target-arrow-shape",
        showArrowsRef.current ? "triangle" : "none",
      );
      cyRef.current = cy;
    });

    return () => {
      cancelled = true;
      cancelAnimationFrame(hullRaf);
      window.clearTimeout(hullTimer);
      hullSvgRef.current?.replaceChildren();
      cy?.destroy();
      cyRef.current = null;
    };
  }, [filteredData, focusId, stage]);

  // 箭头开关不影响布局：只改边的样式，不重建图谱。
  useEffect(() => {
    showArrowsRef.current = showArrows;
    const cy = cyRef.current;
    if (!cy) return;
    cy.edges().style("target-arrow-shape", showArrows ? "triangle" : "none");
  }, [showArrows]);

  const nodeById = useMemo(
    () => new Map((filteredData?.nodes ?? []).map((node) => [node.id, node])),
    [filteredData],
  );

  const selectedNode = useMemo(
    () => (selectedId ? nodeById.get(selectedId) ?? null : null),
    [nodeById, selectedId],
  );

  type Relation = { node: KGraphNode; strength?: string };

  const relations = useMemo<{ parents: Relation[]; children: Relation[] }>(() => {
    if (!filteredData || !selectedNode) return { parents: [], children: [] };
    const resolve = (id: string, strength?: string): Relation | null => {
      const node = nodeById.get(id);
      return node ? { node, strength } : null;
    };
    const parents = filteredData.edges
      .filter((edge) => edge.target === selectedNode.id)
      .map((edge) => resolve(edge.source, edge.strength))
      .filter((row): row is Relation => Boolean(row));
    const children = filteredData.edges
      .filter((edge) => edge.source === selectedNode.id)
      .map((edge) => resolve(edge.target, edge.strength))
      .filter((row): row is Relation => Boolean(row));
    return { parents, children };
  }, [filteredData, selectedNode, nodeById]);

  const focusNode = useCallback(
    (node: KGraphNode) => {
      const cy = cyRef.current;
      setSelectedId(node.id);
      if (!cy) return;
      const ele = cy.getElementById(node.id);
      if (ele && ele.length > 0) {
        cy.animate(
          { center: { eles: ele }, zoom: 1.4 },
          { duration: 250 },
        );
        ele.select();
      }
    },
    [],
  );

  // 搜索覆盖整个当前学段（含被“只看有先修关系”隐藏的孤立知识点）。
  const searchMatches = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term || !data) return [];
    const rank = (node: KGraphNode) =>
      stage && node.stage && node.stage !== stage ? 1 : 0;
    return data.nodes
      .filter((node) => node.name.toLowerCase().includes(term))
      .sort(
        (a, b) =>
          rank(a) - rank(b) ||
          (b.exam_weight ?? 1) - (a.exam_weight ?? 1) ||
          a.name.localeCompare(b.name, "zh-CN"),
      )
      .slice(0, 8);
  }, [data, query, stage]);

  const focusFromSearch = useCallback(
    (node: KGraphNode) => {
      setQuery("");
      let rebuild = false;
      if (!visibleSubjects.has(node.subject)) {
        setVisibleSubjects(
          (prev) => new Set([...prev, node.subject]),
        );
        rebuild = true;
      }
      if (showLinkedOnly && !linkedIds.has(node.id)) {
        setShowLinkedOnly(false);
        rebuild = true;
      }
      setSelectedId(node.id);
      const cy = cyRef.current;
      if (!rebuild && cy) {
        const ele = cy.getElementById(node.id);
        if (ele && ele.length > 0) {
          cy.animate(
            { center: { eles: ele }, zoom: 1.4 },
            { duration: 250 },
          );
          ele.select();
          return;
        }
      }
      pendingFocusRef.current = node.id;
    },
    [linkedIds, showLinkedOnly, visibleSubjects],
  );

  const groupCount = useMemo(
    () =>
      new Set(
        (filteredData?.nodes ?? []).map(
          (node) => `${node.subject}:${node.grade || "na"}`,
        ),
      ).size,
    [filteredData],
  );

  const scopeTotal = useMemo(() => {
    if (!data) return 0;
    if (typeof data.stage_total === "number") return data.stage_total;
    return data.nodes.filter((node) => !stage || node.stage === stage).length;
  }, [data, stage]);

  const libraryTotal = useMemo(() => {
    if (!data) return 0;
    if (typeof data.library_total === "number") return data.library_total;
    return data.nodes.length;
  }, [data]);

  const shownScopeCount = useMemo(() => {
    if (!filteredData) return 0;
    return filteredData.nodes.filter(
      (node) => !stage || node.stage === stage,
    ).length;
  }, [filteredData, stage]);

  const shownContextCount = (filteredData?.nodes.length ?? 0) - shownScopeCount;
  const hasUnreviewedParents = relations.parents.some(
    (item) => !item.strength || item.strength === "unreviewed",
  );

  const fitGraph = useCallback(() => {
    cyRef.current?.fit(undefined, 40);
  }, []);

  const toggleSubject = useCallback((id: string) => {
    setVisibleSubjects((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
    setSelectedId(null);
  }, []);

  if (stage === "") {
    return (
      <div className="flex h-full items-center justify-center px-6 text-center text-[12.5px] text-[var(--muted-foreground)]">
        当前学习档案尚未设置学段，请在档案设置选择小学、初中或高中后查看知识地图。
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b border-[var(--border)] px-4 py-2.5">
        <label className="flex items-center gap-1.5 text-[11px] text-[var(--muted-foreground)]">
          <input
            type="checkbox"
            checked={showLinkedOnly}
            onChange={(event) => {
              setShowLinkedOnly(event.target.checked);
              setSelectedId(null);
            }}
          />
          只看有先修关系（推荐）
        </label>
        <div className="relative ml-auto">
          <div className="flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 py-1">
            <Search className="h-3.5 w-3.5 text-[var(--muted-foreground)]" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  const hit = searchMatches[0];
                  if (hit) focusFromSearch(hit);
                } else if (event.key === "Escape") {
                  setQuery("");
                }
              }}
              placeholder="搜索知识点…"
              aria-label="搜索知识点"
              className="w-[140px] bg-transparent text-[11.5px] outline-none"
            />
          </div>
          {query.trim() ? (
            <div className="absolute right-0 top-full z-30 mt-1 w-[280px] max-w-[calc(100vw-32px)] overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)] shadow-xl">
              {searchMatches.length === 0 ? (
                <p className="px-3 py-2.5 text-[11.5px] text-[var(--muted-foreground)]">
                  当前学段没有匹配的知识点。
                </p>
              ) : (
                searchMatches.map((node) => (
                  <button
                    key={node.id}
                    type="button"
                    onClick={() => focusFromSearch(node)}
                    className="flex w-full items-center gap-2 px-3 py-2 text-left transition-colors hover:bg-[var(--lt-surface-2,var(--card))]"
                  >
                    <span
                      className="inline-block h-2 w-2 flex-none rounded-full"
                      style={{
                        background: SUBJECT_COLORS[node.subject] || "#64748b",
                      }}
                    />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[11.5px] text-[var(--foreground)]">
                        {node.name}
                      </span>
                      <span className="block text-[10px] text-[var(--muted-foreground)]">
                        {SUBJECT_LABELS[node.subject] || node.subject}
                        {node.grade ? ` · ${node.grade}` : ""}
                        {stage && node.stage && node.stage !== stage
                          ? " · 跨学段前置"
                          : ""}
                      </span>
                    </span>
                  </button>
                ))
              )}
            </div>
          ) : null}
        </div>
      </div>

      <div className="flex min-h-0 flex-1">
        <div className="relative min-w-0 flex-1">
          {loading ? (
            <div className="flex h-full items-center justify-center gap-2 text-[12.5px] text-[var(--muted-foreground)]">
              <Loader2 className="h-4 w-4 animate-spin" /> 正在整理知识地图…
            </div>
          ) : error ? (
            <div className="flex h-full items-center justify-center text-[12.5px] text-red-600">
              {error}
            </div>
          ) : filteredData && filteredData.nodes.length > 0 ? (
            <>
              <svg
                ref={hullSvgRef}
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 z-0 h-full w-full"
              />
              <div ref={containerRef} className="relative z-10 h-full w-full" />
            </>
          ) : (
            <div className="flex h-full items-center justify-center text-[12.5px] text-[var(--muted-foreground)]">
              当前筛选条件下没有知识点。
            </div>
          )}

          <div className="pointer-events-none absolute bottom-3 left-3 text-[10.5px] text-[var(--muted-foreground)]">
            拖动空白处移动 · 滚轮缩放
          </div>

          {/* 图例卡：可点击的学科过滤 + 视图操作 + 全图概览（参考 WeKnora 的图例结构） */}
          <div className="absolute right-3 top-3 z-10 w-[228px] max-w-[calc(100%-24px)] rounded-xl border border-[var(--border)] bg-[var(--card)]/95 p-3 text-[11px] shadow-lg backdrop-blur">
            <div className="text-[10px] font-semibold tracking-[0.12em] text-[var(--muted-foreground)]">
              学科
            </div>
            <div className="mt-2 flex flex-col gap-2">
              {SUBJECTS.filter((item) => item.id).map((item) => {
                const on = visibleSubjects.has(item.id);
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => toggleSubject(item.id)}
                    aria-pressed={on}
                    className={`flex items-center gap-2 text-left transition-colors ${
                      on
                        ? "text-[var(--foreground)] hover:text-[var(--primary)]"
                        : "text-[var(--muted-foreground)] line-through opacity-50"
                    }`}
                  >
                    <span
                      className="inline-block h-2.5 w-2.5 flex-none rounded-full"
                      style={{ background: SUBJECT_COLORS[item.id] }}
                    />
                    {item.label}
                  </button>
                );
              })}
            </div>

            <div className="my-2.5 h-px bg-[var(--border)]" />

            <button
              type="button"
              onClick={fitGraph}
              className="flex w-full items-center gap-2 text-left text-[var(--muted-foreground)] transition-colors hover:text-[var(--primary)]"
            >
              <Maximize2 className="h-3.5 w-3.5" />
              适应屏幕
            </button>
            <button
              type="button"
              onClick={() => setShowArrows((value) => !value)}
              className="mt-2 flex w-full items-center gap-2 text-left text-[var(--muted-foreground)] transition-colors hover:text-[var(--primary)]"
            >
              {showArrows ? (
                <EyeOff className="h-3.5 w-3.5" />
              ) : (
                <Eye className="h-3.5 w-3.5" />
              )}
              {showArrows ? "隐藏箭头" : "显示箭头"}
            </button>

            <div className="my-2.5 h-px bg-[var(--border)]" />

            <div className="text-[10px] font-semibold tracking-[0.12em] text-[var(--muted-foreground)]">
              全图概览
            </div>
            <div className="mt-1 text-[13px] font-semibold text-[var(--foreground)]">
              本学段 {shownScopeCount} / {scopeTotal} 个知识点
            </div>
            <div className="mt-0.5 text-[10.5px] text-[var(--muted-foreground)]">
              全库共 {libraryTotal} 个知识点
            </div>
            {shownContextCount > 0 ? (
              <div className="mt-0.5 text-[10.5px] text-[var(--muted-foreground)]">
                另有 {shownContextCount} 个跨学段前置知识点
              </div>
            ) : null}
            <div className="mt-0.5 text-[10.5px] text-[var(--muted-foreground)]">
              {groupCount} 个分组 · {filteredData?.edges.length ?? 0} 条先修关系
            </div>
            {shownContextCount > 0 ? (
              <div className="mt-2 flex items-center gap-1.5 text-[10px] text-[var(--muted-foreground)]">
                <span className="inline-block h-2 w-2 flex-none rounded-full border border-dashed border-slate-500" />
                虚线圆点 = 跨学段前置
              </div>
            ) : null}
            <div className="mt-1.5 text-[10px] text-[var(--muted-foreground)]">
              节点越大，考点权重越高
            </div>
            <div className="mt-1.5 text-[10px] leading-relaxed text-[var(--muted-foreground)]">
              先修关系来自知识卡整理，供学习顺序参考；以教材与老师讲解为准。
            </div>
          </div>
        </div>

        {selectedNode ? (
          <aside className="flex w-[260px] shrink-0 flex-col overflow-y-auto border-l border-[var(--border)] bg-[var(--card)]/40 p-4">
            <div className="flex items-center gap-1.5 text-[10.5px] text-[var(--muted-foreground)]">
              <span
                className="inline-block h-2 w-2 rounded-full"
                style={{
                  background: SUBJECT_COLORS[selectedNode.subject] || "#64748b",
                }}
              />
              {SUBJECT_LABELS[selectedNode.subject] || selectedNode.subject}
              {selectedNode.grade ? ` · ${selectedNode.grade}` : ""}
              {stage && selectedNode.stage && selectedNode.stage !== stage
                ? " · 跨学段前置"
                : ""}
            </div>
            <h2 className="mt-1.5 font-serif text-[18px] font-semibold">
              {selectedNode.name}
            </h2>
            {selectedNode.chapter ? (
              <p className="mt-1 text-[11.5px] text-[var(--muted-foreground)]">
                {selectedNode.chapter}
              </p>
            ) : null}
            {selectedNode.exam_weight ? (
              <p className="mt-1 text-[11.5px] text-[var(--muted-foreground)]">
                考点权重：{selectedNode.exam_weight}
              </p>
            ) : null}

            {relations.parents.length > 0 ? (
              <div className="mt-4">
                <div className="flex items-center gap-1.5 text-[10.5px] font-medium text-[var(--muted-foreground)]">
                  先修知识点
                  {hasUnreviewedParents ? (
                    <span className="rounded-full bg-[var(--muted)] px-1.5 py-px text-[9.5px] font-normal">
                      参考
                    </span>
                  ) : null}
                </div>
                {hasUnreviewedParents ? (
                  <p className="mt-0.5 text-[9.5px] leading-snug text-[var(--muted-foreground)]">
                    来自知识卡整理，供学习顺序参考
                  </p>
                ) : null}
                <div className="mt-1 flex flex-col gap-1">
                  {relations.parents.map(({ node, strength }) => (
                    <button
                      key={node.id}
                      type="button"
                      onClick={() => focusNode(node)}
                      className="flex items-center gap-1.5 text-left text-[11.5px] text-[var(--primary)] hover:underline"
                      aria-label={`${node.name}（${
                        strength === "hard"
                          ? "硬性先修"
                          : strength === "soft"
                            ? "有帮助的先修"
                            : "参考先修关系"
                      }）`}
                    >
                      <span className="min-w-0 flex-1 truncate">{node.name}</span>
                      {stage && node.stage && node.stage !== stage ? (
                        <span className="flex-none rounded bg-[var(--muted)] px-1 py-px text-[9px] font-normal text-[var(--muted-foreground)]">
                          前置
                        </span>
                      ) : null}
                    </button>
                  ))}
                </div>
              </div>
            ) : null}

            {relations.children.length > 0 ? (
              <div className="mt-4">
                <div className="flex items-center gap-1.5 text-[10.5px] font-medium text-[var(--muted-foreground)]">
                  后续知识点
                </div>
                <div className="mt-1 flex flex-col gap-1">
                  {relations.children.map(({ node }) => (
                    <button
                      key={node.id}
                      type="button"
                      onClick={() => focusNode(node)}
                      className="truncate text-left text-[11.5px] text-[var(--primary)] hover:underline"
                    >
                      {node.name}
                    </button>
                  ))}
                </div>
              </div>
            ) : null}

            {relations.parents.length === 0 && relations.children.length === 0 ? (
              <p className="mt-4 text-[11px] leading-relaxed text-[var(--muted-foreground)]">
                这个知识点还没有整理出先修关系，仍可查看详情或直接问林老师。
              </p>
            ) : null}

            <div className="mt-auto flex flex-col gap-2">
              <Link
                href={`/tutor/kp/${encodeURIComponent(selectedNode.id)}`}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-[var(--primary)] px-3 py-1.5 text-[12px] font-medium text-[var(--primary)] transition-colors hover:bg-[var(--primary)]/10"
              >
                <BookOpen className="h-3.5 w-3.5" />
                查看知识点详情
              </Link>
              <button
                type="button"
                onClick={() => {
                  // 只跳 /tutor/chat 会把知识点丢掉，聊天框是空的；
                  // 带上上下文交给 pending prompt，由聊天页消费并自动发起提问。
                  const meta = [
                    SUBJECT_LABELS[selectedNode.subject],
                    selectedNode.grade,
                    selectedNode.chapter,
                  ]
                    .filter(Boolean)
                    .join(" · ");
                  const prompt = `我在知识地图里看到「${selectedNode.name}」${
                    meta ? `（${meta}）` : ""
                  }。请讲清它的核心概念、它和前后知识的联系，再给一个典型例题和易错点。`;
                  applySolveMode("deep_solve", prompt);
                  setPendingPromptPayload({
                    text: prompt,
                    capability: "deep_solve",
                    tools: [],
                  });
                  router.push("/tutor/chat");
                }}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-[12px] font-medium text-[var(--primary-foreground)]"
              >
                <Sparkles className="h-3.5 w-3.5" />
                去问林老师
              </button>
            </div>
          </aside>
        ) : null}
      </div>
    </div>
  );
}

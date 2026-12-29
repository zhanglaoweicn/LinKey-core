/**
 * Spec-mode figures that need block-local coordinates (2026-12-11).
 *
 * kit.tsx draws three of the subject figures across the whole page: `Labeled`
 * anchors its body in page pixels, `Timeline` parks its axis at y=560 and
 * `ChinaMap` at x=880. That is right for the TSX authoring mode, where the model
 * places everything by hand, and wrong for the spec mode, where the renderer
 * stacks blocks vertically and owns every coordinate.
 *
 * So spec mode gets block-local versions of those three: the same drawing, laid
 * out in a fixed design space and scaled into the block's box, exactly the way
 * Geometry and Optics already work. Pedigree / Particle / Tree / Venn already
 * take an (x, y, w, h) box, so they are used from kit directly.
 *
 * Every figure here understands the same two Python-supplied windows as the other
 * blocks: `drawWindow` (draw its parts one by one as the narration reaches them)
 * and `spotSpans` (which single element the current beat is pointing at).
 */
import React from "react";
import {useCurrentFrame} from "remotion";
import {
  CONCEPT,
  PLACES,
  T,
  appearAt,
  chinaOutline,
  drawTimes,
  isSpotted,
  spotAt,
  spotOpacity,
  useProgress,
  type ConceptTone,
} from "./kit";

/** A labelled structure point: position in design space, plus the text on its leader line. */
export type FigurePart = {
  at: [number, number];
  label: string;
  side?: "left" | "right";
  tone?: ConceptTone;
};

const LABEL_W = 176;
const LABEL_GAP = 26;
/** 底图在的时候标签离图近一点；字号不缩——画布有整个内容列宽，够站。 */
const BASE_LABEL_GAP = 18;

/**
 * Fit a picture of aspect `iw:ih` into `box`, centred, without cropping.
 *
 * The label anchors are fractions of the *picture*, so the picture's real rect
 * inside the box is what they have to be measured against. Assuming 16:9 when the
 * provider hands back a square is exactly how every pointer ends up half a
 * structure off, which is why the Python side passes the real pixel size through.
 */
function fitRect(box: {x: number; y: number; w: number; h: number}, iw?: number, ih?: number) {
  const aspect = iw && ih ? iw / ih : 16 / 9;
  const boxAspect = box.w / box.h;
  const w = aspect > boxAspect ? box.w : box.h * aspect;
  const h = aspect > boxAspect ? box.w / aspect : box.h;
  return {x: box.x + (box.w - w) / 2, y: box.y + (box.h - h) / 2, w, h};
}

const rel = (value: number, from: number, size: number) =>
  size <= 0 ? 0.5 : Math.min(1, Math.max(0, (value - from) / size));

/**
 * Structure diagram: one body (cell / organ / apparatus cross-section) with
 * leader lines pointing at the parts the narration is naming.
 *
 * Design space is 760 × 480 — the same box Geometry uses, so the two read as the
 * same class of figure on screen. `body` is the outline the learner should
 * recognise; `parts` are the labels. Drawing the outline first and the labels
 * after is the whole point: an unlabelled blob teaches nothing.
 *
 * With `src` the outline is replaced by a generated picture of the same thing and
 * the words stay vector. That split is the useful part: a generator draws a cell
 * far better than it draws the characters "细胞核", and vector text never shrinks
 * with the art. The pointers survive the swap because both sides were written by
 * one sentence — the 9-grid cell in `part.where` became a composition instruction
 * for the picture and an anchor for the leader line.
 */
export type BaseCrop = {x: number; y: number; w: number; h: number};

// Each item stays visible after its first mention. Untimed items keep their layout schedule.
function cueStart(spans: unknown, key: string, fallback?: number): number | undefined {
  if (!Array.isArray(spans)) return fallback;
  const cue = spans.find(s => Array.isArray(s) && s[2] === key && Number.isFinite(s[0]) && s[1] > s[0]);
  return cue ? cue[0] : fallback;
}

export const LabeledFigure: React.FC<{
  x: number;
  y: number;
  w: number;
  h: number;
  body: {x: number; y: number; w: number; h: number; shape?: "ellipse" | "rect"; tone?: ConceptTone};
  parts: FigurePart[];
  src?: string;
  iw?: number;
  ih?: number;
  /** 原题配图的裁剪框（归一化 0–1）。裁剪发生在渲染器：一个 viewBox，Python 不碰像素。 */
  crop?: BaseCrop;
  drawWindow?: unknown;
  spotSpans?: unknown;
  delay?: number;
  dur?: number;
}> = ({x, y, w, h, body, parts, src, iw, ih, crop, drawWindow, spotSpans, delay = 0, dur = 22}) => {
  const p = useProgress(delay, dur);
  const frame = useCurrentFrame();
  // 画布不是 760：底图要大，标签要站得开，所以这块图独占整个内容列（1680）。
  // 但标注坐标仍是 0–760 的中央设计框（Python 只认这一个口径），viewBox 把
  // 原点左移半列，两侧的空白就成了标签的房间。
  const VW = 760;
  const VH = 480;
  const LEFT = (VW - w) / 2;
  const RIGHT = LEFT + w;
  const bodyColor = CONCEPT[body.tone ?? "motion"];
  const times = drawTimes(drawWindow, Math.max(parts.length, 1));
  const spot = spotAt(spotSpans, frame);
  const bodyLit = isSpotted(spot?.target, "body");
  const shape = body.shape === "rect" ? "rect" : "ellipse";
  const hasPicture = Boolean(src);
  // 裁剪后真正要装进框的是 crop 那一块：宽高比按裁剪区算，不是按整张照片算。
  const effW = crop && iw && ih ? crop.w * iw : iw;
  const effH = crop && iw && ih ? crop.h * ih : ih;
  // 底图按真实像素比例装进 body 框；标注点先按 body 求相对位置，再映射到
  // 装好之后的那块矩形上。没有底图时这块矩形就是 body，映射是恒等。
  // Reserve the label columns, then fit the actual crop to all remaining space.
  const available = Math.max(body.w, w - 2 * (LABEL_W + BASE_LABEL_GAP + 20));
  const imageBox = {x:(VW-available)/2, y:6, w:available, h:VH-12};
  const rect = hasPicture ? fitRect(imageBox, effW, effH) : body;
  const cropPx =
    crop && iw && ih
      ? {x: crop.x * iw, y: crop.y * ih, w: crop.w * iw, h: crop.h * ih}
      : undefined;
  const picture = (
          cropPx ? (
            // 裁剪版：嵌套 svg 用像素 viewBox 截出配图区域，再整体装进 rect。
            // meet 保持比例——切出来的区域可能不是 16:9，拉伸会教错形状。
            <svg
              x={rect.x}
              y={rect.y}
              width={rect.w}
              height={rect.h}
              viewBox={`${cropPx.x} ${cropPx.y} ${cropPx.w} ${cropPx.h}`}
              preserveAspectRatio="xMidYMid meet"
            >
              <image href={src} x={0} y={0} width={iw} height={ih} />
            </svg>
          ) : (
            <image
              href={src}
              x={rect.x}
              y={rect.y}
              width={rect.w}
              height={rect.h}
              preserveAspectRatio="xMidYMid meet"
            />
          )
  );
  const gap = hasPicture ? BASE_LABEL_GAP : LABEL_GAP;
  const fontSize = 24;
  const charW = 21;
  const bodyLeft = rect.x;
  const bodyRight = rect.x + rect.w;
  const centerX = rect.x + rect.w / 2;
  // 引线从点的位置拉到主体的外缘，文字放在外缘之外：按点坐标算会让标签压回
  // 主体上（实测"液泡"直接压在椭圆里）。哪一侧放得下就放哪一侧。
  const roomRight = RIGHT - 8 - (bodyRight + gap);
  const roomLeft = bodyLeft - 8 - gap - LEFT;
  return (
    <svg
      width={w}
      height={h}
      viewBox={`${LEFT} 0 ${w} ${VH}`}
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}
    >
      <g opacity={hasPicture ? 1 : spotOpacity(spot, bodyLit)}>
        {hasPicture ? (
          picture
        ) : shape === "rect" ? (
          <rect
            x={body.x}
            y={body.y}
            width={body.w}
            height={body.h}
            rx={28}
            fill={bodyColor}
            fillOpacity={0.08}
            stroke={bodyColor}
            strokeWidth={3}
          />
        ) : (
          <ellipse
            cx={body.x + body.w / 2}
            cy={body.y + body.h / 2}
            rx={body.w / 2}
            ry={body.h / 2}
            fill={bodyColor}
            fillOpacity={0.08}
            stroke={bodyColor}
            strokeWidth={3}
          />
        )}
      </g>
      {parts.map((part, index) => {
        const [ax, ay] = part.at;
        // 恒等模式下 rel() 也成立（body 就是 rect），所以只有一条映射路径。
        const px = rect.x + rel(ax, body.x, body.w) * rect.w;
        const py = rect.y + rel(ay, body.y, body.h) * rect.h;
        const at = cueStart(spotSpans, `part:${index}`, times?.[index]);
        const k = appearAt(frame, at);
        if (k <= 0) return null;
        const right = part.side ? part.side === "right" : px >= centerX;
        const color = CONCEPT[part.tone ?? "target"];
        const need = Math.min(part.label.length * charW, LABEL_W);
        // 模型说右边、但右边放不下 → 翻到左边；两边都放不下就退回它说的那侧。
        const side = right ? (roomRight >= need ? "right" : roomLeft > roomRight ? "left" : "right") : roomLeft >= need ? "left" : roomRight > roomLeft ? "right" : "left";
        const edge = side === "right" ? bodyRight + gap : bodyLeft - gap;
        const textX = side === "right" ? Math.min(edge + 8, RIGHT - 8) : Math.max(edge - 8, LEFT + 8);
        const lit = isSpotted(spot?.target, `part:${index}`);
        const hot = spot !== null && lit;
        // Reuse the same picture coordinates and leave both label columns clear.
        const zoom = hot && src && Math.max(roomLeft,roomRight)>LABEL_W+225;
        const zx = roomRight>=roomLeft?RIGHT-200:LEFT+16;
        return (
          <g key={`part-${index}`} opacity={k * spotOpacity(spot, lit)}>
            {zoom ? <g data-detail={index}>
              <rect x={zx-4} y={118} width={188} height={242} rx={12} fill={T.paper} stroke={color} strokeWidth={3}/>
              <svg x={zx} y={125} width={180} height={180} overflow="hidden"
                viewBox={`${px - 45} ${py - 45} 90 90`}>
                {picture}
                <circle cx={px} cy={py} r={14} stroke={color} strokeWidth={1.5} fill="none"/>
              </svg>
              <text x={zx+90} y={340} textAnchor="middle" fill={T.ink} fontSize={22}>局部 ×2</text>
            </g> : null}
            {hot ? <circle cx={px} cy={py} data-part-focus={index} r={16+5*(spot?.level ?? 0)} fill="none" stroke={color} strokeWidth={3}/> : null}
            {/* 点在照片上要留白圈，否则深色部位会把点吃掉。 */}
            {hasPicture ? <circle cx={px} cy={py} r={hot ? 11 : 9} fill={T.paper} opacity={0.85} /> : null}
            <circle cx={px} cy={py} r={hot ? 9 : 7} fill={color} />
            {hot&&<circle cx={px} cy={py} r={32-10*(spot?.level??0)} fill={color} opacity={0.13}/>}
            <polyline
              points={`${px},${py} ${edge},${py}`}
              fill="none"
              stroke={color}
              strokeWidth={hot?3.5:2}
              opacity={hot?1:0.55}
            />
            <text
              x={textX}
              y={py + 7}
              textAnchor={side === "right" ? "start" : "end"}
              fill={T.ink}
              style={{font:(hot?"700 ":"500 ")+fontSize+"px "+T.sans,fill:hot?color:T.ink}}
            >
              {part.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
};

export type TimelineEvent = {year: number; label: string; tone?: ConceptTone};
export type TimelineEra = {from: number; to: number; label: string};

/**
 * History timeline: one axis, dated events alternating above and below it.
 *
 * The alternation is not decoration — putting every label on the same side makes
 * neighbouring events collide as soon as two of them are close in time, which is
 * exactly the case a history lesson cares about (a war's outbreak and its end).
 */
export const TimelineFigure: React.FC<{
  x: number;
  y: number;
  w: number;
  h: number;
  start: number;
  end: number;
  events: TimelineEvent[];
  eras?: TimelineEra[];
  focus?: number;
  drawWindow?: unknown;
  spotSpans?: unknown;
  delay?: number;
  dur?: number;
}> = ({x, y, w, h, start, end, events, eras = [], focus, drawWindow, spotSpans, delay = 0, dur = 22}) => {
  const p = useProgress(delay, dur);
  const frame = useCurrentFrame();
  const VW = 760;
  const VH = 400;
  const left = 48;
  const right = VW - 48;
  const axisY = 236;
  const serial = (year: number) => year < 0 ? year + 1 : year;
  const yearLabel = (year: number) => year < 0 ? "前" + Math.abs(year) : String(year);
  const span = Math.max(serial(end) - serial(start), 1);
  const sx = (value: number) => left + ((serial(value) - serial(start)) / span) * (right - left);
  const rough = Math.max(1, span / 6);
  const unit = 10 ** Math.floor(Math.log10(rough));
  const step = ([1, 2, 5, 10].find(n => n * unit >= rough) ?? 10) * unit;
  const ticks: number[] = [];
  const first = Math.ceil(start / step);
  for (let i = 0; i < 9; i++) {
    const year = (first + i) * step;
    if (year > end) break;
    if (year !== 0) ticks.push(year);
  }
  const tickYears = new Set(ticks);
  const times = drawTimes(drawWindow, Math.max(events.length, 1));
  const spot = spotAt(spotSpans, frame);
  return (
    <svg
      width={w}
      height={h}
      viewBox={`0 0 ${VW} ${VH}`}
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}
    >
      {eras.map((era, index) => {
        const lit = isSpotted(spot?.target, `era:${index}`);
        const hot = spot !== null && lit;
        return (
          <g key={`era-${index}`} opacity={spotOpacity(spot, lit)}>
            <rect
              x={sx(era.from)}
              y={62}
              width={Math.max(sx(era.to) - sx(era.from), 2)}
              height={8}
              rx={4}
              fill={index % 2 ? T.muted : T.accent}
              opacity={0.35}
            />
            <text
              x={sx(era.from)}
              y={48}
              fill={hot ? T.accent : T.muted}
              style={{font: `500 23px ${T.sans}`}}
            >
              {era.label}
            </text>
          </g>
        );
      })}
      <line x1={left} y1={axisY} x2={left + p * (right - left)} y2={axisY} stroke={T.ink} strokeWidth={2.5} />
      {ticks.map((value) => (
        <g key={`tick-${value}`} opacity={sx(value) <= left + p * (right - left) ? 1 : 0}>
          <line x1={sx(value)} y1={axisY} x2={sx(value)} y2={axisY + 10} stroke={T.muted} strokeWidth={1.5} />
          <text
            x={sx(value)}
            y={axisY + 32}
            textAnchor="middle"
            fill={T.muted}
            style={{font: `400 18px ${T.mono}`}}
          >
            {yearLabel(value)}
          </text>
        </g>
      ))}
      {events.map((event, index) => {
        const at = cueStart(spotSpans, `event:${event.year}`, times?.[index]);
        const k = appearAt(frame, at);
        if (k <= 0) return null;
        const up = index % 2 === 0;
        const lift = up ? -(64 + (index % 4 === 0 ? 0 : 46)) : 62 + (index % 4 === 1 ? 0 : 42);
        const anchor = sx(event.year) > right - 52 ? "end" : sx(event.year) < left + 52 ? "start" : "middle";
        const lit = isSpotted(spot?.target, `event:${event.year}`);
        const spoken = !Array.isArray(drawWindow) && times && (index === times.length-1 || frame < times[index+1]);
        const hot = focus === event.year || (spot !== null && lit) || (!spot && focus == null && spoken);
        const col = hot ? T.accent : T.ink;
        return (
          <g key={`ev-${event.year}-${index}`} opacity={k * spotOpacity(spot, lit)}>
            <line
              x1={sx(event.year)}
              y1={axisY}
              x2={sx(event.year)}
              y2={axisY + lift * k}
              stroke={hot ? T.accent : T.muted}
              strokeWidth={1.5}
            />
            {hot && <circle cx={sx(event.year)} cy={axisY} r={14 + 5 * k} fill={T.accent} opacity={0.17} />}
            <circle cx={sx(event.year)} cy={axisY} r={hot ? 9 : 6} fill={hot ? T.accent : T.ink} />
            {tickYears.has(event.year) ? null : (
              <text
                x={sx(event.year)}
                y={axisY + lift - (up ? 30 : -24)}
                textAnchor={anchor}
                fill={T.muted}
                style={{font: `500 21px ${T.mono}`}}
              >
                {yearLabel(event.year)}
              </text>
            )}
            <text
              x={sx(event.year)}
              y={axisY + lift - (up ? 6 : -48)}
              textAnchor={anchor}
              fill={hot ? T.accent : col}
              style={{font: `500 25px ${T.sans}`}}
            >
              {event.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
};

export type MapPlace = {at: string | [number, number]; label?: string; tone?: ConceptTone};
export type MapRoute = {via: (string | [number, number])[]; label?: string};

const LON = [73, 135.5];
const LAT = [17.5, 54];
const LON_CORRECTION = Math.cos((36 * Math.PI) / 180);

/**
 * Geography / history map: the national outline plus named places and routes.
 *
 * Place names resolve against `PLACES` (roughly fifty cities, including the ones
 * a Chinese history course actually needs: 瑞金 / 井冈山 / 遵义 / 延安 / 西柏坡).
 * An unknown name is skipped rather than thrown on: the Python validator already
 * rejects it, and a render-time throw would cost the whole video.
 */
export const ChinaMapFigure: React.FC<{
  x: number;
  y: number;
  w: number;
  h: number;
  places?: MapPlace[];
  routes?: MapRoute[];
  drawWindow?: unknown;
  spotSpans?: unknown;
  delay?: number;
  dur?: number;
}> = ({x, y, w, h, places = [], routes = [], drawWindow, spotSpans, delay = 0, dur = 24}) => {
  const p = useProgress(delay, dur);
  const frame = useCurrentFrame();
  const VW = 760;
  const VH = 480;
  const pad = 12;
  const scale = Math.min(
    (VW - pad * 2) / ((LON[1] - LON[0]) * LON_CORRECTION),
    (VH - pad * 2) / (LAT[1] - LAT[0]),
  );
  const ox = (VW - (LON[1] - LON[0]) * LON_CORRECTION * scale) / 2;
  const oy = (VH - (LAT[1] - LAT[0]) * scale) / 2;
  const project = ([lon, lat]: [number, number]): [number, number] => [
    ox + (lon - LON[0]) * LON_CORRECTION * scale,
    oy + (LAT[1] - lat) * scale,
  ];
  const resolve = (where: string | [number, number]): [number, number] | null => {
    if (Array.isArray(where)) {
      const [lon, lat] = where;
      if (!Number.isFinite(lon) || !Number.isFinite(lat)) return null;
      return project([lon, lat]);
    }
    const found = PLACES[where];
    return found ? project(found) : null;
  };
  const routeTimes = drawTimes(drawWindow, Math.max(routes.length, 1));
  const spot = spotAt(spotSpans, frame);
  return (
    <svg
      width={w}
      height={h}
      viewBox={`0 0 ${VW} ${VH}`}
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}
    >
      <g>
        {(chinaOutline as number[][][]).map((ring, index) => (
          <polygon
            key={`ring-${index}`}
            points={ring
              .map((point) => resolve(point as [number, number]))
              .filter((point): point is [number, number] => point !== null)
              .map((point) => point.join(","))
              .join(" ")}
            fill={T.paper2}
            stroke={T.muted}
            strokeWidth={1.2}
            strokeLinejoin="round"
          />
        ))}
      </g>
      {routes.map((route, index) => {
        const points = route.via
          .map((where) => resolve(where))
          .filter((point): point is [number, number] => point !== null);
        if (points.length < 2 || points.length !== route.via.length) return null;
        const at = cueStart(spotSpans, `route:${index}`, routeTimes?.[index]);
        const progress = at == null ? 1 : Math.min(1, Math.max(0, (frame-at)/18));
        const k = appearAt(frame, at);
        if (k <= 0) return null;
        const lit = isSpotted(spot?.target, `route:${index}`);
        const hot = spot !== null && lit;
        return (
          <g key={`route-${index}`} opacity={k * spotOpacity(spot, lit)}>
            <polyline
              points={points.map((point) => point.join(",")).join(" ")}
              fill="none"
              stroke={hot ? T.accent : T.blue}
              strokeWidth={hot ? 4 : 2.6}
              data-route={index}
              pathLength={1}
              strokeDasharray={1}
              strokeDashoffset={1-progress}
              strokeLinejoin="round"
            />
            {route.label && progress >= 1 ? (
              // 挂在路线重心而不是终点：终点几乎总有地名标签，两个标签会叠在一起。
              <text
                x={points.reduce((sum, point) => sum + point[0], 0) / points.length}
                y={points.reduce((sum, point) => sum + point[1], 0) / points.length - 14}
                textAnchor="middle"
                fill={hot ? T.accent : T.blue}
                style={{font: `500 24px ${T.sans}`}}
              >
                {route.label}
              </text>
            ) : null}
          </g>
        );
      })}
      {places.map((place, index) => {
        const point = resolve(place.at);
        if (!point) return null;
        const lit = isSpotted(spot?.target, `place:${index}`);
        const hot = spot !== null && lit;
        const color = CONCEPT[place.tone ?? "accent"];
        return (
          <g key={`place-${index}`} opacity={spotOpacity(spot, lit)}>
            {hot && <circle data-place-focus={index} cx={point[0]} cy={point[1]} r={12+6*spot.level} stroke={color} strokeWidth={3} fill="none"/>}
            <circle cx={point[0]} cy={point[1]} r={hot ? 9 : 6} fill={color} />
            <text
              x={point[0] + 12}
              y={point[1] + 6}
              fill={hot ? T.accent : T.ink}
              style={{font: `500 24px ${T.sans}`}}
            >
              {place.label ?? String(place.at)}
            </text>
          </g>
        );
      })}
    </svg>
  );
};

export type TreeNode = {
  label: string;
  probability?: string;
  outcome?: string;
  children?: TreeNode[];
};

/**
 * Hierarchy: top-down boxes joined by elbow connectors.
 *
 * `kit.Tree` is a left-to-right probability tree that right-aligns each label to
 * the left of its node — fine for 红/白 on a maths branch diagram, unusable for
 * "who came yesterday" in an English syntax tree, where labels are longer than the
 * column pitch and overlap. This is the same data drawn top-down with boxes sized
 * to their text, which is what a clause tree and an institution hierarchy both want.
 */
export const TreeFigure: React.FC<{
  x: number;
  y: number;
  w: number;
  h: number;
  levels?: string[];
  branches: TreeNode[];
  drawWindow?: unknown;
  spotSpans?: unknown;
  delay?: number;
  dur?: number;
}> = ({x, y, w, h, levels = [], branches, drawWindow, spotSpans, delay = 0, dur = 22}) => {
  const p = useProgress(delay, dur);
  const frame = useCurrentFrame();
  const all: TreeNode[] = [];
  const walk = (node: TreeNode) => {
    all.push(node);
    for (const child of node.children ?? []) walk(child);
  };
  branches.forEach(walk);
  if (!all.length) return null;

  // Layout in the block's own pixel width (spec mode passes the full 1680 content
  // width). Leaf slots split the tree area evenly, parents sit over their children,
  // and long labels wrap inside their box instead of colliding with siblings.
  const gutter = levels.length ? 142 : 16;
  const padX = 14;
  const treeLeft = gutter + 10;
  const treeRight = Math.max(treeLeft + 240, w - padX);
  const leafXs: number[] = [];
  const leaves: TreeNode[] = [];
  const leafOf = new Map<TreeNode, number>();
  const collectLeaves = (node: TreeNode) => {
    if (!node.children?.length) {
      leafOf.set(node, leaves.length);
      leaves.push(node);
      return;
    }
    node.children.forEach(collectLeaves);
  };
  branches.forEach(collectLeaves);
  const slotW = Math.max(96, (treeRight - treeLeft) / Math.max(1, leaves.length));
  leaves.forEach((_, index) => leafXs.push(treeLeft + (index + 0.5) * slotW));

  type Placed = {node: TreeNode; x: number; line: number; level: number; lines: string[]; boxW: number; boxH: number};
  const placed = new Map<TreeNode, Placed>();
  const subtreeLeaves = new Map<TreeNode, number>();
  const measure = (node: TreeNode): number => {
    const own = node.children?.length ? node.children.reduce((sum, child) => sum + measure(child), 0) : 1;
    subtreeLeaves.set(node, own);
    return own;
  };
  branches.forEach(measure);

  const charUnits = (value: string) =>
    Array.from(value).reduce((sum, ch) => sum + (/[\u2E80-\u9FFF\uF900-\uFAFF\uFF00-\uFFEF]/.test(ch) ? 1 : 0.56), 0);
  const wrapLabel = (label: string, maxUnits: number): string[] => {
    const tokens = label.match(/[\u2E80-\u9FFF\uF900-\uFAFF\uFF00-\uFFEF]|[^\s\u2E80-\u9FFF\uF900-\uFAFF\uFF00-\uFFEF]+|\s+/g) || [label];
    const lines: string[] = [];
    let line = "";
    for (const token of tokens) {
      const next = line + token;
      if (line && charUnits(next) > maxUnits) {
        lines.push(line.trim());
        line = token.trim();
      } else {
        line = next;
      }
    }
    if (line.trim()) lines.push(line.trim());
    return lines.slice(0, 3);
  };

  const place = (node: TreeNode, level: number): number => {
    const leafIndex = leafOf.get(node);
    let cx: number;
    if (leafIndex !== undefined) {
      cx = leafXs[leafIndex];
    } else {
      const xs = (node.children ?? []).map((child) => place(child, level + 1));
      cx = xs.reduce((a, b) => a + b, 0) / Math.max(1, xs.length);
    }
    const leavesBelow = subtreeLeaves.get(node) ?? 1;
    const maxBoxW = Math.min(330, Math.max(132, leavesBelow * slotW - 16));
    const maxUnits = Math.max(4, (maxBoxW - 34) / 26);
    const lines = wrapLabel(node.label, maxUnits);
    const longest = Math.max(...lines.map(charUnits), 1);
    const boxW = Math.min(maxBoxW, Math.max(124, longest * 26 + 36));
    const boxH = lines.length > 1 ? lines.length * 32 + 20 : 52;
    placed.set(node, {node, x: cx, line: level, level, lines, boxW, boxH});
    return cx;
  };
  branches.forEach((branch) => place(branch, 0));

  const maxLevel = Math.max(...Array.from(placed.values()).map((item) => item.level));
  const levelHeights: number[] = [];
  for (let level = 0; level <= maxLevel; level++) {
    const items = Array.from(placed.values()).filter((item) => item.level === level);
    levelHeights[level] = Math.max(52, ...items.map((item) => item.boxH));
  }
  const gapY = 54;
  const levelTops: number[] = [];
  let cursorY = 12;
  for (let level = 0; level <= maxLevel; level++) {
    levelTops[level] = cursorY;
    cursorY += (levelHeights[level] ?? 52) + gapY;
  }
  const naturalH = cursorY - gapY + 22;
  const viewH = Math.max(naturalH, 120);

  const edges: Array<{from: TreeNode; to: TreeNode}> = [];
  const collectEdges = (node: TreeNode) => {
    for (const child of node.children ?? []) {
      edges.push({from: node, to: child});
      collectEdges(child);
    }
  };
  branches.forEach(collectEdges);
  const times = drawTimes(drawWindow, Math.max(all.length, 1));
  const at = new Map<TreeNode, number>();
  all.forEach((node, index) => at.set(node, cueStart(spotSpans, `node:${index}`, times?.[index]) ?? 0));
  // A child needs its full ancestry on screen, including in a bottom-up explanation.
  for (const {from, to} of [...edges].reverse()) {
    at.set(from, Math.min(at.get(from)!, at.get(to)!));
  }
  const spot = spotAt(spotSpans, frame);

  return (
    <svg
      width={w}
      height={h}
      viewBox={`0 0 ${w} ${viewH}`}
      preserveAspectRatio="xMidYMid meet"
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}
    >
      {levels.map((label, index) => {
        if (index > maxLevel) return null;
        const centerY = levelTops[index] + (levelHeights[index] ?? 52) / 2 + 8;
        return (
          <g key={`lv-${index}`}>
            <rect x={4} y={centerY - 18} width={3} height={22} rx={1.5} fill={T.accent} opacity={0.55} />
            <text x={gutter - 12} y={centerY} textAnchor="end" fill={T.muted}
              style={{font: `500 23px ${T.sans}`}}>{label}</text>
          </g>
        );
      })}
      {edges.map((edge, index) => {
        const a = placed.get(edge.from);
        const b = placed.get(edge.to);
        if (!a || !b) return null;
        const k = appearAt(frame, at.get(edge.to));
        if (k <= 0) return null;
        const ay = levelTops[a.level] + a.boxH;
        const by = levelTops[b.level];
        const midY = (ay + by) / 2;
        return (
          <polyline
            key={`edge-${index}`}
            points={`${a.x},${ay} ${a.x},${midY} ${b.x},${midY} ${b.x},${by}`}
            fill="none"
            stroke={T.muted}
            strokeWidth={1.8}
            opacity={k * 0.65}
          />
        );
      })}
      {all.map((node, index) => {
        const item = placed.get(node);
        if (!item) return null;
        const k = appearAt(frame, at.get(node));
        if (k <= 0) return null;
        const top = levelTops[item.level];
        const lit = isSpotted(spot?.target, `node:${index}`);
        const hot = spot !== null && lit;
        const textTop = top + (item.boxH - item.lines.length * 32) / 2 + 27;
        return (
          <g key={`node-${index}`} opacity={k * spotOpacity(spot, lit)}>
            <rect
              x={item.x - item.boxW / 2}
              y={top}
              width={item.boxW}
              height={item.boxH}
              rx={10}
              fill={hot ? T.accent : "#ffffff"}
              fillOpacity={hot ? 0.14 : 1}
              stroke={hot ? T.accent : T.rule}
              strokeWidth={hot ? 2.2 : 1.4}
            />
            {item.lines.map((line, lineIndex) => (
              <text key={`t-${lineIndex}`} x={item.x} y={textTop + lineIndex * 32} textAnchor="middle"
                fill={hot ? T.accent : T.ink} style={{font: `500 26px ${T.sans}`}}>{line}</text>
            ))}
            {node.probability ? (
              <text x={item.x + item.boxW / 2 - 6} y={top - 7} textAnchor="end" fill={T.accent}
                style={{font: `500 19px ${T.mono}`}}>{node.probability}</text>
            ) : null}
            {node.outcome ? (
              <text x={item.x + item.boxW / 2 - 8} y={top + item.boxH - 8} textAnchor="end" fill={T.accent}
                style={{font: `600 19px ${T.sans}`}}>{node.outcome}</text>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
};

/**
 * Two or three overlapping circles (概念交叉).
 *
 * `kit.Venn` centres every region label on a horizontal line through the circle
 * centres, which works for 甲/乙 but collides the moment a label is a phrase:
 * the three slots are ~84px apart and a six-character Chinese label is ~130px
 * wide. Here the exclusive labels sit in the upper halves and the intersection
 * label hangs below the circles on a leader line, so no two labels share a row.
 */
export const VennFigure: React.FC<{
  x: number;
  y: number;
  w: number;
  h: number;
  circles: string[];
  regions: Record<string, string>;
  delay?: number;
  dur?: number;
}> = ({x, y, w, h, circles, regions, delay = 0, dur = 20}) => {
  const p = useProgress(delay, dur);
  const VW = 760;
  const VH = 360;
  const n = Math.min(circles.length, 3);
  if (n < 2) return null;
  const R = n === 2 ? 132 : 108;
  const cx = VW / 2;
  const cy = n === 2 ? 150 : 168;
  const centers =
    n === 2
      ? [{x: cx - R * 0.62, y: cy}, {x: cx + R * 0.62, y: cy}]
      : [{x: cx, y: cy - R * 0.42}, {x: cx - R * 0.66, y: cy + R * 0.42}, {x: cx + R * 0.66, y: cy + R * 0.42}];
  const fills = ["rgba(176,80,30,0.10)", "rgba(47,93,138,0.10)", "rgba(61,107,79,0.10)"];
  const strokes = [T.accent, T.blue, T.green];

  return (
    <svg
      width={w}
      height={h}
      viewBox={`0 0 ${VW} ${VH}`}
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}
    >
      {centers.slice(0, n).map((center, index) => (
        <circle key={`c-${index}`} cx={center.x} cy={center.y} r={R}
          fill={fills[index]} stroke={strokes[index]} strokeWidth={2.4} />
      ))}
      {centers.slice(0, n).map((center, index) => {
        const dy = n === 2 ? (index === 0 ? -R - 16 : -R - 16) : index === 0 ? -R - 18 : R + 40;
        return (
          <text key={`n-${index}`} x={center.x} y={center.y + dy} textAnchor="middle"
            fill={T.ink} style={{font: `600 24px ${T.sans}`}}>{circles[index]}</text>
        );
      })}
      {n === 2 ? (
        <>
          {regions.a ? (
            <text x={centers[0].x - R * 0.24} y={centers[0].y + 6} textAnchor="middle"
              fill={T.soft} style={{font: `500 21px ${T.sans}`}}>{regions.a}</text>
          ) : null}
          {regions.b ? (
            <text x={centers[1].x + R * 0.24} y={centers[1].y + 6} textAnchor="middle"
              fill={T.soft} style={{font: `500 21px ${T.sans}`}}>{regions.b}</text>
          ) : null}
          {regions.ab ? (
            <>
              <line x1={cx} y1={cy + R * 0.12} x2={cx} y2={cy + R + 22}
                stroke={T.accent} strokeWidth={1.2} strokeDasharray="5 5" />
              <text x={cx} y={cy + R + 46} textAnchor="middle"
                fill={T.accent} style={{font: `600 23px ${T.sans}`}}>{regions.ab}</text>
            </>
          ) : null}
        </>
      ) : (
        <>
          {regions.a ? (
            <text x={centers[0].x} y={centers[0].y + 6} textAnchor="middle"
              fill={T.soft} style={{font: `500 18px ${T.sans}`}}>{regions.a}</text>
          ) : null}
          {regions.b ? (
            <text x={centers[1].x - R * 0.34} y={centers[1].y + 42} textAnchor="middle"
              fill={T.soft} style={{font: `500 18px ${T.sans}`}}>{regions.b}</text>
          ) : null}
          {regions.c ? (
            <text x={centers[2].x + R * 0.34} y={centers[2].y + 42} textAnchor="middle"
              fill={T.soft} style={{font: `500 18px ${T.sans}`}}>{regions.c}</text>
          ) : null}
          {regions.abc ? (
            <text x={cx} y={cy + 6} textAnchor="middle"
              fill={T.accent} style={{font: `600 18px ${T.sans}`}}>{regions.abc}</text>
          ) : null}
        </>
      )}
    </svg>
  );
};

/**
 * A generated picture inside the vertical stack.
 *
 * The block carries a `data:` URI, never a path: the player is one bundle served
 * from a temp directory, so a path would add a second failure mode (404 in
 * whichever host renders the lesson) and buy nothing. `illustrate.py` has already
 * dropped any block whose generation failed, so an empty `src` here means a
 * hand-written spec — draw nothing rather than a broken frame.
 *
 * White-background art is blended with `multiply` so it sits on the paper colour
 * instead of showing a bright rectangle inside the deck's cream page.
 */
export const IllustrationFigure: React.FC<{
  x: number;
  y: number;
  w: number;
  h: number;
  src: string;
  alt?: string;
  delay?: number;
}> = ({x, y, w, h, src, alt = "", delay = 0}) => {
  const p = useProgress(delay, 18);
  if (!src) return null;
  // 字幕带从 860 起（timeline.py 的 CAPTION_TOP）。一幕里如果还有别的块，
  // 预算给的行高放不下整张图：宁可把图裁短，也不能让图片压在字幕上——
  // 那会同时毁掉图和字幕。
  const box = Math.max(160, Math.min(h, 860 - y));
  return (
    <div
      style={{
        position: "absolute",
        left: x,
        top: y,
        width: w,
        height: box,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        opacity: p,
        overflow: "hidden",
      }}
    >
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={src}
        alt={alt}
        style={{
          maxWidth: "100%",
          maxHeight: "100%",
          objectFit: "contain",
          mixBlendMode: "multiply",
          borderRadius: 14,
        }}
      />
    </div>
  );
};

/** A sampled function / physics curve in block-local space (760 × 480). */
export type PlotFigureSeries = {label: string; points: [number, number][]; dashed?: boolean};

export const PlotFigure: React.FC<{
  x: number;
  y: number;
  w: number;
  h: number;
  equalScale?: boolean;
  xRange: [number, number];
  yRange: [number, number];
  series: PlotFigureSeries[];
  crossings?: [number, number][];
  xLabel?: string;
  yLabel?: string;
  title?: string;
  caption?: string;
  drawWindow?: unknown;
  spotSpans?: unknown;
  delay?: number;
}> = ({x, y, w, h, equalScale, xRange, yRange, series, crossings, xLabel, yLabel, title, caption, drawWindow, spotSpans, delay = 0}) => {
  const p = useProgress(delay, 20);
  const frame = useCurrentFrame();
  const spot = spotAt(spotSpans, frame);
  const VW = 1040, VH = 480;
  const left = 98, right = VW - 34;
  const hasLegend = series.length > 0;
  const top = title ? (hasLegend ? 104 : 74) : (hasLegend ? 78 : 40);
  const bottom = caption ? VH - 68 : VH - 52;
  let [x0, x1] = xRange;
  let [y0, y1] = yRange;
  if (equalScale) {
    const unit = Math.max((x1-x0)/(right-left), (y1-y0)/(bottom-top));
    const dx = (unit*(right-left)-(x1-x0))/2;
    const dy = (unit*(bottom-top)-(y1-y0))/2;
    x0 -= dx; x1 += dx; y0 -= dy; y1 += dy;
  }
  if (!(x1 > x0) || !(y1 > y0) || !series.length) return null;
  const sx = (v: number) => left + ((v - x0) / (x1 - x0)) * (right - left);
  const sy = (v: number) => bottom - ((v - y0) / (y1 - y0)) * (bottom - top);
  // 选择「好看」的刻度步长（1/2/2.5/5 × 10^n），避免 -1.6/-0.85/-0.1 这类读数困难的刻度。
  const niceTicks = (lo: number, hi: number): number[] => {
    const span = hi - lo;
    if (!(span > 0)) return [lo, hi];
    const raw = span / 4;
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const norm = raw / mag;
    const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10) * mag;
    const start = Math.ceil((lo - 1e-9) / step) * step;
    const out: number[] = [];
    for (let v = start; v <= hi + 1e-9 && out.length < 12; v += step) {
      out.push(Number(v.toFixed(10)));
    }
    return out.length >= 2 ? out : [lo, hi];
  };
  const yTicks = niceTicks(y0, y1);
  const xTicks = niceTicks(x0, x1);
  const fmt = (v: number) => (Math.abs(v) < 1e-9 ? "0" : Number(v.toFixed(2)).toString());
  // Catmull-Rom → 三次贝塞尔：采样点之间平滑过渡，避免 cos / 抛物线显得折线感重。
  const smoothPath = (points: [number, number][]): string => {
    if (!points.length) return "";
    const pts = points.map(([a, b]) => [sx(a), sy(b)] as [number, number]);
    let d = `M ${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[Math.max(0, i - 1)];
      const p1 = pts[i];
      const p2 = pts[i + 1];
      const p3 = pts[Math.min(pts.length - 1, i + 2)];
      // A sampled plateau must stay flat even when the next segment rises sharply.
      if (p1[1] === p2[1] && ((i > 0 && p0[1] === p1[1]) ||
          (i + 2 < pts.length && p3[1] === p2[1]))) {
        d += ` L ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
        continue;
      }
      const c1x = p1[0] + (p2[0] - p0[0]) / 6;
      const c1y = p1[1] + (p2[1] - p0[1]) / 6;
      const c2x = p2[0] - (p3[0] - p1[0]) / 6;
      const c2y = p2[1] - (p3[1] - p1[1]) / 6;
      d += ` C ${c1x.toFixed(1)} ${c1y.toFixed(1)}, ${c2x.toFixed(1)} ${c2y.toFixed(1)}, ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
    }
    return d;
  };
  const colors = [T.accent, T.blue, T.green, T.muted];
  const clipId = React.useId().replace(/:/g, "");
  // 曲线从左到右画出来；drawWindow 存在时跟着这一块的节拍走（前 80% 画完，留时间看图），否则整条淡入。
  let drawP = crossings?.length === 1 ? Math.max(0, Math.min(1, (frame - delay) / 26)) : 1;
  if (Array.isArray(drawWindow) && drawWindow.length >= 2) {
    const from = Number(drawWindow[0]);
    const to = Number(drawWindow[1]);
    if (Number.isFinite(from) && Number.isFinite(to) && to > from) {
      drawP = Math.max(0, Math.min(1, (frame - from) / ((to - from) * 0.8)));
    }
  }
  return (
    <svg width={w} height={h} viewBox={`0 0 ${VW} ${VH}`}
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}>
      <defs>
        <clipPath id={`plot-clip-${clipId}`}>
          <rect x={left} y={top} width={right - left} height={bottom - top} />
        </clipPath>
        <marker id={`plot-arrow-${clipId}`} viewBox="0 0 10 10" refX="8" refY="5"
          markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" fill={T.ink} />
        </marker>
      </defs>
      {title ? (
        <text x={36} y={38} fill={T.ink} style={{font: `600 30px ${T.sans}`}}>{title}</text>
      ) : null}
      {series.map((s, i) => {
        const color = colors[i % colors.length];
        const label = s.label.length > 22 ? `${s.label.slice(0, 21)}…` : s.label;
        const lx = 36 + i * 330;
        const selector = `curve:${i}`;
        const lit = !spot || spot.target === selector;
        return (
          <g key={`legend-${i}`} opacity={spotOpacity(spot, lit)}>
            <line x1={lx} x2={lx + 26} y1={title ? 66 : 30} y2={title ? 66 : 30}
              stroke={color} strokeWidth={4} strokeLinecap="round"
              strokeDasharray={s.dashed ? "8 6" : undefined} />
            <text x={lx + 34} y={(title ? 66 : 30) + 6} fill={T.soft}
              style={{font: `500 22px ${T.sans}`}}>{label}</text>
          </g>
        );
      })}
      {yTicks.map((v, i) => (
        <g key={`gy-${i}`}>
          <line x1={left} x2={right} y1={sy(v)} y2={sy(v)} stroke={T.rule} strokeWidth={1} />
          <text x={left - 12} y={sy(v) + 5} textAnchor="end" fill={T.muted}
            style={{font: `400 20px ${T.mono}`}}>{fmt(v)}</text>
        </g>
      ))}
      {xTicks.map((v, i) => (
        <g key={`gx-${i}`}>
          <line x1={sx(v)} x2={sx(v)} y1={top} y2={bottom} stroke={T.rule} strokeWidth={1} />
          <text x={sx(v)} y={bottom + 24} textAnchor="middle" fill={T.muted}
            style={{font: `400 20px ${T.mono}`}}>{fmt(v)}</text>
        </g>
      ))}
      {y0 < 0 && y1 > 0 ? <line x1={left} x2={right} y1={sy(0)} y2={sy(0)} stroke={T.ink} strokeWidth={2} opacity={0.75} /> : null}
      {x0 < 0 && x1 > 0 ? <line x1={sx(0)} x2={sx(0)} y1={top} y2={bottom} stroke={T.ink} strokeWidth={2} opacity={0.75} /> : null}
      <line x1={left} x2={right + 8} y1={bottom} y2={bottom} stroke={T.ink} strokeWidth={2.4}
        markerEnd={`url(#plot-arrow-${clipId})`} />
      <line x1={left} x2={left} y1={bottom} y2={top - 8} stroke={T.ink} strokeWidth={2.4}
        markerEnd={`url(#plot-arrow-${clipId})`} />
      {xLabel ? <text x={right + 6} y={bottom + 46} textAnchor="end" fill={T.soft}
        style={{font: `500 22px ${T.sans}`}}>{xLabel}</text> : null}
      {yLabel ? (
        <text x={22} y={(top + bottom) / 2} textAnchor="middle" fill={T.soft}
          transform={`rotate(-90 22 ${(top + bottom) / 2})`}
          style={{font: `500 22px ${T.sans}`}}>{yLabel}</text>
      ) : null}
      <g clipPath={`url(#plot-clip-${clipId})`}>
        {series.map((s, i) => {
          const path = smoothPath(s.points);
          const color = colors[i % colors.length];
          const last = s.points[s.points.length - 1];
          const visible = s.dashed ? 1 : drawP;
          const selector = `curve:${i}`;
          const lit = !spot || spot.target === selector;
          const hot = spot?.target === selector;
          return (
            <g key={`s-${i}`} opacity={spotOpacity(spot, lit)}>
              {s.points.length > 1 ? (
                <path d={path} fill="none" stroke={hot ? T.accent : color} strokeWidth={hot ? 6 : 4}
                  strokeLinejoin="round" strokeLinecap="round"
                  strokeDasharray={s.dashed ? "10 7" : "1"}
                  strokeDashoffset={s.dashed ? undefined : 1 - Math.min(1, Math.max(0, drawP))}
                  pathLength={s.dashed ? undefined : 1}
                  opacity={visible} />
              ) : null}
              {last && s.points.length === 1 ? (
                <circle cx={sx(last[0])} cy={sy(last[1])} r={6} fill={color} stroke="#fff" strokeWidth={2} />
              ) : null}
            </g>
          );
        })}
        {drawP >= 0.99 && crossings?.length === 1 && crossings.map(([a,b]) => {
          const cx = sx(a), cy = sy(b);
          const tx = cx > (left+right)/2 ? cx-14 : cx+14;
          const ty = cy < top+44 ? cy+36 : cy-18;
          const number = (v:number) => Number(v.toPrecision(5));
          const approx = number(a) !== a || number(b) !== b;
          return <g key="read-crossing">
            <path d={`M ${left} ${cy} H ${cx} V ${bottom}`} stroke={T.muted} strokeDasharray="6 5" strokeWidth={2} fill="none" />
            <circle cx={cx} cy={cy} r={16} fill={T.accent} opacity={0.14}/>
            <text x={tx} y={ty} textAnchor={tx < cx ? "end" : "start"} fill={T.ink}
              stroke="#fff" strokeWidth={6} paintOrder="stroke" style={{font: `600 24px ${T.mono}`}}>
              {approx ? "≈ " : ""}({number(a)}, {number(b)})
            </text>
          </g>;
        })}
        {drawP >= 0.99 && crossings?.length === 2 && (
          <circle cx={sx((crossings[0][0]+crossings[1][0])/2)}
            cy={sy((crossings[0][1]+crossings[1][1])/2)}
            r={8} fill="#007b68" stroke="#fff" strokeWidth={3} />
        )}
        {drawP >= 0.99 && crossings?.map(([px, py], idx) => (
          <circle key={idx} cx={sx(px)} cy={sy(py)} r={8}
            fill={T.accent} stroke="#fff" strokeWidth={3} />
        ))}
      </g>
      {caption && (crossings?.length !== 1 || drawP >= 0.99) ? (
        <text x={left} y={VH - 18} fill={T.soft} style={{font: `400 18px ${T.sans}`}}>{caption}</text>
      ) : null}
    </svg>
  );
};

/** Mechanics force diagram in block-local space: semantic directions, real magnitudes. */
export type ForceFigureArrow = {
  id: string;
  mag: number;
  dir?: string;
  deg?: number;
  origin?: "center" | "contact";
  style?: "solid" | "dashed";
  label?: string;
};

export const ForceFigure: React.FC<{
  x: number;
  y: number;
  w: number;
  h: number;
  surface?: {type?: string; angle?: number};
  body?: {shape?: string; label?: string};
  forces: ForceFigureArrow[];
  spokenStarts?: Record<string, number>;
  title?: string;
  caption?: string;
  spotSpans?: unknown;
  drawWindow?: unknown;
  delay?: number;
}> = ({x, y, w, h, surface, body, forces, spokenStarts, title, caption, spotSpans, drawWindow, delay = 0}) => {
  const p = useProgress(delay, 20);
  const frame = useCurrentFrame();
  const spot = spotAt(spotSpans, frame);
  const VW = 760, VH = 480;
  if (!forces.length) return null;
  // 逐步构建：面/物体 → 各力箭头（按 spec 顺序，也就是讲解顺序）。
  const stepTimes = drawTimes(drawWindow, 2 + forces.length);
  const appearOf = (index: number) =>
    drawWindow ? appearAt(frame, stepTimes?.[index]) : 1;
  const incline = surface?.type === "incline"
    ? Math.min(85, Math.max(5, Number(surface.angle ?? 30)))
    : null;
  const side = 54;
  const maxMag = Math.max(...forces.map((f) => (f.mag > 0 ? f.mag : 1)));
  const dirOf = (dir: string | undefined, deg?: number): [number, number] => {
    if (typeof deg === "number" && Number.isFinite(deg)) {
      const r = (deg * Math.PI) / 180;
      return [Math.cos(r), Math.sin(r)];
    }
    const t = ((incline ?? 0) * Math.PI) / 180;
    const d: [number, number] = [Math.cos(t), Math.sin(t)];
    switch (dir) {
      case "down": return [0, -1];
      case "up": return [0, 1];
      case "left": return [-1, 0];
      case "right":
      case "horizontal": return [1, 0];
      case "normal": return incline === null ? [0, 1] : [-d[1], d[0]];
      case "alongDown": return incline === null ? [1, 0] : [-d[0], -d[1]];
      case "alongUp": return incline === null ? [-1, 0] : d;
      default: return [0, -1];
    }
  };
  const t = ((incline ?? 0) * Math.PI) / 180;
  const normal: [number, number] = incline === null ? [0, 1] : [-Math.sin(t), Math.cos(t)];
  const center: [number, number] = incline === null ? [0, 0] : [normal[0] * side / 2, normal[1] * side / 2];
  const contact: [number, number] = incline === null ? [0, -side / 2] : [0, 0];
  const arrowLen = 140;
  const vecs = forces.map((f) => {
    const u = dirOf(f.dir, f.deg);
    const scale = Math.max(0.22, (f.mag > 0 ? f.mag : 1) / maxMag);
    return [u[0] * arrowLen * scale, u[1] * arrowLen * scale] as [number, number];
  });
  const add = (a: [number, number], b: [number, number]): [number, number] => [a[0] + b[0], a[1] + b[1]];
  const surfacePts: [number, number][] = [];
  if (incline !== null) {
    const d: [number, number] = [Math.cos(t), Math.sin(t)];
    const v: [number, number] = [-230 * d[0], -230 * d[1]];
    surfacePts.push(v, [v[0] + 460 * d[0], v[1] + 460 * d[1]], [v[0] + 460 * d[0], v[1]]);
  } else if (surface?.type === "horizontal") {
    surfacePts.push([-230, -side / 2], [230, -side / 2]);
  }
  const shape = body?.shape === "ball" ? "ball" : "block";
  const bodyPts: [number, number][] = shape === "ball"
    ? [[center[0] + side / 2, center[1] + side / 2], [center[0] - side / 2, center[1] - side / 2]]
    : [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([u, v]) =>
        add(center, [
          side / 2 * (u * Math.cos(t) - v * Math.sin(t)),
          side / 2 * (u * Math.sin(t) + v * Math.cos(t)),
        ]));
  const tips = forces.map((f, i) => add(f.origin === "contact" ? contact : center, vecs[i]));
  const all = [...surfacePts, ...bodyPts, ...tips, center];
  const minX = Math.min(...all.map((q) => q[0])), maxX = Math.max(...all.map((q) => q[0]));
  const minY = Math.min(...all.map((q) => q[1])), maxY = Math.max(...all.map((q) => q[1]));
  const top = title ? 56 : 24, bottom = caption ? VH - 54 : VH - 24;
  const padX = 54;
  const scale = Math.min((VW - padX * 2) / Math.max(1, maxX - minX), (bottom - top) / Math.max(1, maxY - minY));
  const cx = VW / 2 - ((minX + maxX) / 2) * scale;
  const cy = (top + bottom) / 2 + ((minY + maxY) / 2) * scale;
  const px = (q: [number, number]): [number, number] => [cx + q[0] * scale, cy - q[1] * scale];
  const arrow = (from: [number, number], to: [number, number], color: string, dash?: string, width = 3) => {
    const [x1, y1] = px(from), [x2, y2] = px(to);
    const a = Math.atan2(y2 - y1, x2 - x1);
    const head = 12, spread = 0.42;
    const hx = x2 - Math.cos(a) * head, hy = y2 - Math.sin(a) * head;
    const p1 = [hx + Math.cos(a + Math.PI / 2) * head * spread, hy + Math.sin(a + Math.PI / 2) * head * spread];
    const p2 = [hx + Math.cos(a - Math.PI / 2) * head * spread, hy + Math.sin(a - Math.PI / 2) * head * spread];
    return (
      <>
        <line x1={x1} y1={y1} x2={hx} y2={hy} stroke={color} strokeWidth={width}
          strokeDasharray={dash} strokeLinecap="round" />
        <polygon points={`${x2},${y2} ${p1[0]},${p1[1]} ${p2[0]},${p2[1]}`} fill={color} />
      </>
    );
  };
  const colors = [T.accent, T.blue, T.green, T.muted];
  return (
    <svg width={w} height={h} viewBox={`0 0 ${VW} ${VH}`}
      style={{position: "absolute", left: x, top: y, overflow: "visible", opacity: p}}>
      {title ? <text x={VW / 2} y={32} textAnchor="middle" fill={T.ink}
        style={{font: `600 24px ${T.sans}`}}>{title}</text> : null}
      {surfacePts.length >= 3 ? (
        <g opacity={appearOf(0) * spotOpacity(spot, isSpotted(spot?.target, "surface"))}>
          <line x1={px(surfacePts[0])[0]} y1={px(surfacePts[0])[1]}
            x2={px(surfacePts[1])[0]} y2={px(surfacePts[1])[1]}
            stroke={spot?.target === "surface" ? T.accent : T.soft} strokeWidth={spot?.target === "surface" ? 3.6 : 2.4} />
          <line x1={px(surfacePts[0])[0]} y1={px(surfacePts[0])[1]}
            x2={px(surfacePts[2])[0]} y2={px(surfacePts[2])[1]}
            stroke={spot?.target === "surface" ? T.accent : T.soft} strokeWidth={spot?.target === "surface" ? 3.6 : 2.4} />
          {incline !== null ? (
            <text x={px(surfacePts[0])[0] - 8} y={px(surfacePts[0])[1] + 5} textAnchor="end" fill={T.ink}
              style={{font: `500 18px ${T.mono}`}}>{incline}°</text>
          ) : null}
        </g>
      ) : surfacePts.length === 2 ? (
        <line x1={px(surfacePts[0])[0]} y1={px(surfacePts[0])[1]}
          x2={px(surfacePts[1])[0]} y2={px(surfacePts[1])[1]}
          stroke={spot?.target === "surface" ? T.accent : T.soft}
          strokeWidth={spot?.target === "surface" ? 3.6 : 2.4}
          opacity={appearOf(0) * spotOpacity(spot, isSpotted(spot?.target, "surface"))} />
      ) : null}
      <g opacity={appearOf(1) * spotOpacity(spot, isSpotted(spot?.target, "body"))}>
        {shape === "ball" ? (
          <circle cx={px(center)[0]} cy={px(center)[1]} r={(side / 2) * scale}
            fill={T.paper2} stroke={spot?.target === "body" ? T.accent : T.ink} strokeWidth={2.4} />
        ) : (
          <polygon points={bodyPts.map((q) => px(q).join(",")).join(" ")}
            fill={T.paper2} stroke={spot?.target === "body" ? T.accent : T.ink} strokeWidth={2.4} strokeLinejoin="round" />
        )}
        {body?.label ? (
          <text x={px(center)[0]} y={px(center)[1] + 6} textAnchor="middle" fill={T.ink}
            style={{font: `600 19px ${T.sans}`}}>{body.label}</text>
        ) : null}
      </g>
      {forces.map((f, i) => {
        const origin = f.origin === "contact" ? contact : center;
        const tip = tips[i];
        const color = colors[i % colors.length];
        const [lx, ly] = px(tip);
        const selector = `force:${f.id}`;
        const lit = isSpotted(spot?.target, selector);
        const hot = spot?.target === selector;
        return (
          <g key={`f-${f.id}`} data-force={selector} opacity={(spokenStarts ? appearAt(frame, spokenStarts[selector]) : appearOf(2 + i)) * spotOpacity(spot, lit)}>
            {arrow(origin, tip, hot ? T.accent : color, f.style === "dashed" ? "7 5" : undefined, hot ? 4.6 : 3)}
            <text x={lx + (vecs[i][0] >= 0 ? 10 : -10)} y={ly - 8}
              textAnchor={vecs[i][0] >= 0 ? "start" : "end"} fill={hot ? T.accent : color}
              style={{font: `600 19px ${T.sans}`}}>{f.label || f.id}</text>
          </g>
        );
      })}
      {caption ? <text x={VW / 2} y={VH - 18} textAnchor="middle" fill={T.soft}
        style={{font: `400 17px ${T.sans}`}}>{caption}</text> : null}
    </svg>
  );
};

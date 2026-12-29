"use client";
/**
 * 语音识别（STT）是否可用：全应用共享一次探测（2026-12-08）。
 *
 * 背景：`ChatComposer` 挂载后要读 `/api/settings/readiness` 判断麦克风
 * 入口要不要显示。这个值在一次会话里几乎不变，但原实现是「每个 composer
 * 各探一次」，有两个代价：
 *   1. 每次进对话、切会话都要打一次 readiness——那是扫全量设置项的接口，
 *      并不便宜，而结果只用得上 `catalog.stt` 一行；
 *   2. 结果回来前字段是 null，按钮先按「可用」渲染，慢的时候会「闪一下
 *      再消失」。
 *
 * 改成模块级共享：并发调用合并成一个请求，成功后缓存，之后挂载的 composer
 * 首帧就能同步拿到值——不闪，也不再多打接口。
 *
 * 失效：设置页读到新快照后直接回填（`applySttReadinessFromSnapshot`），
 * 所以「在设置里配好麦克风 → 回对话」立刻生效，且不产生额外请求。
 */

import { useEffect, useSyncExternalStore } from "react";

import {
  fetchSettingsReadiness,
  type SettingsReadinessSnapshot,
} from "@/lib/settings-readiness";

const STT_ROW_ID = "catalog.stt";

/**
 * 缓存有效期。
 *
 * 加这个是因为「缓存」会带来一个倒退：原来每次挂载都实时请求，学生在设置里
 * 配好语音后回到对话，麦克风立刻出现；改成永久缓存就可能一直读到旧值。
 * 一分钟足够挡住「切页面就重探」的浪费，又能让漏掉失效通知的改动自行恢复。
 */
const CACHE_TTL_MS = 60_000;

type Listener = () => void;

const listeners = new Set<Listener>();

/** null = 还没探到（此时按「可用」渲染，等结果落地）。 */
let snapshot: boolean | null = null;

/** 上面这个值是什么时候探到的；0 表示没探过。 */
let cachedAt = 0;

/** 正在进行的那次探测：并发调用共享同一个 promise。 */
let pending: Promise<boolean> | null = null;

function emit(): void {
  for (const listener of listeners) listener();
}

/**
 * 快照里没有这一行时按可用处理：宁可多给一个入口，也别把本来能用的
 * 麦克风藏掉（原来是同样的取舍）。
 */
function sttStateFromSnapshot(snap: SettingsReadinessSnapshot): boolean {
  const row = snap.rows.find((item) => item.id === STT_ROW_ID);
  return row ? row.state === "enabled_verified" : true;
}

/** 同步读当前已知值；null 表示还没探到。 */
export function getSttReadiness(): boolean | null {
  return snapshot;
}

export function subscribeSttReadiness(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/**
 * 探测一次；并发调用只发一个请求，缓存未过期时直接命中。
 *
 * 失败**不缓存**（保留 null）：冷启动时后端可能还没起来，把「探测失败」
 * 记成定值会一直错下去，留着下次挂载重试。返回值仍是 true——接口偶发失败
 * 不该把麦克风藏掉，这是原来就定好的取舍。
 */
export function readSttReadiness(): Promise<boolean> {
  if (snapshot !== null && Date.now() - cachedAt < CACHE_TTL_MS) {
    return Promise.resolve(snapshot);
  }
  if (!pending) {
    pending = fetchSettingsReadiness()
      .then((snap) => {
        snapshot = sttStateFromSnapshot(snap);
        cachedAt = Date.now();
        emit();
        return snapshot;
      })
      .catch(() => true)
      .finally(() => {
        pending = null;
      });
  }
  return pending;
}

/**
 * 设置页拿到新快照后回填：用户刚改完语音配置，回对话就是新值，
 * 且不必再探一次（设置页那一趟已经拿到了整份快照）。
 */
export function applySttReadinessFromSnapshot(
  snap: SettingsReadinessSnapshot,
): void {
  const next = sttStateFromSnapshot(snap);
  cachedAt = Date.now();
  if (snapshot === next) return;
  snapshot = next;
  emit();
}

/** 清空缓存，下次挂载重新探测（身份切换等需要重读的场景）。 */
export function invalidateSttReadiness(): void {
  if (snapshot === null && pending === null) return;
  snapshot = null;
  cachedAt = 0;
  pending = null;
  emit();
}

const getServerSnapshot = (): boolean | null => null;

/**
 * 组件侧读法：首帧优先用缓存（命中就同步正确，不闪）。
 *
 * 挂载后固定过一遍 `readSttReadiness`：TTL 内直接命中、不发请求；过期或上次
 * 失败才真探一次。所以「每次进对话都打 readiness」这件事没了，但「改完配置
 * 回对话能看到新值」还在（设置页回填 + TTL 兜底）。
 */
export function useSttReadiness(): boolean | null {
  const value = useSyncExternalStore(
    subscribeSttReadiness,
    getSttReadiness,
    getServerSnapshot,
  );
  useEffect(() => {
    void readSttReadiness();
  }, []);
  return value;
}

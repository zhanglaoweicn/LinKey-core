import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { SettingsReadinessSnapshot } from "@/lib/settings-readiness";

/**
 * 语音入口探测的共享缓存。
 *
 * 关键行为只有三条，但都是真实用户会碰到的：
 *   1. 同一时刻多个 composer 挂载，只许打一次 readiness；
 *   2. 探到之后要能被后续挂载同步读到（否则麦克风按钮会闪）；
 *   3. 探测失败不能把「不可用」记死，也不能把入口藏掉。
 */

const fetchMock = vi.fn();

vi.mock("@/lib/settings-readiness", () => ({
  fetchSettingsReadiness: (...args: unknown[]) => fetchMock(...args),
}));

function snapshot(
  rows: Array<{ id: string; state: string }>,
): SettingsReadinessSnapshot {
  return {
    schema_version: "deeptutor.settings-readiness/v2",
    ok: true,
    summary: {
      enabled_verified: 0,
      available_disabled: 0,
      unavailable: 0,
      misconfigured: 0,
      not_selected: 0,
    },
    rows: rows.map((row) => ({
      id: row.id,
      section: "catalog",
      label: row.id,
      state: row.state,
      detail_code: "",
    })),
    notices: [],
  } as unknown as SettingsReadinessSnapshot;
}

/** 每个用例拿一份干净的模块实例，模块级缓存才不会互相干扰。 */
async function load() {
  vi.resetModules();
  return await import("@/lib/stt-readiness");
}

beforeEach(() => {
  fetchMock.mockReset();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("stt readiness cache", () => {
  it("并发探测只发一个请求", async () => {
    const stt = await load();
    fetchMock.mockResolvedValue(
      snapshot([{ id: "catalog.stt", state: "enabled_verified" }]),
    );

    await Promise.all([
      stt.readSttReadiness(),
      stt.readSttReadiness(),
      stt.readSttReadiness(),
    ]);

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("探到之后同步可读，再调用不再请求", async () => {
    const stt = await load();
    fetchMock.mockResolvedValue(
      snapshot([{ id: "catalog.stt", state: "enabled_verified" }]),
    );

    expect(stt.getSttReadiness()).toBeNull();
    await expect(stt.readSttReadiness()).resolves.toBe(true);
    expect(stt.getSttReadiness()).toBe(true);

    await expect(stt.readSttReadiness()).resolves.toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("语音模型没选时按不可用处理", async () => {
    const stt = await load();
    fetchMock.mockResolvedValue(
      snapshot([{ id: "catalog.stt", state: "not_selected" }]),
    );

    await expect(stt.readSttReadiness()).resolves.toBe(false);
  });

  it("快照里没有这一行时按可用处理（不藏入口）", async () => {
    const stt = await load();
    fetchMock.mockResolvedValue(snapshot([]));

    await expect(stt.readSttReadiness()).resolves.toBe(true);
  });

  it("探测失败不缓存定值，下次挂载重试", async () => {
    const stt = await load();
    fetchMock.mockRejectedValue(new Error("backend not up yet"));

    await expect(stt.readSttReadiness()).resolves.toBe(true);
    // 失败按可用渲染，但别把「可用」记死。
    expect(stt.getSttReadiness()).toBeNull();

    fetchMock.mockResolvedValue(
      snapshot([{ id: "catalog.stt", state: "enabled_verified" }]),
    );
    await expect(stt.readSttReadiness()).resolves.toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(stt.getSttReadiness()).toBe(true);
  });

  it("设置页回填快照后立刻生效，且不额外请求", async () => {
    const stt = await load();
    const listener = vi.fn();
    stt.subscribeSttReadiness(listener);

    stt.applySttReadinessFromSnapshot(
      snapshot([{ id: "catalog.stt", state: "not_selected" }]),
    );

    expect(stt.getSttReadiness()).toBe(false);
    expect(listener).toHaveBeenCalledTimes(1);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("值没变化时不惊动订阅者", async () => {
    const stt = await load();
    stt.applySttReadinessFromSnapshot(
      snapshot([{ id: "catalog.stt", state: "enabled_verified" }]),
    );
    const listener = vi.fn();
    stt.subscribeSttReadiness(listener);

    stt.applySttReadinessFromSnapshot(
      snapshot([{ id: "catalog.stt", state: "enabled_verified" }]),
    );

    expect(listener).not.toHaveBeenCalled();
  });

  it("缓存过期后会重探一次（改完配置能自愈）", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-08T10:00:00Z"));
    const stt = await load();
    fetchMock.mockResolvedValue(
      snapshot([{ id: "catalog.stt", state: "enabled_verified" }]),
    );

    await stt.readSttReadiness();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    // TTL 内：命中缓存，不再打接口。
    vi.setSystemTime(new Date("2026-12-08T10:00:30Z"));
    await stt.readSttReadiness();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    // 过期：重探一次。
    vi.setSystemTime(new Date("2026-12-08T10:01:30Z"));
    await stt.readSttReadiness();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("清空缓存后恢复未探测状态", async () => {
    const stt = await load();
    fetchMock.mockResolvedValue(
      snapshot([{ id: "catalog.stt", state: "enabled_verified" }]),
    );
    await stt.readSttReadiness();
    expect(stt.getSttReadiness()).toBe(true);

    stt.invalidateSttReadiness();
    expect(stt.getSttReadiness()).toBeNull();

    await stt.readSttReadiness();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

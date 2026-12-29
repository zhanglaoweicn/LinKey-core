import React from "react";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AddMaterialsDialog } from "@/components/reading/library/AddMaterialsDialog";

/**
 * 学生形态（K12）下「添加资料」只保留本地文件与链接两种来源。
 *
 * 上游有「Browse Invidious」视频入口；LinkKey 在 8161920cb（学生画像下隐藏
 * 视频学习/YouTube/Invidious 的入口与配置项）与 8e6a63ca0（拆除双画像）里
 * 把入口整条删掉了。这里留一条反向断言：入口不该被顺手加回来。
 * 原测试断言的是"从 Invidious 选中的视频走 Reading 导入"，功能已不存在。
 */

const mock = vi.hoisted(() => ({
  addMaterial: vi.fn(),
  checkDuplicates: vi.fn(),
  createWorkspace: vi.fn(),
  importUrls: vi.fn(),
  listLibrary: vi.fn(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

vi.mock("@/lib/reading-api", () => ({
  uploadMaterial: vi.fn(),
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  addReadingWorkspaceMaterial: mock.addMaterial,
  checkReadingDuplicates: mock.checkDuplicates,
  createReadingWorkspace: mock.createWorkspace,
  importReadingUrls: mock.importUrls,
  listReadingLibraryMaterials: mock.listLibrary,
  readingContentId: vi.fn(),
}));

beforeEach(() => {
  vi.clearAllMocks();
  mock.checkDuplicates.mockResolvedValue([]);
  mock.importUrls.mockResolvedValue({
    workspace: { workspace_id: "workspace-1" },
  });
});

describe("Reading 添加资料（学生形态）", () => {
  it("不再提供 Invidious / 视频入口，只留本地文件与链接", () => {
    render(
      <AddMaterialsDialog
        mode="add"
        workspaceId="workspace-1"
        onClose={vi.fn()}
        onDone={vi.fn()}
      />,
    );

    expect(screen.queryByRole("button", { name: /Invidious/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Watching/i })).toBeNull();

    // 弹窗本身仍然可用：标题在、关闭入口在。
    expect(screen.getByRole("heading", { name: "Add material" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Close" })).toBeTruthy();
  });
});

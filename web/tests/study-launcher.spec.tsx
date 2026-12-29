import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import StudyLauncher from "@/components/tutor/StudyLauncher";
import { startSolveInChat } from "@/lib/solve-modes";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/solve-modes", () => ({ startSolveInChat: vi.fn() }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("首页讲解入口", () => {
  it("切换方式保留题目，忽略空白和拼音输入中的回车", () => {
    render(<StudyLauncher configured video />);
    const input = screen.getByRole("textbox") as HTMLTextAreaElement;
    const send = { key: "Enter", ctrlKey: true };
    fireEvent.change(input, { target: { value: "   " } });
    fireEvent.keyDown(input, send);
    fireEvent.change(input, { target: { value: " 分数 " } });
    fireEvent.click(screen.getByRole("button", { name: /画图讲/ }));
    expect(input.value).toBe(" 分数 ");
    fireEvent.keyDown(input, { ...send, isComposing: true });
    expect(startSolveInChat).not.toHaveBeenCalled();
    fireEvent.keyDown(input, send);
    expect(startSolveInChat).toHaveBeenCalledWith({mode:"visualize",text:"分数"}, expect.any(Function));
  });
  it("示例只填入，确认后只发送一次", () => {
    render(<StudyLauncher configured video />);
    fireEvent.click(screen.getByRole("button", { name: /视频课件/ }));
    fireEvent.click(screen.getByText(/试一题/));
    expect(startSolveInChat).not.toHaveBeenCalled();
    const button = screen.getByText("生成课件");
    fireEvent.click(button);
    fireEvent.click(button);
    expect(startSolveInChat).toHaveBeenCalledTimes(1);
    expect(startSolveInChat).toHaveBeenCalledWith({mode:"video_lesson",text:expect.stringContaining("杠杆")}, expect.any(Function));
  });
  it("遵守视频开关并提示配置", () => {
    render(<StudyLauncher configured={false} video={false} />);
    expect(screen.queryByText("视频课件")).toBeNull();
    expect(screen.getByRole("link",{name:/设置 AI 连接/}).getAttribute("href")).toBe("/tutor/settings");
  });
});

describe("按档案引导提问", () => {
  it.each([
    ["primary_low", "苹果"], ["primary_high", "绳子"], ["junior", "方程"], ["senior_high", "函数"],
  ])("%s 按学段填入例题，等待学生确认", (band, keyword) => {
    render(<StudyLauncher configured video newcomer profileId={band} gradeBand={band} />);
    fireEvent.click(screen.getByText("填入例题"));
    expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toContain(keyword);
    expect(startSolveInChat).not.toHaveBeenCalled();
    expect(screen.queryByText("填入例题")).toBeNull();
  });
  it("收起后同一档案可重看，其他孩子仍能看到引导", () => {
    const view = render(<StudyLauncher configured video newcomer key="a" profileId="a" />);
    fireEvent.click(screen.getByText("收起引导"));
    view.rerender(<StudyLauncher configured video newcomer key="b" profileId="b" />);
    expect(screen.getByText("第一次提问")).toBeTruthy();
    view.rerender(<StudyLauncher configured video newcomer key="a" profileId="a" />);
    fireEvent.click(screen.getByText("怎么提问？"));
    expect(screen.getByText("第一次提问")).toBeTruthy();
    localStorage.removeItem("linkey.ask-guide.v1.a");
  });
});

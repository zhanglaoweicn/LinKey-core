import { describe, expect, it, afterEach, vi } from "vitest";
import { buildSolvePrompt, startSolveInChat } from "@/lib/solve-modes";
import { consumePendingPromptPayload } from "@/lib/pending-prompt";
import { visibleQuestionText } from "@/lib/visible-user-content";
import { browserStorage } from "@/shared/storage";

const imageDataUrl = "data:image/png;base64,AA==";
const text = "2x=x+6";
afterEach(() => { vi.restoreAllMocks(); sessionStorage.clear(); localStorage.clear(); });

describe("三种讲解方式的题图交接", () => {
  for (const mode of ["deep_solve", "visualize", "video_lesson"] as const) {
    it(mode + " 保留原图、短公式与学段且只消费一次", () => {
      const go = vi.fn();
      startSolveInChat({ mode, text, imageDataUrl, gradeBand: "middle", subject: "math" },go);
      expect(go).toHaveBeenCalledWith("/tutor/chat");
      const payload = consumePendingPromptPayload();
      expect(payload).toMatchObject({capability:mode, imageDataUrl, gradeBand:"middle", subject:"math"});
      expect(payload!.text).toContain("附图核对：");
      expect(visibleQuestionText(payload!.text)).toBe(text);
      expect(consumePendingPromptPayload()).toBeNull();
    });
  }
  it("存储空间不足时不发送残缺题目", () => {
    const write = browserStorage.writeRaw.bind(browserStorage);
    vi.spyOn(browserStorage, "writeRaw").mockImplementation((scope,key,value) =>
      value.includes(imageDataUrl) ? false : write(scope,key,value));
    const go = vi.fn();
    expect(startSolveInChat({mode:"video_lesson",text,imageDataUrl},go)).toBe(false);
    expect(go).not.toHaveBeenCalled();
    expect(consumePendingPromptPayload()).toBeNull();
  });
  it("整页未能裁切时等待确认", () => {
    startSolveInChat({mode:"video_lesson",text,imageDataUrl,checkImage:true},vi.fn());
    expect(consumePendingPromptPayload()).toMatchObject({autoSend:false, imageDataUrl});
  });
  it("不预设点名或线段比", () => {
    expect(buildSolvePrompt("visualize",{text:"线段上取一点"})).not.toContain("OM:MA");
  });
});

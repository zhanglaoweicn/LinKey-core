import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import TutorVoicePreview from "@/components/tutor/TutorVoicePreview";
import { apiFetch } from "@/lib/api";
vi.mock("@/lib/api", () => ({apiFetch:vi.fn(),apiUrl:(v:string)=>v}));
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.resetAllMocks();});

it("unconfigured preview never submits",()=>{
  render(<TutorVoicePreview ready={false}/>);
  fireEvent.click(screen.getByText("生成试听"));
  expect(apiFetch).not.toHaveBeenCalled();
});

it("only sends the chosen example, then changes speed locally",async()=>{
  URL.createObjectURL=vi.fn(()=>"blob:sample");
  URL.revokeObjectURL=vi.fn();
  vi.mocked(apiFetch).mockResolvedValueOnce({ok:true,blob:async()=>new Blob(["abc"],{type:"audio/mpeg"})} as Response);
  render(<TutorVoicePreview ready model={{model:"seed-tts-2.0",voice:"test-voice"}}/>);
  fireEvent.click(screen.getByText("初中物理"));
  expect(apiFetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("生成试听"));
  const audio=await screen.findByLabelText("试听音频") as HTMLAudioElement;
  const payload=JSON.parse(String(vi.mocked(apiFetch).mock.calls[0][1]?.body));
  expect(payload).toEqual({text:expect.stringContaining("5 m/s")});
  fireEvent.click(screen.getByText("0.85×"));
  expect(audio.playbackRate).toBe(.85);
  fireEvent.click(screen.getByText("高中化学"));
  expect(apiFetch).toHaveBeenCalledOnce();
  expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:sample");
});

it("aborts a pending preview",()=>{
  vi.mocked(apiFetch).mockReturnValueOnce(new Promise(()=>{}));
  render(<TutorVoicePreview ready/>);
  fireEvent.click(screen.getByText("生成试听"));
  fireEvent.click(screen.getByText("取消合成"));
  expect(vi.mocked(apiFetch).mock.calls[0][1]?.signal?.aborted).toBe(true);
  expect(screen.queryByLabelText("试听音频")).toBeNull();
});

it("compares cached voices without saving until confirmed", async () => {
  URL.createObjectURL=vi.fn().mockReturnValueOnce("blob:a").mockReturnValueOnce("blob:b");
  URL.revokeObjectURL=vi.fn();
  vi.spyOn(HTMLMediaElement.prototype,"pause").mockImplementation(()=>{});
  vi.mocked(apiFetch).mockResolvedValue({ok:true,blob:async()=>new Blob(["abc"],{type:"audio/mpeg"})} as Response);
  const saved=vi.fn();
  render(<TutorVoicePreview ready agentPlan model={{model:"seed-tts-2.0",voice:"zh_female_vv_uranus_bigtts"}} onSaved={saved}/>);
  fireEvent.click(screen.getByText("生成试听"));
  await screen.findByLabelText("试听音频");
  fireEvent.click(screen.getByText(/甜美桃子/));
  fireEvent.click(screen.getByText("生成试听"));
  await screen.findByLabelText("试听音频");
  fireEvent.click(screen.getByText(/Vivi/));
  expect(screen.getByLabelText("试听音频").getAttribute("src")).toBe("blob:a");
  fireEvent.click(screen.getByText(/甜美桃子/));
  expect(screen.getByLabelText("试听音频").getAttribute("src")).toBe("blob:b");
  expect(apiFetch).toHaveBeenCalledTimes(2);
  fireEvent.click(screen.getByText(/设为本机默认音色/));
  await screen.findByText(/已保存/);
  expect(saved).toHaveBeenCalledOnce();
  expect(vi.mocked(apiFetch).mock.calls[2][0]).toBe("/api/settings/agent-plan/voice");
});

import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";
import { apiFetch } from "@/lib/api";
import TutorSpeakButton from "@/components/tutor/TutorSpeakButton";
import { notify } from "@/lib/notifications";

vi.mock("@/lib/api", () => ({ apiFetch: vi.fn(), apiUrl: (v: string) => v }));
vi.mock("@/lib/notifications", () => ({ notify: vi.fn() }));
vi.mock("@/hooks/useVoiceAutoplay", () => ({useVoiceAutoplay:()=>({autoplayEnabled:false})}));
vi.mock("react-i18next", () => ({useTranslation:()=>({t:(s:string)=>s,i18n:{language:"zh"}})}));

afterEach(() => {cleanup();vi.unstubAllGlobals();vi.resetAllMocks();});

function mic() {
  const stop = vi.fn();
  const stream = {getTracks:()=>[{stop}]};
  const getUserMedia = vi.fn().mockResolvedValue(stream);
  vi.stubGlobal("navigator",{mediaDevices:{getUserMedia}});
  vi.stubGlobal("MediaRecorder", class {
    state = "recording";
    mimeType = "audio/webm";
    ondataavailable?: (e: {data: Blob})=>void;
    onstop?: ()=>void;
    start(){this.ondataavailable?.({data:new Blob(["voice"])});}
    stop(){this.state = "inactive";this.onstop?.();}
  });
  return {getUserMedia,stream,stop};
}

it("unmount discards audio without uploading",async()=>{
  const { stop }=mic();
  const { result,unmount }=renderHook(()=>useVoiceRecorder(vi.fn()));
  await act(async()=>{await result.current.start();});
  unmount();
  expect(stop).toHaveBeenCalledOnce();
  expect(apiFetch).not.toHaveBeenCalled();
});

it("late microphone permission is released and double click is ignored",async()=>{
  const {getUserMedia,stream,stop}=mic();
  let grant!: (v: typeof stream)=>void;
  getUserMedia.mockReturnValue(new Promise(resolve=>{grant=resolve;}));
  const {result,unmount}=renderHook(()=>useVoiceRecorder(vi.fn()));
  const first=result.current.start();
  await result.current.start();
  unmount();
  grant(stream);
  await first;
  expect(stop).toHaveBeenCalledOnce();
  expect(getUserMedia).toHaveBeenCalledOnce();
});

it("cancel aborts transcription and ignores the late response",async()=>{
  mic();
  const onText=vi.fn();
  let finish!: (r:Response)=>void;
  vi.mocked(apiFetch).mockReturnValue(new Promise(resolve=>{finish=resolve;}));
  const {result}=renderHook(()=>useVoiceRecorder(onText));
  await act(async()=>{await result.current.start();});
  act(()=>result.current.stop());
  act(()=>result.current.cancel());
  expect(vi.mocked(apiFetch).mock.calls[0][1]?.signal?.aborted).toBe(true);
  await act(async()=>finish(Response.json({text:"过期"})));
  expect(onText).not.toHaveBeenCalled();
  expect(result.current.state).toBe("idle");
});

it("switching tutor speakers aborts stale synthesis and shows system fallback",async()=>{
  const speak=vi.fn();
  vi.stubGlobal("speechSynthesis",{speak,cancel:vi.fn()});
  vi.stubGlobal("SpeechSynthesisUtterance",class {});
  vi.stubGlobal("Audio",class {play=vi.fn();pause=vi.fn();});
  let finish!: (r:Response)=>void;
  vi.mocked(apiFetch).mockReturnValueOnce(new Promise(resolve=>{finish=resolve;})).mockResolvedValueOnce(new Response("",{status:503}));
  render(<><TutorSpeakButton text="甲" label="一"/><TutorSpeakButton text="乙" label="二"/></>);
  fireEvent.click(screen.getByText("一"));
  fireEvent.click(screen.getByText("二"));
  await screen.findByText("停止系统朗读");
  await act(async()=>finish(new Response("",{status:503})));
  expect(vi.mocked(apiFetch).mock.calls[0][1]?.signal?.aborted).toBe(true);
  expect(speak).toHaveBeenCalledOnce();
  expect(notify).toHaveBeenCalledOnce();
});

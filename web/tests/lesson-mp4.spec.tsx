import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import LessonMp4Export from "@/components/video-lesson/LessonMp4Export";
import { apiFetch } from "@/shared/api/client";

vi.mock("@/shared/api/client", () => ({ apiFetch: vi.fn(), apiUrl: (s: string) => s }));
const url = "/files/outputs/workspace/chat/video_lesson/test-1/artifacts/lesson.html";

it("only requests an export after a click, and downloads the returned video", async () => {
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  URL.createObjectURL = vi.fn(() => "blob:mock");
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response("video", {headers:{"Content-Type":"video/mp4"}}));
  const {rerender} = render(<LessonMp4Export title="Test" url={"https://example.org" + url} />);
  expect(screen.queryByText("导出 MP4")).toBeNull();
  rerender(<LessonMp4Export title="Test" url={url} />);
  expect(apiFetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("导出 MP4"));
  await waitFor(() => expect(click).toHaveBeenCalledOnce());
  expect(apiFetch).toHaveBeenCalledWith("/files/outputs/export-mp4/test-1", expect.objectContaining({method:"POST"}));
  click.mockRestore();
});

it("displays missing source errors", async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(JSON.stringify({detail:"缺少分镜"}), {status:409}));
  render(<LessonMp4Export title="Test" url={url} />);
  fireEvent.click(screen.getByText("导出 MP4"));
  expect(await screen.findByRole("alert")).toHaveTextContent("缺少分镜");
});

it("opts into the Ark loop only for the selected export and shows the outcome", async () => {
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  URL.createObjectURL = vi.fn(() => "blob:checked");
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response("video", {headers:{
    "Content-Type":"video/mp4","X-LinKey-Quality":"repaired","X-LinKey-Rounds":"2","X-LinKey-Teaching":"4,3,5,4"}}));
  const view = render(<LessonMp4Export title="Checked" url={url} version="v1" />);
  const toggle = view.getByRole("checkbox");
  expect(toggle).not.toBeChecked();
  fireEvent.click(toggle);
  fireEvent.click(view.getByText("导出修订版 MP4"));
  expect(await view.findByText(/已修复并复审/)).toBeInTheDocument();
  expect(view.getByText(/递进4.*负荷控制3.*引导5.*同步4/)).toBeInTheDocument();
  expect(apiFetch).toHaveBeenCalledWith("/files/outputs/export-mp4/test-1?version=v1&review=ark", expect.anything());
  click.mockRestore();
});

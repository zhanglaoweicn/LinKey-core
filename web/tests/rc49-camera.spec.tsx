import { act, render } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import CameraCaptureModal from "@/components/camera/CameraCaptureModal";
import { openCameraStream } from "@/lib/camera";

vi.mock("next/navigation", () => ({useRouter: () => ({ push: vi.fn() })}));
vi.mock("react-i18next", () => ({useTranslation: () => ({t:(s:string) => s})}));
vi.mock("@/lib/camera", async importOriginal => ({
  ...await importOriginal<typeof import("@/lib/camera")>(), openCameraStream: vi.fn()
}));

it("releases a camera granted after the dialog is closed", async () => {
  const stop = vi.fn();
  let grant!: () => void;
  vi.mocked(openCameraStream).mockImplementation(() => new Promise(resolve => {
    grant = () => resolve({ stream: {getTracks: () => [{stop}]} as unknown as MediaStream, deviceId:"mock",devices:[]});
  }));
  const props = {onClose:vi.fn(),onCapture:vi.fn(),onExplain:vi.fn()};
  const view = render(<CameraCaptureModal {...props} open />);
  expect(openCameraStream).toHaveBeenCalled();
  view.rerender(<CameraCaptureModal {...props} open={false} />);
  await act(async () => grant());
  expect(stop).toHaveBeenCalledTimes(1);
});

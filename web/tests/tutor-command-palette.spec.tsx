import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import TutorCommandPalette from "@/components/tutor/TutorCommandPalette";
import { initI18n } from "@/i18n/init";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
}));

initI18n("zh");

beforeEach(() => {
  push.mockReset();
});
afterEach(() => {
  cleanup();
});

describe("TutorCommandPalette", () => {
  it("finds a page by Chinese keyword and opens it with Enter", async () => {
    const onClose = vi.fn();
    render(<TutorCommandPalette open onClose={onClose} />);
    const input = screen.getByRole("combobox");
    await userEvent.type(input, "错题本");
    await userEvent.keyboard("{Enter}");
    expect(push).toHaveBeenCalledWith("/tutor/mistakes");
    expect(onClose).toHaveBeenCalled();
  });

  it("closes on Escape", async () => {
    const onClose = vi.fn();
    render(<TutorCommandPalette open onClose={onClose} />);
    const input = screen.getByRole("combobox");
    await userEvent.click(input);
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalled();
  });
});

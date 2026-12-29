import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import CapabilityConfigCard from "@/components/chat/home/CapabilityConfigCard";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

it("hides the confirm gate when the capability has safe defaults (visualize)", () => {
  render(
    <CapabilityConfigCard
      capability="visualize"
      confirmed={false}
      canConfirm
      showConfirm={false}
      onConfirm={() => undefined}
    >
      <div>settings</div>
    </CapabilityConfigCard>,
  );
  expect(screen.getByText("Auto")).toBeInTheDocument();
  expect(screen.getByText("Auto-selected for this problem")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Confirm" })).toBeNull();
});

it("keeps the confirm gate when the user opted into confirm-each-time", () => {
  render(
    <CapabilityConfigCard
      capability="visualize"
      confirmed={false}
      canConfirm
      showConfirm
      onConfirm={() => undefined}
    >
      <div>settings</div>
    </CapabilityConfigCard>,
  );
  expect(screen.getByRole("button", { name: "Confirm" })).toBeInTheDocument();
  expect(screen.queryByText("Auto-selected for this problem")).toBeNull();
});

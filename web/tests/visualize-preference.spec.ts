import { beforeEach, describe, expect, it } from "vitest";
import {
  DEFAULT_VISUALIZE_CONFIG,
  VISUALIZE_PREFERENCE_KEY,
  buildVisualizeWSConfig,
  readVisualizePreference,
  writeVisualizePreference,
} from "@/lib/visualize-types";

describe("visualize preference", () => {
  beforeEach(() => {
    window.localStorage.removeItem(VISUALIZE_PREFERENCE_KEY);
  });

  it("defaults to auto with no pre-send confirmation", () => {
    expect(DEFAULT_VISUALIZE_CONFIG.render_mode).toBe("auto");
    expect(DEFAULT_VISUALIZE_CONFIG.confirm_before_generate).toBe(false);
    expect(readVisualizePreference()).toEqual({});
  });

  it("round-trips a fixed renderer and confirm-each-time preference", () => {
    writeVisualizePreference({
      render_mode: "geogebra",
      confirm_before_generate: true,
    });
    expect(readVisualizePreference()).toEqual({
      render_mode: "geogebra",
      confirm_before_generate: true,
    });
  });

  it("does not leak the UI-only confirm flag into the turn config", () => {
    expect(
      buildVisualizeWSConfig({
        ...DEFAULT_VISUALIZE_CONFIG,
        render_mode: "formula",
        confirm_before_generate: true,
      }),
    ).toEqual({
      render_mode: "formula",
      quality: "medium",
      style_hint: "",
    });
  });
});

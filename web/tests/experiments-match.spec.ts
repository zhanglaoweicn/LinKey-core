import { describe, expect, it } from "vitest";
import { matchExperimentForText, type ExperimentMeta } from "@/lib/experiments-api";

function experiment(overrides: Partial<ExperimentMeta>): ExperimentMeta {
  return {
    id: "x",
    kind: "experiment",
    title: "",
    subject: "physics",
    grade: "初中",
    description: "",
    model: "m",
    controls: [],
    card_ids: [],
    objectives: [],
    misconceptions: [],
    textbook_refs: [],
    readouts: [],
    keywords: [],
    license: "MIT",
    source_url: "",
    attribution: "LinkTutor 原创",
    html_url: "/api/experiments/x/html",
    ...overrides,
  };
}

describe("matchExperimentForText", () => {
  const experiments = [
    experiment({ id: "ohm-circuit", subject: "physics", title: "欧姆定律与串并联电路", keywords: ["欧姆定律", "串联", "并联"] }),
    experiment({ id: "acid-base-ph", subject: "chemistry", title: "酸碱中和与 pH", keywords: ["酸碱中和", "pH", "滴定"] }),
    experiment({ id: "quadratic-graph", subject: "math", title: "二次函数图像与参数", keywords: ["二次函数", "抛物线"] }),
  ];

  it("matches same-subject keyword hits and ignores cross-subject text", () => {
    expect(
      matchExperimentForText(experiments, {
        subject: "physics",
        text: "串联电路里电流处处相等，怎么用欧姆定律算？",
      })?.id,
    ).toBe("ohm-circuit");
    expect(
      matchExperimentForText(experiments, {
        subject: "math",
        text: "串联电路和欧姆定律",
      }),
    ).toBeNull();
  });

  it("matches by card id and returns null for unrelated text", () => {
    const withCard = [
      experiment({ id: "seasons", subject: "geography", card_ids: ["sxp-geography-1"], keywords: ["四季"] }),
    ];
    expect(
      matchExperimentForText(withCard, {
        subject: "geography",
        text: "这道题不会",
        cardIds: ["sxp-geography-1"],
      })?.id,
    ).toBe("seasons");
    expect(
      matchExperimentForText(experiments, { subject: "physics", text: "请帮我背诵古诗" }),
    ).toBeNull();
  });

  it("prefers the experiment with more keyword hits", () => {
    const multi = [
      experiment({ id: "a", subject: "physics", title: "A", keywords: ["电路"] }),
      experiment({ id: "b", subject: "physics", title: "B", keywords: ["电路", "电压", "电阻"] }),
    ];
    expect(
      matchExperimentForText(multi, { subject: "physics", text: "电路中的电压和电阻" })?.id,
    ).toBe("b");
  });
});

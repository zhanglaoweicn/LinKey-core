import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";

import GeoMapRenderer from "@/components/visualize/GeoMapRenderer";
import MagnetismRenderer from "@/components/visualize/MagnetismRenderer";
import TimelineRenderer from "@/components/visualize/TimelineRenderer";
import MoleculeRenderer from "@/components/visualize/MoleculeRenderer";
import MechanicsRenderer from "@/components/visualize/MechanicsRenderer";
import FunctionLabRenderer from "@/components/visualize/FunctionLabRenderer";

it("renders a contour map with markers and section", () => {
  render(
    <GeoMapRenderer
      spec={{
        kind: "geo-map",
        mode: "contour",
        title: "等高线地形图",
        grid: {
          elevations: [[100, 200, 300], [150, 250, 350], [120, 220, 320]],
          interval: 50,
          unit: "m",
          xRange: [0, 2],
          yRange: [0, 2],
        },
        markers: [{ at: [0.2, 0.4], label: "甲" }],
        section: { from: [0.1, 0.2], to: [0.9, 0.8], label: "AB" },
      }}
    />,
  );
  expect(screen.getByRole("img", { name: "等高线地形图" })).toBeInTheDocument();
  expect(screen.getByText("甲")).toBeInTheDocument();
  expect(screen.getByText("AB")).toBeInTheDocument();
});

it("renders a terrain 3D map wrapper with exaggeration control", () => {
  render(
    <GeoMapRenderer
      spec={{
        kind: "geo-map",
        mode: "terrain",
        title: "三维地形块",
        exaggeration: 2,
        show_contours: true,
        grid: {
          elevations: [[100, 200, 300], [150, 250, 350], [120, 220, 320]],
          interval: 50,
          unit: "m",
          xRange: [0, 2],
          yRange: [0, 2],
        },
        markers: [{ at: [0.2, 0.4], label: "鞍部" }],
        section: { from: [0.1, 0.2], to: [0.9, 0.8], label: "AB" },
      }}
    />,
  );
  expect(screen.getByRole("img", { name: "三维地形块" })).toBeInTheDocument();
  expect(screen.getByLabelText("垂直夸大")).toHaveValue("2");
  expect(screen.getByText(/三维地形块 · 高程/)).toBeInTheDocument();
});

it("renders graticule and China map modes", () => {
  const { rerender } = render(
    <GeoMapRenderer
      spec={{ kind: "geo-map", mode: "graticule", title: "经纬网", markers: [{ lonlat: [116.4, 39.9], label: "北京" }] }}
    />,
  );
  expect(screen.getByRole("img", { name: "经纬网" })).toBeInTheDocument();
  expect(screen.getByText("北京")).toBeInTheDocument();
  rerender(
    <GeoMapRenderer
      spec={{ kind: "geo-map", mode: "china", title: "中国地图", places: [{ lonlat: [116.4, 39.9], label: "北京" }] }}
    />,
  );
  expect(screen.getByRole("img", { name: "中国地图" })).toBeInTheDocument();
});

it("renders magnetism moving rod with calculated readouts", () => {
  render(
    <MagnetismRenderer
      spec={{
        kind: "magnetism",
        scene: "moving_rod",
        title: "导体棒切割磁感线",
        B: 0.5,
        length: 0.4,
        speed: 1.2,
        resistance: 2,
        field_direction: "into",
        velocity: "right",
      }}
    />,
  );
  expect(screen.getByRole("img", { name: "导体棒切割磁感线" })).toBeInTheDocument();
  expect(screen.getByText("0.24 V")).toBeInTheDocument();
  expect(screen.getByText("0.12 A")).toBeInTheDocument();
});


it("renders a historical timeline and selects an event", () => {
  render(
    <TimelineRenderer
      spec={{
        kind: "timeline",
        title: "中国古代朝代更替",
        events: [
          { id: "qin", label: "秦朝", start_year: -221, end_year: -207, description: "统一六国", category: "朝代", importance: 3 },
          { id: "han", label: "西汉", start_year: -202, end_year: 8, description: "休养生息", category: "朝代", importance: 2 },
        ],
        eras: [{ label: "秦汉", start_year: -221, end_year: 220 }],
      }}
    />,
  );
  expect(screen.getByRole("img", { name: "中国古代朝代更替" })).toBeInTheDocument();
  expect(screen.getByText("秦汉")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /西汉/ }));
  expect(screen.getByText("休养生息")).toBeInTheDocument();
  expect(screen.getByText(/前202年 – 8年/)).toBeInTheDocument();
});

it("renders a molecule viewer shell with a WebGL fallback in jsdom", async () => {
  render(
    <MoleculeRenderer
      spec={{
        kind: "molecule",
        title: "甲烷球棍模型",
        name: "甲烷",
        formula: "CH4",
        style: "ball_stick",
        format: "sdf",
        data: "M  END",
        computed: { atom_count: 1, bond_count: 0 },
      }}
    />,
  );
  expect(screen.getByRole("img", { name: "甲烷球棍模型" })).toBeInTheDocument();
  expect(screen.getAllByText(/CH4/).length).toBeGreaterThan(0);
  await waitFor(() => expect(screen.getByText(/不支持 WebGL/)).toBeInTheDocument());
});

it("renders projectile mechanics with computed readouts and sliders", () => {
  render(
    <MechanicsRenderer
      spec={{ kind: "mechanics", scene: "projectile", title: "平抛运动实验", v0: 20, angle: 45, height: 0, gravity: 9.8 }}
    />,
  );
  expect(screen.getByRole("img", { name: "平抛运动实验" })).toBeInTheDocument();
  expect(screen.getByLabelText("初速度 v₀")).toHaveValue("20");
  expect(screen.getByLabelText("抛射角 θ")).toHaveValue("45");
  expect(screen.getAllByText("40.82 m").length).toBeGreaterThan(0);
  expect(screen.getAllByText("10.20 m").length).toBeGreaterThan(0);
});


it("renders a function parameter lab and redraws when a slider changes", () => {
  render(
    <FunctionLabRenderer
      spec={{
        kind: "function-lab",
        title: "参数对正弦图像的影响",
        expression: "a*sin(x)",
        xRange: [-6.28, 6.28],
        xLabel: "x",
        yLabel: "y",
        parameters: [{ name: "a", symbol: "A", value: 1, min: -3, max: 3, step: 0.1, description: "振幅" }],
      }}
    />,
  );
  expect(screen.getByRole("img", { name: "参数对正弦图像的影响" })).toBeInTheDocument();
  expect(screen.getByText("a*sin(x)")).toBeInTheDocument();
  const slider = screen.getByLabelText("参数 A");
  expect(slider).toHaveValue("1");
  fireEvent.change(slider, { target: { value: "2" } });
  expect(screen.getByText("A = 2")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "重置参数" }));
  expect(screen.getByText("A = 1")).toBeInTheDocument();
});

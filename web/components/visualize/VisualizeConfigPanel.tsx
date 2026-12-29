"use client";

import { memo, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  summarizeVisualizeConfig,
  type VisualizeFormConfig,
} from "@/lib/visualize-types";
import {
  listVisualizers,
  type VisualizerCatalogItem,
} from "@/lib/visualizers-api";
import {
  CollapsibleConfigSection,
  Field,
  INPUT_CLS,
} from "@/components/chat/home/composer-field";

interface VisualizeConfigPanelProps {
  value: VisualizeFormConfig;
  onChange: (next: VisualizeFormConfig) => void;
  /**
   * When provided, the panel is wrapped in a `CollapsibleConfigSection`.
   * Omit both to render bare for the chat Activity panel.
   */
  collapsed?: boolean;
  onToggleCollapsed?: () => void;
}

export default memo(function VisualizeConfigPanel({
  value,
  onChange,
  collapsed,
  onToggleCollapsed,
}: VisualizeConfigPanelProps) {
  const { t } = useTranslation();
  const [catalog, setCatalog] = useState<VisualizerCatalogItem[]>([]);
  const update = <K extends keyof VisualizeFormConfig>(
    key: K,
    val: VisualizeFormConfig[K],
  ) => onChange({ ...value, [key]: val });

  // Kept only for conversations saved before the picker dropped these: the
  // mode still shows as "(Unavailable)" and the saved knobs stay editable.
  // New picks cannot reach them — the catalog no longer provisions Manim.
  const isManim =
    value.render_mode === "manim_video" || value.render_mode === "manim_image";

  useEffect(() => {
    let alive = true;
    listVisualizers()
      .then((items) => {
        if (alive) setCatalog(items);
      })
      // 目录读不到就退回下面的内置清单——这里没有用户能做的动作，不必报错。
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, []);

  // 可视化类型全部由产品预置：这里只让用户在“自动”和已开通的类型里挑一个，
  // 不提供安装 / 启用 / 卸载——组件是产品的一部分，不是用户资产。
  const enabledTypes = useMemo(
    () => catalog.filter((item) => item.installed && item.enabled),
    [catalog],
  );

  const body = (
    <>
      <Field label={t("Render Mode")} width="w-[140px]">
        <select
          value={value.render_mode}
          onChange={(e) =>
            update(
              "render_mode",
              e.target.value as VisualizeFormConfig["render_mode"],
            )
          }
          className={`${INPUT_CLS} w-full`}
        >
          <option value="auto">{t("Auto")}</option>
          {enabledTypes.length > 0 ? (
            enabledTypes.map((item) => (
              <option key={item.id} value={item.id}>
                {t(item.display_name)}
              </option>
            ))
          ) : (
            <>
              <option value="chartjs">{t("Chart.js")}</option>
              <option value="svg">{t("SVG")}</option>
              <option value="mermaid">{t("Mermaid")}</option>
              <option value="mindmap">{t("Mind map")}</option>
              <option value="html">{t("HTML")}</option>
            </>
          )}
          {value.render_mode !== "auto" &&
          !enabledTypes.some((item) => item.id === value.render_mode) ? (
            <option value={value.render_mode} disabled>
              {value.render_mode} ({t("Unavailable")})
            </option>
          ) : null}
        </select>
      </Field>

      <Field label={t("Confirm each time")} width="w-[150px]">
        <input
          type="checkbox"
          checked={Boolean(value.confirm_before_generate)}
          onChange={(e) => update("confirm_before_generate", e.target.checked)}
          className="h-4 w-4 accent-[var(--primary)]"
          aria-label={t("Confirm each time")}
        />
      </Field>

      {isManim ? (
        <>
          <Field label={t("Quality")} width="w-[100px]">
            <select
              value={value.quality}
              onChange={(e) =>
                update(
                  "quality",
                  e.target.value as VisualizeFormConfig["quality"],
                )
              }
              className={`${INPUT_CLS} w-full`}
            >
              <option value="low">{t("Low")}</option>
              <option value="medium">{t("Medium")}</option>
              <option value="high">{t("High")}</option>
            </select>
          </Field>

          <Field label={t("Style Hint")} width="min-w-[160px] flex-1">
            <input
              type="text"
              value={value.style_hint}
              onChange={(e) => update("style_hint", e.target.value)}
              placeholder={t("Style, pacing, color...")}
              className={`${INPUT_CLS} w-full`}
            />
          </Field>
        </>
      ) : null}
    </>
  );

  if (collapsed === undefined) {
    return (
      <div className="flex flex-wrap items-end gap-x-3 gap-y-2 px-3.5 py-2.5">
        {body}
      </div>
    );
  }

  return (
    <CollapsibleConfigSection
      collapsed={collapsed}
      summary={summarizeVisualizeConfig(value, t)}
      onToggleCollapsed={onToggleCollapsed ?? (() => undefined)}
      bodyClassName="flex flex-wrap items-end gap-x-3 gap-y-2 px-3.5 pb-2.5"
    >
      {body}
    </CollapsibleConfigSection>
  );
});

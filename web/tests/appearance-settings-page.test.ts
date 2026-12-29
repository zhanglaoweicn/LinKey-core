import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

import { CODE_BLOCK_THEME_OPTIONS } from "../components/common/code-block-themes";

const appearancePagePath = path.join(
  process.cwd(),
  "features",
  "settings",
  "sections",
  "AppearanceSettingsSection.tsx",
);

const overviewPagePath = path.join(
  process.cwd(),
  "components",
  "settings",
  "SettingsOverview.tsx",
);

function readAppearancePage() {
  return fs.readFileSync(appearancePagePath, "utf8");
}

function readOverviewPage() {
  return fs.readFileSync(overviewPagePath, "utf8");
}

test("settings source contract: student settings expose no language switch (fixed Chinese)", () => {
  const appearance = readAppearancePage();
  const overview = readOverviewPage();

  // 面向国内 K12：界面与讲解固定中文。后端语言能力保留，但学生端不给任何
  // 入口（旧版残留的 en 会在启动时归位 zh），所以两处设置页都不应再渲染语言控件。
  for (const source of [appearance, overview]) {
    assert.doesNotMatch(source, /title=\{t\("Language"\)\}/);
    assert.doesNotMatch(source, /updateLanguage|updateResponseLanguage/);
    assert.doesNotMatch(source, /RESPONSE_LANGUAGE_OPTIONS/);
    assert.doesNotMatch(
      source,
      /t\("Model output language"\)|t\("Interface language"\)/,
    );
  }
});

test("appearance source contract: code blocks section follows the theme section", () => {
  const source = readAppearancePage();

  const themeIndex = source.indexOf('title={t("Theme")}');
  const codeBlocksIndex = source.indexOf('title={t("Code blocks")}');

  assert.notEqual(themeIndex, -1, "Theme section should exist");
  assert.notEqual(codeBlocksIndex, -1, "Code blocks section should exist");
  assert.ok(
    codeBlocksIndex > themeIndex,
    "Code blocks section should come after Theme",
  );
});

test("appearance source contract: code-block controls use the settings context", () => {
  const source = readAppearancePage();

  assert.match(source, /codeBlockTheme/);
  assert.match(source, /updateCodeBlockTheme/);
  assert.match(source, /codeBlockShowLineNumbers/);
  assert.match(source, /updateCodeBlockShowLineNumbers/);
  assert.match(source, /codeBlockWrapLongLines/);
  assert.match(source, /updateCodeBlockWrapLongLines/);
  assert.match(source, /CODE_BLOCK_THEME_OPTIONS/);
  assert.match(source, /<Toggle/);
});

test("appearance source contract: switch checked state has no page-local mirror", () => {
  const source = readAppearancePage();

  // Values come straight from the settings context (backed by AppShellContext,
  // the single source of truth), not a page-local storage-hydrated mirror.
  assert.match(
    source,
    /checked=\{codeBlockShowLineNumbers\}/,
    "Show line numbers switch should render from the context value, not page-local state.",
  );
  assert.match(
    source,
    /checked=\{codeBlockWrapLongLines\}/,
    "Wrap long lines switch should render from the context value, not page-local state.",
  );
  assert.doesNotMatch(
    source,
    /useState\(false\)/,
    "The page must not keep local mirror state for the code-block switches.",
  );
});

test("appearance source contract: select maps the shared theme registry", () => {
  const source = readAppearancePage();

  assert.ok(CODE_BLOCK_THEME_OPTIONS.length > 0);
  assert.match(source, /CODE_BLOCK_THEME_OPTIONS\.map/);
});

test("appearance source contract: preview contains a line that demonstrates wrapping", () => {
  const source = readAppearancePage();
  const previewSource =
    source.match(/const CODE_BLOCK_PREVIEW_SNIPPET = `([\s\S]*?)`;/)?.[1] ?? "";

  assert.ok(previewSource, "The fixed Python preview snippet should exist");
  assert.ok(
    previewSource.split("\n").some((line) => line.length >= 120),
    "The preview needs a 120+ character line so Wrap long lines has a visible effect",
  );
});

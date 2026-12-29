import test from "node:test";
import assert from "node:assert/strict";

import {
  LANGUAGE_STORAGE_KEY,
  RESPONSE_LANGUAGE_STORAGE_KEY,
  hasStoredLanguage,
  hasStoredResponseLanguage,
  migrateLegacyLanguageDefault,
  readStoredLanguage,
  readStoredResponseLanguage,
} from "../context/app-shell-storage";

/** Minimal localStorage stand-in — the helpers only need get/set. */
function withLocalStorage(entries: Record<string, string>, run: () => void) {
  const store = new Map(Object.entries(entries));
  const original = (globalThis as { window?: unknown }).window;
  (globalThis as { window?: unknown }).window = {
    localStorage: {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => void store.set(key, value),
      removeItem: (key: string) => void store.delete(key),
    },
    dispatchEvent: () => true,
  };
  try {
    run();
  } finally {
    (globalThis as { window?: unknown }).window = original;
  }
}

test("an absent choice is distinguishable from an explicit English one", () => {
  // readStoredLanguage normalizes both to the product default ("zh"), so the
  // bootstrap cannot use it to decide whether the server-side preference may be
  // adopted.
  withLocalStorage({}, () => {
    assert.equal(hasStoredLanguage(), false);
    assert.equal(readStoredLanguage(), "zh");
  });

  withLocalStorage({ [LANGUAGE_STORAGE_KEY]: "en" }, () => {
    assert.equal(hasStoredLanguage(), true);
    assert.equal(readStoredLanguage(), "en");
  });
});

test("a stored choice is reported for every supported language", () => {
  withLocalStorage({ [LANGUAGE_STORAGE_KEY]: "zh" }, () => {
    assert.equal(hasStoredLanguage(), true);
    assert.equal(readStoredLanguage(), "zh");
  });
  withLocalStorage({ [LANGUAGE_STORAGE_KEY]: "fr" }, () => {
    assert.equal(hasStoredLanguage(), true);
    assert.equal(readStoredLanguage(), "fr");
  });
  withLocalStorage({ [LANGUAGE_STORAGE_KEY]: "uk" }, () => {
    assert.equal(hasStoredLanguage(), true);
    assert.equal(readStoredLanguage(), "uk");
  });
});

test("an unusable value still counts as a choice and normalizes to 中文", () => {
  withLocalStorage({ [LANGUAGE_STORAGE_KEY]: "xx" }, () => {
    assert.equal(hasStoredLanguage(), true);
    assert.equal(readStoredLanguage(), "zh");
  });
});

test("server-side rendering reports no stored choice instead of throwing", () => {
  const original = (globalThis as { window?: unknown }).window;
  (globalThis as { window?: unknown }).window = undefined;
  try {
    assert.equal(hasStoredLanguage(), false);
    assert.equal(readStoredLanguage(), "zh");
  } finally {
    (globalThis as { window?: unknown }).window = original;
  }
});

test("a browser with only the interface key can still adopt the response language", () => {
  // The two keys were split after the interface language shipped. Gating the
  // bootstrap on hasStoredLanguage alone meant a browser from before the split
  // returned early forever and never picked up the account's model output
  // language — one of the ways "I set Chinese" and "it answers in English"
  // stayed true at the same time.
  withLocalStorage({ [LANGUAGE_STORAGE_KEY]: "zh" }, () => {
    assert.equal(hasStoredLanguage(), true);
    assert.equal(hasStoredResponseLanguage(), false);
  });
  withLocalStorage(
    {
      [LANGUAGE_STORAGE_KEY]: "zh",
      [RESPONSE_LANGUAGE_STORAGE_KEY]: "en",
    },
    () => {
      assert.equal(hasStoredResponseLanguage(), true);
    },
  );
});

test("the old English default is dropped once, so the account's 中文 wins", () => {
  // LinkTutor used to default to English and had no language control at all, so
  // these two values were stamped by the app, not chosen by the learner. They
  // used to outrank the account preference forever and kept producing English
  // narration for Chinese users.
  withLocalStorage(
    {
      [LANGUAGE_STORAGE_KEY]: "en",
      [RESPONSE_LANGUAGE_STORAGE_KEY]: "en",
    },
    () => {
      migrateLegacyLanguageDefault();
      assert.equal(readStoredLanguage(), "zh");
      assert.equal(readStoredResponseLanguage(), "zh");
      assert.equal(hasStoredLanguage(), false);
      assert.equal(hasStoredResponseLanguage(), false);
    },
  );
});

test("a deliberate non-English choice survives the migration untouched", () => {
  withLocalStorage(
    {
      [LANGUAGE_STORAGE_KEY]: "zh",
      [RESPONSE_LANGUAGE_STORAGE_KEY]: "zh",
    },
    () => {
      migrateLegacyLanguageDefault();
      assert.equal(readStoredLanguage(), "zh");
      assert.equal(readStoredResponseLanguage(), "zh");
      assert.equal(hasStoredLanguage(), true);
    },
  );
});

test("讲解语言入口撤销后，残留的英文值每次启动都归位中文", () => {
  // 讲解语言不再提供切换（面向国内 K12），设置页的入口已删除。老版本可能
  // 在这里存过 en，界面上已经没有地方改回来，所以启动时必须清掉；界面语言
  // 是另一条链路（i18n 走 key），不在这次撤销范围内。
  withLocalStorage({}, () => {
    migrateLegacyLanguageDefault();
    const store = (globalThis as unknown as {
      window: { localStorage: { setItem(k: string, v: string): void } };
    }).window.localStorage;
    store.setItem(LANGUAGE_STORAGE_KEY, "en");
    store.setItem(RESPONSE_LANGUAGE_STORAGE_KEY, "en");
    migrateLegacyLanguageDefault();
    assert.equal(readStoredLanguage(), "en");
    assert.equal(readStoredResponseLanguage(), "zh");
    assert.equal(hasStoredResponseLanguage(), false);
  });
});

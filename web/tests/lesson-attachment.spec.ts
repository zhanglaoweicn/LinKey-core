// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { readLessonImage } from "../lib/lesson-attachment";

afterEach(() => vi.unstubAllGlobals());
const read = (url: string) => readLessonImage(url, "s", "w", new AbortController().signal);

it("restores a stored image in the current workspace", async () => {
  const fetchImage = vi.fn(async () => ({
    ok: true, blob: async () => new Blob(["abc"], {type:"image/jpeg"}),
  }));
  vi.stubGlobal("fetch", fetchImage);
  expect(await read("/files/attachments/s/a.jpg")).toEqual({base64:"YWJj",mime_type:"image/jpeg"});
  expect(fetchImage).toHaveBeenCalledWith(expect.stringContaining("?dt_workspace=w"), expect.objectContaining({redirect:"error"}));
});

it.each(["https://example.org/files/attachments/s/x","/files/attachments/s2/x","/files/attachments/s/x?dt_workspace=b"])("rejects %s before fetching",async url => {
  const fn = vi.fn();
  vi.stubGlobal("fetch",fn);
  await expect(read(url)).rejects.toThrow("scope");
  expect(fn).not.toHaveBeenCalled();
});

import { expect, it } from "vitest";
import { bbox1000 } from "../lib/bbox";
import { normalizeBox } from "../lib/problem-crop";
import { classifyFile } from "../lib/doc-attachments";

it("classifies empty MIME and mixed file types", () => {
  for (const [name, type, kind] of [
    ["题.JPG","","image"],["a.webp","application/octet-stream","image"],
    ["题.svg","image/svg+xml","doc"],["题.pdf","","doc"],["题.docx","","doc"],
    ["题.xlsx","","doc"],["题.pptx","","doc"],["bad.exe","",null],
  ] as const) expect(classifyFile(new File(["x"],name,{type}))).toBe(kind);
});

it("clips both ends independently in 192 synthetic grid and mixed-unit cases", () => {
  for (const x of [-20,0,1,25,410,840,900,999])
    for (const y of [-10,0,1,500,920,998])
      for (const mask of [0,1,2,3]) {
        // A normalized origin of exactly 1 lies outside the page. Encode one tick
        // as 0.001 when the span on that axis is also normalized.
        const input = [mask&1 ? x/1000 : x,mask&2 ? y/1000 : y,mask&1 ? 0.2 : 200,mask&2 ? 0.1 : 100];
        const left = Math.max(x,0), top = Math.max(y,0);
        const w = Math.min(1000,x+200)-left, h = Math.min(1000,y+100)-top;
        const box = bbox1000(input);
        if(w<=2 || h<=2) expect(box).toBeNull();
        else expect(box).toEqual([left,top,w,h]);
      }
  expect(bbox1000([0,1,0.2,0.1])).toBeNull();
  expect(normalizeBox([0,0,200,100])?.[2]).toBeCloseTo(0.228);
  expect(normalizeBox([0,0,200,100],0)).toEqual([0,0,0.2,0.1]);
  expect(bbox1000([0,0.728,1000,0.272])).toEqual([0,728,1000,272]);
});

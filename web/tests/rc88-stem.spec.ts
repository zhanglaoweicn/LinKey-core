import { it, expect } from "vitest";
import { readingStem, questionLabel } from "@/lib/question-label";

it("shows the two distinct questions while retaining the passage",()=>{
  const items = [
    {question_text:"Read the passage and answer questions 5 and 6.\nMia ran.\n5. Why did she run?"},
    {question_text:"【材料】Mia ran.【/材料】\n6. What did she do?"},
  ];
  expect(items.map(x=>readingStem(x.question_text))).toEqual(["5. Why did she run?", "6. What did she do?"]);
  expect(items.map((_,i)=>questionLabel(items,i))).toEqual(["第 5 题","第 6 题"]);
  expect(items[1].question_text).toContain("Mia ran.");
});
it("keeps ordinary questions and incomplete markers",()=>{
  for (const text of ["【材料】untagged", "2.5 米", "1. 求和\n2. 求积"]) expect(readingStem(text)).toBe(text);
});

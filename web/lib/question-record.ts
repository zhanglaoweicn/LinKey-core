import {buildSolvePrompt, IMAGE_CHECK_SUFFIX} from "@/lib/solve-modes";

const modes = ["deep_solve", "visualize", "video_lesson"] as const;
const checkPrefix = "请一步一步讲这道题，并核对答案：\n题目：";

// An ephemeral view of one message. Never infer boxes or recover an earlier version of edits.
export function questionRecord<T>(raw:string, images:readonly T[]) {
  const source=raw.trim();
  const marker="\n题目：";
  const pos=source.indexOf(marker);
  const body=pos<0 ? "" : source.slice(pos+marker.length).trim();
  const special=pos>=0 && (buildSolvePrompt("guided",{text:body})===source ||
    buildSolvePrompt("math_animator",{text:body})===source);
  const wrapped=special || pos>=0 && (source===checkPrefix+body ||
    modes.some(mode=>buildSolvePrompt(mode,{text:body})===source));
  let text=wrapped ? body : source;
  const checked=!!images.length && wrapped && text.endsWith(IMAGE_CHECK_SUFFIX);
  if(checked) text=text.slice(0,-IMAGE_CHECK_SUFFIX.length);
  // Preserve the exact text, including options, diagrams' labels and multi-line passages.
  return {text,images,wrapped,historyKey:special ? source : text};
}

export function imageFollowup<T>(raw:string, images:readonly T[]){
  const record=questionRecord(raw,images);
  const text=record.text || "（题干见附图）";
  return text.endsWith(IMAGE_CHECK_SUFFIX) ? text : text+IMAGE_CHECK_SUFFIX;
}

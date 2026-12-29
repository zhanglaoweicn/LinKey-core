import {it,expect,vi} from 'vitest';
import {render,fireEvent} from '@testing-library/react';
import {sharedPassage,combineQuestion,QuestionScope} from '../components/solve/QuestionScope';
const text="Read the passage and answer questions 5 and 6.\nMia carried books.\n6. What did Mia do?";
it("preserves passage boundaries",()=>{
 expect(sharedPassage(text)).toBe("Mia carried books.");
 expect(sharedPassage(text.replace("6. What","7. What"))).toBe("");
 expect(sharedPassage(text.replace("6. What","5. Why?\nA. Yes\n6. What"))).toBe("");
 expect(sharedPassage("【材料】甲与乙【/材料】\n7. 问题")).toBe("甲与乙");
});
it("shows included text, honors opt out, does not send adjacent answer",async()=>{
 const pages=[{image:"page",n:1,problems:[{text:"5. Why? A. rain"},{text}]}];
 const change=vi.fn();
 const ui=render(<QuestionScope pages={pages} b={0} i={1} value={{}} change={change}/>);
 fireEvent.click(ui.getByRole("checkbox"));
 expect(change).toHaveBeenCalledWith({omitPassageCard:true});
 const sent=await combineQuestion(pages,0,1,{omitPassageCard:true},"6. What?","crop");
 expect(sent.image).toBe("crop");
 expect(sent.text).toContain("Mia carried books.");
 expect(sent.text).not.toContain("Why?");
});

import {safeCropMargin} from "@/lib/problem-crop";
it("does not spill into neighbours or extend manual crops",()=>{
 const a={bbox:[20,660,960,180]};
 expect(safeCropMargin(a,[{bbox:[20,60,960,520]},a])).toBe(0.014);
 expect(safeCropMargin(a,[{bbox:[20,60,960,590]},a])).toBe(0.005);
 expect(safeCropMargin(a,[{bbox:[20,60,960,600]},a])).toBe(0);
 expect(safeCropMargin(a,[{},a])).toBe(0);
 expect(safeCropMargin({...a,id:"manual-9"},[a])).toBe(0);
});

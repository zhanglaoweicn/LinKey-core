import React from "react";
import {it,expect,vi} from "vitest";
import {fireEvent,render} from "@testing-library/react";
import {FormulaField} from "../components/solve/QuestionReview";
import {QuestionScope,combineQuestion,partsOf,candidates} from "../components/solve/QuestionScope";
const pages=[
  {n:1,image:"",problems:[{text:"材料一：短文"},{text:"8. （1）求值（2）证明",bbox:[0,700,950,300]}]},
  {n:2,image:"",problems:[{text:"接上页",options:{A:"甲"}}]},
  {n:3,image:"",problems:[{text:"隔页题目XYZ"}]}
];
it("suggests adjacent pages and shared text without automatic inclusion",async()=>{
 const list=candidates(pages,0,1);
 expect(list.map(x=>x.rank)).toEqual([0,1]);
 expect((await combineQuestion(pages,0,1,{},"main")).text).toBe("main");
 const result=await combineQuestion(pages,0,1,{part:2,extra:"1-0"},"main");
 expect(result.text).toContain("A. 甲");
 expect(result.text).toContain("仅讲解第（2）");
 expect(result.text).not.toContain("隔页题目XYZ");
 await expect(combineQuestion(pages,0,1,{extra:"2-0"},"main")).rejects.toThrow();
});
it("offers sequential subquestions only",()=>{
 expect(partsOf("（1）甲(2)乙")).toEqual([1,2]);
 expect(partsOf("f(1) 与 f(2)")).toEqual([]);
 const change=vi.fn();
 const v=render(<QuestionScope pages={pages} b={0} i={1} value={{}} change={change}/>);
 fireEvent.click(v.getByText("第 2 问"));
 expect(change).toHaveBeenCalledWith({part:2});
 expect(v.getByRole("status").textContent).toContain("跨页");
 v.unmount();
});
it("replaces a selection inside math without duplicating delimiters",()=>{
 const onChange=vi.fn();
 const v=render(<FormulaField label="题干" value="$x+1$" onChange={onChange}/>);
 (v.getByLabelText("题干") as HTMLTextAreaElement).setSelectionRange(1,2);
 fireEvent.click(v.getByText("＋分式"));
 fireEvent.change(v.getByLabelText("分子"),{target:{value:"a"}});
 fireEvent.change(v.getByLabelText("分母"),{target:{value:"b"}});
 fireEvent.click(v.getByText("插入公式"));
 expect(onChange).toHaveBeenCalledWith("$\\frac{a}{b}+1$");
 v.unmount();
});

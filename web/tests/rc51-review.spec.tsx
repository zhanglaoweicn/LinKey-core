import React from "react";
import {it,expect,vi} from "vitest";
import {render,fireEvent} from "@testing-library/react";
import {questionLabel,printedNumber,missingNumbers} from "../lib/question-label";
import QuestionReview from "../components/solve/QuestionReview";
it("distinguishes numbers, decimals, gaps and ambiguous positions",()=>{
 const a=[{text:"６．计算"},{question_text:"第 8 题"}];
 expect(questionLabel(a,0)).toBe("第 6 题");
 expect(missingNumbers(a)).toEqual([7]);
 expect(printedNumber({text:"3.14"})).toBeNull();
 expect(missingNumbers([...a,a[0]])).toEqual([]);
 expect(questionLabel([...a,a[0]],0)).toBe("第 1 个");
 expect(missingNumbers([...a,{}])).toEqual([]);
});
it("applies corrections together without stale latex",()=>{
 const apply=vi.fn();
 const view=render(<QuestionReview image="" exact problem={{id:"q",question_text:"x-1",question_latex:"x-1",options:{B:"1"}} as React.ComponentProps<typeof QuestionReview>["problem"]} onApply={apply} onCancel={vi.fn()}/>);
 fireEvent.change(view.getByLabelText("核对题干"),{target:{value:"x+1"}});
 fireEvent.change(view.getByLabelText("选项 B"),{target:{value:"2"}});
 fireEvent.click(view.getByText("应用修改"));
 expect(apply.mock.calls[0][0]).toEqual({id:"q",question_text:"x+1",question_latex:undefined,options:{B:"2"}});
 view.unmount();
});

import {isPageEdgeStrip} from "../lib/problem-crop";
it("excludes scanner margins but retains ordinary diagrams",()=>{
 expect(isPageEdgeStrip([0,0,.2147,1])).toBe(true);
 expect(isPageEdgeStrip([810,0,190,1000])).toBe(true);
 expect(isPageEdgeStrip([0,0,.21,.32])).toBe(false);
 expect(isPageEdgeStrip([.41,0,.21,1])).toBe(false);
});

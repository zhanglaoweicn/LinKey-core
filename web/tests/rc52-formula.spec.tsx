import React from "react";
import {it,expect} from "vitest";
import {fireEvent,render} from "@testing-library/react";
import {FormulaField} from "../components/solve/QuestionReview";

it("locates signs without changing text and flags incomplete delimiters",()=>{
 const view=render(<FormulaField label="题干" value="$x-1^2" onChange={()=>{}}/>);
 const field=view.getByLabelText("题干") as HTMLTextAreaElement;
 fireEvent.click(view.getByText("减号 · 3"));
 expect(field.value.slice(field.selectionStart,field.selectionEnd)).toBe("-");
 expect(view.getByRole("status").textContent).toContain("不成对");
 view.unmount();
});

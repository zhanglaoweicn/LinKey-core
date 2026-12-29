import {cleanup,fireEvent,render} from "@testing-library/react";
import {afterEach,it,expect} from "vitest";
import FractionBars from "@/components/visualize/FractionBars";
import SolveTeachingActions,{practiceFor} from "@/features/chat/messages/SolveTeachingActions";
import {needsOriginalFigure} from "@/lib/solve-modes";
afterEach(cleanup);
it("guards missing diagrams",()=>{
 expect(needsOriginalFigure({text:"如图所示，求角A"})).toBe(true);
 expect(needsOriginalFigure({text:"如图所示",imageDataUrl:"x"})).toBe(false);
});
it("checks a related exercise and clears feedback when changed",()=>{
 expect(practiceFor("8÷2")?.answer).toBe(5);
 expect(practiceFor("3÷0")).toBeNull();
 expect(practiceFor("8+3×4")).toBeNull();
 const v=render(<SolveTeachingActions question="7+3" solution="10"/>);
 fireEvent.click(v.getByText("随堂自测"));
 const el=v.getByLabelText("我的回答");
 fireEvent.change(el,{target:{value:"10"}});
 fireEvent.click(v.getByText("核对"));
 expect(v.getByText(/再试一次/)).toBeTruthy();
 fireEvent.change(el,{target:{value:"11"}});
 expect(v.queryByText(/再试一次/)).toBeNull();
 fireEvent.click(v.getByText("核对"));
 expect(v.getByText(/答对了/)).toBeTruthy();
});
it("links predictions to the highlighted difference",()=>{
 const v=render(<FractionBars data={{values:[[1,2],[2,3]]}}/>);
 for(let i=0;i<2;i++)fireEvent.click(v.getByText("下一步"));
 fireEvent.click(v.getByText("下面长"));
 expect(v.getByText(/判断正确.*相差 1 格/)).toBeTruthy();
 expect(v.getByTestId("fraction-difference")).toBeTruthy();
 fireEvent.change(v.getByLabelText("下方涂色份数"),{target:{value:"0"}});
 expect(v.queryByText(/判断正确/)).toBeNull();
});

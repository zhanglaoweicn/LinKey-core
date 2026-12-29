import {it,expect,afterEach} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import {GeometryDiagram} from "../components/homework/DiagramRenderer/geometry";
import {FormulaDiagram} from "../components/homework/DiagramRenderer/formula";
afterEach(cleanup);
const click=(name:string)=>fireEvent.click(screen.getByRole("button",{name}));
it("reveals derivation and supports replay",()=>{
 render(<FormulaDiagram spec={{kind:"formula",steps:[{latex:"x+2=3",note:"原式"},{latex:"x=1",note:"两侧同减"}]}}/>);
 click("逐行推导");
 expect(screen.queryByText("两侧同减")).toBeNull();
 click("下一步");
 expect(screen.getByText("两侧同减")).toBeTruthy();
 click("上一步");
 expect(screen.queryByText("两侧同减")).toBeNull();
 click("显示全部");
 expect(screen.getByText("两侧同减")).toBeTruthy();
});
it("steps auxiliary lines and resets zoom",()=>{
 const {container}=render(<GeometryDiagram spec={{kind:"geometry",points:[{id:"A",at:[0,0]},{id:"B",at:[3,0]},{id:"C",at:[1,2]}],segments:[{from:"A",to:"B"},{from:"A",to:"C",style:"aux"},{from:"B",to:"C",style:"aux"}]}}/>);
 const count=()=>container.querySelectorAll('[data-seg-style="aux"]').length;
 expect(count()).toBe(2);
 click("逐笔作辅助线");
 expect(count()).toBe(0);
 click("下一步");
 expect(count()).toBe(1);
 const box=()=>container.querySelector("svg")?.getAttribute("viewBox");
 const initial=box();
 const zoom=(value:string)=>fireEvent.change(screen.getAllByRole("combobox").find(el=>el.querySelector('option[value="B"]'))!,{target:{value}});
 zoom("B");expect(box()).not.toEqual(initial);
 zoom("");expect(box()).toEqual(initial);
 click("显示全部");expect(count()).toBe(2);
});

it("compares only revealed sides and clears the pair on rewind",()=>{
 const {container}=render(<GeometryDiagram spec={{kind:"geometry",points:[{id:"A",at:[0,0]},{id:"B",at:[3,0]},{id:"C",at:[1,2]}],segments:[{from:"A",to:"B"},{from:"A",to:"C"},{from:"B",to:"C",style:"aux"}]}}/>);
 click("逐笔作辅助线");
 fireEvent.click(screen.getByText("对照两条边"));
 expect(screen.queryByRole("button",{name:"BC"})).toBeNull();
 click("下一步");click("AB");click("BC");
 expect(container.querySelectorAll("[data-pair]")).toHaveLength(2);
 click("上一步");
 expect(container.querySelectorAll("[data-pair]")).toHaveLength(0);
});

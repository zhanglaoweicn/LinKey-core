import {afterEach,expect,it} from "vitest";
import {render,fireEvent,cleanup} from "@testing-library/react";
import {BalanceLab,atoms,ChoiceCheck} from "../components/homework/DiagramRenderer/Practice55";
import {LabeledDiagram} from "../components/homework/DiagramRenderer/labeled";
afterEach(cleanup);
it("checks coefficients and avoids unsupported chemistry",()=>{
 expect(atoms("2H₂O")).toEqual({H:2,O:1});
 expect(atoms("Ca(OH)2")).toBeNull();
 const v=render(<BalanceLab left={["2H2","O2"]} right={["2H2O"]}/>);
 fireEvent.click(v.getByText("检查配平"));
 expect(v.getByText(/先看 O/)).toBeTruthy();
 for(const i of [1,3])fireEvent.change(v.getByLabelText("系数 "+i),{target:{value:"2"}});
 fireEvent.click(v.getByText("检查配平"));
 expect(v.getByText(/配平正确/)).toBeTruthy();
 fireEvent.click(v.getByText("看反应后"));
 expect(v.getByText(/生成物 · 原子分组/)).toBeTruthy();
 expect(v.getAllByText("H").length).toBe(5);
});
it("provides a hint before showing a worked example",()=>{
 const v=render(<ChoiceCheck prompt="连接" choices={["A","B"]} answer="B" hint="想想" reason="连接B"/>);
 fireEvent.click(v.getByText("A"));expect(v.getByText("想想")).toBeTruthy();
 fireEvent.click(v.getByText("A"));expect(v.getByText(/看示范/)).toBeTruthy();
});
it("reveals the next structure and clears the old selection",()=>{
 const v=render(<LabeledDiagram spec={{kind:"labeled",body:{x:200,y:60,w:300,h:240},parts:[{at:[210,90],label:"甲"},{at:[410,200],label:"乙"}]}}/>);
 fireEvent.click(v.getByText("遮住名称自测"));fireEvent.click(v.getByText("局部放大 2×"));
 fireEvent.click(v.getByText("甲"));fireEvent.click(v.getByText("看下一步"));
 expect(v.getByText(/第 2 处/)).toBeTruthy();
 expect(v.queryByText(/答对了/)).toBeNull();
});

import {afterEach,expect,it} from "vitest";
import {render,fireEvent,cleanup} from "@testing-library/react";
import {FormulaDiagram} from "@/components/homework/DiagramRenderer/formula";
import {GeometryDiagram} from "@/components/homework/DiagramRenderer/geometry";
import FunctionLabRenderer from "@/components/visualize/FunctionLabRenderer";
afterEach(cleanup);
it("reveals predicted line",()=>{
 const v=render(<FormulaDiagram spec={{kind:"formula",steps:[{latex:"x+1=3"},{latex:"x=2"}]}}/>);
 fireEvent.click(v.getByText("逐行推导"));
 fireEvent.change(v.getByLabelText("预测下一行"),{target:{value:"两边减1"}});
 fireEvent.click(v.getByText("展开对照"));
 expect(v.getByText(/你的想法.*两边减1/)).toBeTruthy();
});
it("compares graph values",()=>{
 const v=render(<FunctionLabRenderer spec={{kind:"function-lab",expression:"x+1",xRange:[-2,2]}}/>);
 fireEvent.click(v.getByText("保留当前曲线"));
 fireEvent.click(v.getByText("相同"));
 expect(v.getByText(/答对了/)).toBeTruthy();
});
it("reveals a connecting segment",()=>{
 const v=render(<GeometryDiagram spec={{kind:"geometry",points:[{id:"A",at:[0,0]},{id:"B",at:[2,0]},{id:"C",at:[2,2]}],segments:[{from:"A",to:"C",style:"aux"}]}}/>);
 fireEvent.click(v.getByText("逐笔作辅助线"));
 fireEvent.click(v.getByRole("button",{name:"C"}));
 fireEvent.click(v.getByText("看下一步"));
 expect(v.getByText(/辅助线 1 .*连接 A 与 C/)).toBeTruthy();
});

import {it,expect,afterEach} from "vitest";
import {cleanup,fireEvent,screen,render} from "@testing-library/react";
import {ParameterLab} from "@/components/homework/DiagramRenderer/ParameterLab";
afterEach(cleanup);
const click=(s:string)=>fireEvent.click(screen.getByText(s));
const change=(s:string,n:number)=>fireEvent.change(screen.getByLabelText(s),{target:{value:String(n)}});
it("checks torque, control variables and restore",()=>{
 render(<ParameterLab circuit={false}/>);
 click("设为基准组"); change("动力臂",40);
 expect(screen.getByText(/动力减少 7.5 N/)).toBeTruthy();
 change("阻力",60);expect(screen.getByText(/不能单独归因/)).toBeTruthy();
 click("恢复基准");expect(screen.getByText(/动力 ≈ 15 N/)).toBeTruthy();
});
it("keeps work invariant as rope count changes and resets comparison",()=>{
 render(<ParameterLab circuit={false}/>);
 click("设为基准组");click("滑轮");expect(screen.queryByText("恢复基准")).toBeNull();
 change("承重绳段数",4);
 expect(screen.getByText(/拉力 ≈ 10 N/)).toBeTruthy();
 expect(screen.getByText(/距离 8 m，做功 80 J/)).toBeTruthy();
});
it("shows voltage split, reset and series current",()=>{
 render(<ParameterLab circuit/>);
 change("电源电压",12);
 expect(screen.getByText(/分压约为 4 V 和 8 V/)).toBeTruthy();
 click("重置实验");expect(screen.getByText(/电流 ≈ 0.2 A/)).toBeTruthy();
});
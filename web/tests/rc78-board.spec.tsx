import {it,expect,vi,afterEach} from "vitest";
import {act,cleanup,fireEvent,screen,render} from "@testing-library/react";
import {FormulaDiagram} from "@/components/homework/DiagramRenderer/formula";
const board=(title="test")=><FormulaDiagram spec={{title,steps:[{latex:"x"},{latex:"y"},{latex:"z"}]} as any}/>;
afterEach(()=>{cleanup();vi.useRealTimers()});
function start(){
 vi.useFakeTimers();
 const view=render(board());
 fireEvent.click(screen.getByText("逐行推导"));
 fireEvent.click(screen.getByText("自动板书"));
 return view;
}
const seek=()=>screen.getByLabelText("板书进度") as HTMLInputElement;
const tick=(n=5000)=>act(()=>{vi.advanceTimersByTime(n)});
it("supports timed steps, replay and manual seek",()=>{
 start();
 fireEvent.change(screen.getByLabelText("每步停留时间"),{target:{value:"3000"}});
 tick(3000); expect(seek().value).toBe("1");
 tick(3000); fireEvent.click(screen.getByText("从头回放"));
 expect(seek().value).toBe("0");
 fireEvent.change(seek(),{target:{value:"1"}});
 tick();expect(seek().value).toBe("1");
});
it("pauses for a prediction and resets on another question",()=>{
 const view=start();
 fireEvent.change(screen.getByLabelText("预测下一行"),{target:{value:"draft"}});
 tick();expect(seek().value).toBe("0");
 view.rerender(board("another"));
 expect(screen.queryByDisplayValue("draft")).toBeNull();
 expect(screen.queryByLabelText("板书进度")).toBeNull();
});
it("stops when leaving the window",()=>{
 start();fireEvent(window,new Event("blur"));tick();
 expect(seek().value).toBe("0");
});
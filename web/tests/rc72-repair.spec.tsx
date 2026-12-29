import {render,screen,fireEvent,cleanup} from "@testing-library/react"
import {vi,afterEach,it,expect} from "vitest"
import {Repair,decide} from "@/components/homework/Repair"
import {apiFetch} from "@/lib/api"
vi.mock("@/lib/api",()=>({apiFetch:vi.fn(),apiUrl:(s:string)=>s}))
afterEach(()=>{cleanup();localStorage.clear();vi.resetAllMocks()})
const base={owner:"child",cardId:"target",before:[{id:"a",name:"基础",strength:"hard"},{id:"b",name:"补充"}],missed:false,onHelp:vi.fn()}
it("prioritizes named then locally weak prerequisites over defaults",()=>{
 const read=(id:string)=>id==="b"?"再练一次":undefined
 expect(decide(base,false,read)?.prior?.id).toBe("b")
 expect(decide({...base,needed:"基础",error:"混淆"},false,read)?.prior?.id).toBe("a")
 expect(decide({...base,missed:true},false,()=>undefined)?.prior?.id).toBe("a")
 expect(decide(base,false,()=>undefined)).toBeNull()
})
it("does not use another student's progress",()=>{
 localStorage.setItem("linkey.review.v1/other/a",JSON.stringify({level:"再练一次"}))
 render(<Repair {...base}/>)
 expect(screen.queryByLabelText("补强建议")).toBeNull()
 expect(apiFetch).not.toHaveBeenCalled()
})
it("gates the answer and leaves no automatic mastery record",async()=>{
 vi.mocked(apiFetch).mockResolvedValue({json:async()=>({review:{check:"先修问题",answer:"参考结果"}})} as Response)
 render(<Repair {...base} missed/>)
 fireEvent.click(screen.getByText(/先练一题/))
 expect(base.onHelp).toHaveBeenCalledOnce()
 await screen.findByText("先修问题")
 expect((screen.getByText("核对先修答案") as HTMLButtonElement).disabled).toBe(true)
 fireEvent.change(screen.getByLabelText("先修作答"),{target:{value:"自己的答案"}})
 fireEvent.click(screen.getByText("核对先修答案"))
 expect(screen.getByText(/参考结果/)).toBeTruthy()
 fireEvent.click(screen.getByText("返回本题"))
 expect(screen.queryByLabelText("先修作答")).toBeNull()
 expect(localStorage.length).toBe(0)
})
it("has a safe path without prior links",()=>{
 render(<Repair {...base} before={[]} level="提示后完成"/>)
 expect(screen.getByText(/先用自己的话/)).toBeTruthy()
 expect(apiFetch).not.toHaveBeenCalled()
})
it("does not infer a new problem from older handwritten flags after review",()=>{
 expect(decide({...base,level:"复测通过"},true,()=>undefined)).toBeNull()
 expect(decide(base,true,()=>undefined)?.reason).toContain("手写")
})
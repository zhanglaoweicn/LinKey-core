import {render,screen,fireEvent,cleanup} from "@testing-library/react"
import {vi,afterEach,it,expect} from "vitest"
import {PersonalPath,plan} from "@/components/homework/PersonalPath"
import {apiFetch} from "@/lib/api"
vi.mock("@/lib/api",()=>({apiFetch:vi.fn(),apiUrl:(s:string)=>s}))
afterEach(()=>{cleanup();localStorage.clear();vi.resetAllMocks()})
const data={title:"概念",before:[{id:"a",name:"基础"}],after:[{id:"b",name:"后续"}],
 connections:[{id:"c",name:"相似",kind:"contrast" as const,reason:"辨析"}],
 review:{version:2,location:"",errors:[],check:"基础练习题",answer:"基础答",transfer:"迁移题",transfer_answer:"迁移答"}}
it("prioritizes a weak link and a new related task",()=>{
 const path=plan(data,"x",k=>k==="a"?"再练一次":undefined,false)
 expect(path.map(s=>s.id)).toEqual(["a","x","c"])
 expect(path[2].action).toBe("辨析迁移")
})
it("avoids repeating the prerequisite as the next step",()=>{
 const path=plan({...data,connections:[],after:data.before},"x",()=>undefined,true)
 expect(path.map(s=>s.action)).toEqual(["补基础","回到核心","同点变式"])
})
it("uses a variant after successful self-rating without declaring mastery",()=>{
 expect(plan(data,"x",()=>"复测通过",false)[0].transfer).toBe(true)
})
it("isolates owners, clears drafts and gates reference answers",async()=>{
 localStorage.setItem("linkey.review.v1/other/x",JSON.stringify({level:"再练一次",due:1}))
 vi.mocked(apiFetch).mockResolvedValue({json:async()=>data} as Response)
 render(<PersonalPath data={data} owner="child" id="x"/>)
 fireEvent.click(screen.getByText("按我的记录安排练习"))
 expect(screen.queryByText(/补基础/)).toBeNull()
 expect((screen.getByText("核对路径答案") as HTMLButtonElement).disabled).toBe(true)
 fireEvent.change(screen.getByLabelText("路径作答"),{target:{value:"我的思路"}})
 fireEvent.click(screen.getByText("核对路径答案"))
 expect(screen.getByText(/基础答/)).toBeTruthy()
 fireEvent.click(screen.getByText("进入下一题"))
 await screen.findByText(/迁移题/)
 expect((screen.getByLabelText("路径作答") as HTMLTextAreaElement).value).toBe("")
 expect(screen.queryByText(/迁移答/)).toBeNull()
 expect(localStorage.length).toBe(1)
})
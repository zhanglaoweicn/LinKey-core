import {cleanup,fireEvent,render,screen} from "@testing-library/react"
import {it,afterEach,expect,vi} from "vitest"
import {Coverage} from "@/app/tutor/knowledge-map/Coverage"
import {apiFetch} from "@/lib/api"
vi.mock("@/lib/api",()=>({apiFetch:vi.fn(),apiUrl:(s:string)=>s}))
afterEach(()=>{cleanup();vi.resetAllMocks()})
it("loads on demand and separates pilot from missing",async()=>{
 vi.mocked(apiFetch).mockResolvedValue({ok:true,json:async()=>({rows:[
 {stage:"primary",name:"科学",status:"仅试学",count:1,grades:{"三年级":{"光":1}},seed:1,pilot:1},
 {stage:"senior",name:"英语",count:0}]})} as Response)
 render(<Coverage stage="primary"/>)
 expect(apiFetch).not.toHaveBeenCalled()
 fireEvent.click(screen.getByText("查看各学段课程清单"))
 await screen.findByText(/科学 · 1 张 · 仅试学/)
 fireEvent.click(screen.getByText("高中"))
 expect(screen.getByText("英语 · 暂无独立卡")).toBeTruthy()
 expect(apiFetch).toHaveBeenCalledOnce()
})
it("shows a retry instead of false zero coverage",async()=>{
 vi.mocked(apiFetch).mockRejectedValue(Error())
 render(<Coverage stage="junior"/>)
 fireEvent.click(screen.getByText("查看各学段课程清单"))
 await screen.findByText("读取失败，点击重试")
})

import {cleanup,render,fireEvent,screen} from "@testing-library/react"
import {it,afterEach,expect,vi} from "vitest"
import {TextbookList} from "@/app/tutor/knowledge-map/TextbookList"
import {apiFetch} from "@/lib/api"
vi.mock("@/lib/api",()=>({apiFetch:vi.fn(),apiUrl:(s:string)=>s}))
afterEach(()=>{cleanup();vi.resetAllMocks()})
it("switches volumes and resets chapter",async()=>{
 const books=["上","下"].map(id=>({id,title:"数学",edition:"候选",grade:id,items:[{id,title:"例子"+id,chapter:id,section:"第一节"}]}))
 vi.mocked(apiFetch).mockResolvedValue({ok:true,json:async()=>({books,unmapped:2})} as Response)
 render(<TextbookList stage="junior" name="数学"/>)
 fireEvent.click(screen.getByText("按教材版本和章节查卡"))
 await screen.findByText(/例子上/)
 fireEvent.change(screen.getByLabelText("教材版本与册别"),{target:{value:"下"}})
 expect(screen.getByText(/例子下/).getAttribute("href")).toContain(encodeURIComponent("下"))
 expect(screen.queryByText(/例子上/)).toBeNull()
})

import {cleanup,render,screen,fireEvent} from "@testing-library/react"
import {afterEach,it,expect,vi} from "vitest"
import {StarCard,CardShelf} from "@/components/tutor/CardShelf"
import {ReviewCard} from "@/components/homework/TeachingPlanDialog"
vi.mock("@/lib/tutor-profile-api",()=>({getActiveChildId:()=>"a"}))
vi.mock("@/lib/api",()=>({apiUrl:(p:string)=>p,apiFetch:async()=>({json:async()=>({cards:[
  {id:"s1",grade:"三年级",chapter:"植物",title:"叶子"},
  {id:"s2",grade:"三年级",chapter:"声音",title:"听一听"}
]})})}))
afterEach(()=>{cleanup();localStorage.clear();sessionStorage.clear()})
it("keeps saved cards inside the selected profile",()=>{
  const card={id:"s1",title:"叶子",grade:"三年级",chapter:"植物"}
  render(<StarCard owner="a" card={card}/>)
  fireEvent.click(screen.getByText("收藏知识卡"))
  cleanup()
  render(<StarCard owner="b" card={card}/>)
  expect(screen.getByText("收藏知识卡")).toBeTruthy()
  cleanup()
  render(<StarCard owner="a" card={card}/>)
  expect(screen.getByText(/已收藏/)).toBeTruthy()
})
it("restores a subject and chapter after visiting a card",async()=>{
  const shelf=<CardShelf owner="a" stage="primary" openGraph={()=>{}}/>
  render(shelf)
  fireEvent.click(screen.getByText("科学"))
  fireEvent.click(await screen.findByText("声音"))
  cleanup()
  render(shelf)
  expect((await screen.findByText("听一听")).closest("a")?.getAttribute("href")).toBe("/tutor/kp/s2")
  expect(screen.getByText("科学").getAttribute("aria-pressed")).toBe("true")
})
it("keeps an oral response as ungraded self assessment and resets it for a new question",()=>{
  const card={version:1,location:"科学",check:"试题",answer:"参考",transfer:"新题",errors:[]}
  render(<ReviewCard card={card} owner="a" cardId="oral" title="测试" question="试题" close={()=>{}}/>)
  fireEvent.click(screen.getByText("我已经口头回答了"))
  fireEvent.click(screen.getByText("独立完成"))
  expect(screen.getByText(/仅自评 · 未比对/)).toBeTruthy()
  fireEvent.click(screen.getByText("换一题试试"))
  expect((screen.getByText("独立完成") as HTMLButtonElement).disabled).toBe(true)
})

import {render,screen,fireEvent,cleanup,waitFor,act} from "@testing-library/react";
import {it,expect,afterEach,vi} from "vitest";
import Quick from "@/components/tutor/TutorQuickSetup";

afterEach(()=>{cleanup();vi.unstubAllGlobals();vi.useRealTimers()});
const key="fixture-only-value";
const enter=()=>{
  const field=screen.getByLabelText("AgentPlan 专属密钥");
  fireEvent.change(field,{target:{value:key}});
  fireEvent.keyDown(field,{key:"Enter"});
  return field as HTMLInputElement;
};
it("offers an offline start and prevents duplicate application while waiting",async()=>{
  vi.useFakeTimers();
  let finish!:(v:unknown)=>void;
  const fetch=vi.fn(()=>new Promise(resolve=>{finish=resolve}));
  vi.stubGlobal("fetch",fetch);
  render(<Quick configured={false}/>);
  expect(screen.getByText(/暂不配置/).getAttribute("href")).toBe("/tutor/offline");
  const input=enter();
  fireEvent.keyDown(input,{key:"Enter"});
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(input.disabled).toBe(true);
  act(()=>vi.advanceTimersByTime(8100));
  expect(screen.getByRole("status").textContent).toContain("请勿重复提交");
  await act(async()=>finish({ok:true,json:async()=>({ok:true})}));
  expect(input.value).toBe("");
  expect(screen.getByText("回首页解题").getAttribute("href")).toBe("/tutor");
});
it("does not echo an error containing the credential",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:false,json:async()=>({message:key})})));
  render(<Quick configured/>);
  enter();
  await screen.findByRole("alert");
  expect(document.body.textContent).not.toContain(key);
});
it("distinguishes a refresh failure from a rejected key",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({ok:true})})));
  render(<Quick configured onApplied={async()=>{throw Error()}}/>);
  enter();
  await waitFor(()=>expect(screen.getByText(/配置已保存，请刷新/)).toBeTruthy());
});
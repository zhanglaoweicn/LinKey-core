import {act,cleanup,renderHook} from "@testing-library/react";
import {afterEach,it,expect,vi} from "vitest";
import {useTeachingSession,command,locate} from "@/features/chat/components/useTeachingSession";
import {setActiveChildId} from "@/lib/tutor-profile-api";
import {claimSpeech} from "@/lib/speech-focus";
import type {MessageItem} from "@/features/chat/ChatStateAdapter";

afterEach(()=>{cleanup();localStorage.clear();setActiveChildId("default")});
const original:MessageItem[]=[{role:"user",content:"求 x",id:1},{role:"assistant",content:"1. 两边同时减三\n2. 两边同除以二\n3. 将结果代回"}];
function setup(){
  const tool=vi.fn(),cancel=vi.fn();
  const initialProps={messages:original,scope:"task1",enabled:true,busy:false,video:true,cancel,tool};
  const hook=renderHook(props=>useTeachingSession(props),{initialProps});
  const call=(s:string)=>act(()=>{expect(hook.result.current.act(s)).toBe(true)});
  return {hook,call,tool,cancel,initialProps};
}
it("pause, why previous, draw, attempt, continue across generated turns",()=>{
  const {hook,call,tool,initialProps}=setup();
  const stop=vi.fn();claimSpeech({},stop);
  call("停一下。");expect(stop).toHaveBeenCalledOnce();
  call("上一步为什么？");
  expect(tool.mock.calls[0][1]).toContain("同除以二");
  const follow:MessageItem[]=[...original,{id:2,role:"user",content:tool.mock.calls[0][1]},{role:"assistant",content:"依据等式性质"}];
  hook.rerender({...initialProps,messages:follow});
  call("再画一遍");expect(tool).toHaveBeenLastCalledWith("draw","求 x",[]);
  hook.rerender({...initialProps,messages:[...follow,{id:3,role:"user",content:"画图\n题目：求 x"},{role:"assistant",content:"示意图"}]});
  call("让我自己试试");expect(tool).toHaveBeenCalledTimes(2);
  call("继续");expect(tool.mock.calls[2][1]).toContain("将结果代回");
  expect(localStorage.getItem("linkey.activity.v1/default")).not.toContain("求 x");
});
it("cancels only when streaming and suppresses stale action",()=>{
  const {hook,call,tool,cancel,initialProps}=setup();
  const late=hook.result.current.act;
  hook.rerender({...initialProps,busy:true});
  call("停一下");expect(cancel).toHaveBeenCalledOnce();
  call("继续");expect(tool).not.toHaveBeenCalled();
  hook.rerender({...initialProps,messages:[...original,{role:"user",id:4,content:"新题"}]});
  act(()=>{late("再画一遍")});expect(tool).not.toHaveBeenCalled();
  call("再画一遍");expect(tool).toHaveBeenLastCalledWith("draw","新题",[]);
  setActiveChildId("b");hook.rerender({...initialProps});call("生成课件");
  expect(tool).toHaveBeenCalledOnce();
  hook.rerender({...initialProps,scope:"task2",messages:[{role:"user",content:"乙的题"}]});
  call("生成课件");expect(tool).toHaveBeenLastCalledWith("video","乙的题",[]);
});
it("does not guess unclear steps or route ordinary questions",()=>{
  const {call,tool}=setup();
  call("为什么");call("第9步为什么");call("一步一步来");call("继续");
  expect(tool).not.toHaveBeenCalled();
  call("换个方法");call("重讲");call("简短回答");expect(tool).toHaveBeenCalledTimes(3);
  expect(command("继续做这道新题 1+1")).toBe("");
  expect(locate("第二步为什么",3,3)).toBe(2);
});
it("local command latency, 100 batches of 100 commands",()=>{
  const cmds=["停一下","上一步为什么","再画一遍","让我自己试试","继续"];
  const timings=Array.from({length:100},()=>{
    const start=performance.now();
    for(let j=0;j<100;j++)locate(cmds[j%5],2,3);
    return (performance.now()-start)/100;
  }).sort((a,b)=>a-b);
  console.log("RC60_LOCAL_MS",timings[49],timings[94]);
});
import {it,expect,afterEach,vi} from "vitest";
import {readTeaching} from "@/lib/read-teaching";
const get=vi.hoisted(()=>vi.fn());
vi.mock("@/lib/api",()=>({apiFetch:get}));
afterEach(()=>{get.mockReset();vi.useRealTimers()});
it("recovers only once via GET",async()=>{
 vi.useFakeTimers();
 get.mockResolvedValueOnce({ok:false,status:503}).mockResolvedValueOnce({ok:true,json:async()=>42});
 const p=readTeaching("/lesson",new AbortController().signal);
 await vi.advanceTimersByTimeAsync(801);
 expect(await p).toBe(42);
 expect(get.mock.calls.map(c=>c[1].method)).toEqual(["GET","GET"]);
});
it("does not retry access failures or throttles",async()=>{
 for(const status of [401,403,404,429]){
 get.mockResolvedValueOnce({ok:false,status});
 await expect(readTeaching("/lesson",new AbortController().signal)).rejects.toThrow("HTTP "+status);
 }
 expect(get).toHaveBeenCalledTimes(4);
});
it("cancels the backoff on unmount",async()=>{
 vi.useFakeTimers();get.mockRejectedValue(new TypeError("offline"));
 const ac=new AbortController();
 const p=readTeaching("/card",ac.signal);
 await vi.advanceTimersByTimeAsync(10);ac.abort();
 await expect(p).rejects.toBeTruthy();expect(get).toHaveBeenCalledTimes(1);
});
it("bounds repeated timeouts",async()=>{
 vi.useFakeTimers();
 get.mockImplementation((_,opts)=>new Promise((_,reject)=>opts.signal.addEventListener("abort",()=>reject(Error("timeout")))));
 const p=expect(readTeaching("/card",new AbortController().signal)).rejects.toThrow("timeout");
 await vi.advanceTimersByTimeAsync(21000);await p;expect(get).toHaveBeenCalledTimes(2);
});
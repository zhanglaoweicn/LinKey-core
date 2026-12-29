import {it,expect,vi} from "vitest";
import {recognize,playChunks} from "@/lib/voice-stream";

function resp(events:object[]){
 const buf=new TextEncoder().encode(events.map(e=>JSON.stringify(e)).join("\n"));
 return new Response(new ReadableStream({start(c){for(const n of buf)c.enqueue(Uint8Array.of(n));c.close()}}),{headers:{"Content-Type":"application/x-ndjson"}});
}
it("assembles split UTF8 and commits only final text",async()=>{
 const seen=vi.fn();
 const final=await recognize(resp([{partial:"你好"},{done:true,text:"你好呀"}]),new AbortController().signal,seen);
 expect(final).toBe("你好呀");
 expect(seen).toHaveBeenCalledWith("你好");
 await expect(recognize(resp([{partial:"临时"}]),new AbortController().signal,seen)).rejects.toThrow();
});
it("plays PCM in order across split samples",async()=>{
 const chunks:number[]=[];
 const ctx={state:"running",currentTime:0,createBuffer:()=>({duration:0.1,getChannelData:()=>new Float32Array(1)}),
 createBufferSource:()=>({playbackRate:{value:1},connect(){},onended:()=>{},start(t:number){chunks.push(t);this.onended()}})};
 const first=vi.fn();
 await playChunks(resp([{pcm:"AA==",sample_rate:24000},{pcm:"AAAA",sample_rate:24000},{pcm:"AAA=",sample_rate:24000},{done:true}]),ctx as unknown as AudioContext,new AbortController().signal,()=>1,first);
 expect(first).toHaveBeenCalledOnce();
 expect(chunks[1]-chunks[0]).toBeCloseTo(.1);
});

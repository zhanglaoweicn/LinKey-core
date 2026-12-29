// Line framing is independent of network packet boundaries.
export async function* voiceLines(response:Response,signal:AbortSignal) {
  const reader=response.body?.getReader();
  if(!reader) throw new Error("语音返回为空");
  const decoder=new TextDecoder();
  let rest="";
  const cancel=()=>{void reader.cancel().catch(()=>{})};
  signal.addEventListener("abort",cancel);
  try{
    while(!signal.aborted){
      const {done,value}=await reader.read();
      if(signal.aborted)break;
      rest+=decoder.decode(value,{stream:!done});
      const lines=rest.split("\n");
      rest=done?"":lines.pop()||"";
      for(const line of lines){
        if(signal.aborted)return;
        if(line.trim())yield JSON.parse(line);
      }
      if(done)return;
    }
  }finally{
    signal.removeEventListener("abort",cancel);
    cancel();
    reader.releaseLock();
  }
}
export function voiceTiming(stage:string,start:number){
  const ms=Math.round(performance.now()-start);
  try { sessionStorage.setItem("linkey.voice.ms."+stage,String(ms)) } catch {}
}
export async function recognize(response:Response,signal:AbortSignal,partial:(s:string)=>void){
  if(!response.headers?.get?.("content-type")?.includes("application/x-ndjson"))
    return String((await response.json()).text||"").trim();
  for await(const row of voiceLines(response,signal)){
    if(row.error)throw new Error("语音转写未完成，请检查语音配置后重试。");
    if(row.done)return String(row.text||"").trim();
    if(typeof row.partial==="string")partial(row.partial);
  }
  throw new Error("语音连接中断，未提交临时结果。");
}
export async function playChunks(response:Response,ctx:AudioContext,signal:AbortSignal,
    rate:()=>number,started:()=>void){
  if(ctx.state!=="running")await ctx.resume();
  let end=0,done=false,first=true;
  let tail=Promise.resolve();
  let odd=-1;
  for await(const row of voiceLines(response,signal)){
    if(row.error)throw new Error("合成中断");
    if(row.done){done=true;break}
    if(row.sample_rate!==24000 || typeof row.pcm!=="string")throw new Error("无效语音格式");
    const bytes=(odd<0?"":String.fromCharCode(odd))+atob(row.pcm);
    odd=bytes.length%2?bytes.charCodeAt(bytes.length-1):-1;
    const count=Math.floor(bytes.length/2);
    if(!count)continue;
    const audio=ctx.createBuffer(1,count,24000);
    const output=audio.getChannelData(0);
    for(let i=0;i<count;i++){
      const n=bytes.charCodeAt(i*2)+256*bytes.charCodeAt(i*2+1);
      output[i]=(n>=32768?n-65536:n)/32768;
    }
    if(signal.aborted)return;
    const src=ctx.createBufferSource();
    src.buffer=audio;
    src.playbackRate.value=rate();
    src.connect(ctx.destination);
    const at=Math.max(end,ctx.currentTime+0.015);
    tail=new Promise<void>(resolve=>{src.onended=()=>resolve()});
    src.start(at);
    end=at+audio.duration/src.playbackRate.value;
    if(first){started();first=false}
  }
  if(signal.aborted)return;
  if(!done||first||odd>=0)throw new Error("语音数据不完整");
  let stop=()=>{};
  try{
    await Promise.race([tail,new Promise<void>(resolve=>{
      stop=()=>resolve();signal.addEventListener("abort",stop,{once:true})
    })]);
  }finally{signal.removeEventListener("abort",stop)}
}

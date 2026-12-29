import {apiFetch} from "@/lib/api";
class ReadFailure extends Error{
 constructor(public status:number){super("HTTP "+status)}
}
function wait(signal:AbortSignal){
 return new Promise<void>((resolve,reject)=>{
   function done(){clearTimeout(id);signal.removeEventListener("abort",done);window.removeEventListener("online",done);
     if(signal.aborted)reject(signal.reason);else resolve()}
   const id=setTimeout(done,800);
   window.addEventListener("online",done);
   signal.addEventListener("abort",done);
   if(signal.aborted)done();
 });
}
// Limit retries to explicitly opted-in, read-only requests.
export async function readTeaching<T>(url:string,signal:AbortSignal):Promise<T>{
 for(let round=0;;round++){
   signal.throwIfAborted();
   const controller=new AbortController();
   const cancel=()=>controller.abort();
   signal.addEventListener("abort",cancel);
   let timeout=false;
   const id=setTimeout(()=>{timeout=true;cancel()},10000);
   try{
     const res=await apiFetch(url,{method:"GET",signal:controller.signal,skipAuthRedirect:true});
     if(res.ok===false)throw new ReadFailure(res.status);
     const data=await res.json();
     controller.signal.throwIfAborted();
     return data as T;
   }catch(err){
     const transient=timeout||err instanceof TypeError||
       (err instanceof ReadFailure&&[408,502,503,504].includes(err.status));
     if(signal.aborted||round>0||!transient)throw err;
   }finally{
     clearTimeout(id);
     signal.removeEventListener("abort",cancel);
   }
   await wait(signal);
 }
}
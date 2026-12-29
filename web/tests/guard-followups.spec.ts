import {afterEach,expect,it,vi} from "vitest";
import {guardFollowups} from "@/lib/guard-followups";
afterEach(()=>vi.useRealTimers());
const image={type:"image",base64:"AAA",mime_type:"image/jpeg"};
function args(text="x+2=6",mode="visualize",child="A",pic=image,feedback=""): [string,typeof image[],Record<string,string>,undefined,undefined,{capability:string}]{
  return [text,[pic],{child_id:child,previous_errors:feedback},undefined,undefined,{capability:mode}];
}
it.each(["deep_solve","visualize","video_lesson"])("merges repeated %s submits even before busy state commits",async mode=>{
  vi.useFakeTimers();
  let finish!:(r:boolean)=>void;
  const submit=vi.fn((..._args:ReturnType<typeof args>)=>new Promise<boolean>(r=>{finish=r}));
  const guarded=guardFollowups(submit);
  const p=guarded(...args(undefined,mode));
  for(let i=0;i<20;i++)guarded(...args(undefined,mode));
  vi.advanceTimersByTime(2000);
  guarded(...args(undefined,mode));
  expect(submit).toHaveBeenCalledTimes(1);
  finish(true);await p;
  guarded(...args(undefined,mode));
  expect(submit).toHaveBeenCalledTimes(1);
  vi.advanceTimersByTime(500);
  guarded(...args(undefined,mode));
  expect(submit).toHaveBeenCalledTimes(2);
});
it("does not merge different students, questions, photos, corrections, formats or sessions",()=>{
 const submit=vi.fn((..._args:ReturnType<typeof args>)=>new Promise(()=>{}));
 const guarded=guardFollowups(submit);
 guarded(...args());guarded(...args("x-2=6"));
 guarded(...args(undefined,"video_lesson"));
 guarded(...args(undefined,undefined,"B"));
 guarded(...args(undefined,undefined,undefined,{...image,base64:"BBB"}));
 guarded(...args(undefined,undefined,undefined,undefined,"修正角度"));
 guardFollowups(submit)(...args());
 expect(submit).toHaveBeenCalledTimes(7);
});
it("allows immediate retry on false, rejection and synchronous errors",async()=>{
 const submit=vi.fn((..._args:ReturnType<typeof args>):unknown=>false)
   .mockRejectedValueOnce(Error("offline")).mockImplementationOnce(()=>{throw Error("bad")});
 const guarded=guardFollowups(submit);
 await expect(guarded(...args())).rejects.toThrow("offline");
 expect(()=>guarded(...args())).toThrow("bad");
 await guarded(...args());await guarded(...args());
 expect(submit).toHaveBeenCalledTimes(4);
});

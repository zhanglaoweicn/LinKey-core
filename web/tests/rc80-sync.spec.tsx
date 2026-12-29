import {it,expect,afterEach,vi} from "vitest";
import {cleanup,fireEvent,screen,render} from "@testing-library/react";
import {SyncBar,replay} from "@/app/tutor/courseware/player/SyncBar";
afterEach(cleanup);
const chapters=[{frame:0,index:1,title:"a"},{frame:90,index:2,title:"b"}];
it("seeks in order without reloading the frame and clears old board line",()=>{
 const calls:string[]=[];
 const source=()=>({document,__lkPlayerRef:{pause:()=>calls.push("pause"),seekTo:(n:number)=>calls.push(String(n)),play:()=>calls.push("play")}} as unknown as Window);
 const clear=vi.fn(),jump=vi.fn();
 render(<SyncBar chapters={chapters} current={chapters[0]} line="板书甲" source={source} clear={clear} jump={jump}/>);
 expect(screen.getByText(/板书甲/)).toBeTruthy();
 fireEvent.click(screen.getByText("下一段讲解"));
 expect(calls).toEqual(["pause","90","play"]);expect(clear).toHaveBeenCalledWith(90);expect(jump).not.toHaveBeenCalled();
});
it("handles inaccessible documents and invalid frames",()=>{
 expect(replay({get __lkPlayerRef(){throw Error()}} as unknown as Window,0)).toBe(false);
 expect(replay(window,-1)).toBe(false);
});
it("fallback reload is explicit",()=>{
 const jump=vi.fn();
 render(<SyncBar chapters={chapters} current={chapters[1]} source={()=>null} clear={vi.fn()} jump={jump}/>);
 fireEvent.click(screen.getByText("重听本步"));
 expect(jump).not.toHaveBeenCalled();
 fireEvent.click(screen.getByText("重新加载本步"));expect(jump).toHaveBeenCalledWith(chapters[1]);
});
import {it,expect,vi} from "vitest";
import {rendererWarmer} from "@/lib/teaching-renderer";

it("loads only the selected renderer and shares work", async()=>{
 const solve=vi.fn(async()=>1), draw=vi.fn(async()=>2),lesson=vi.fn(async()=>3);
 const warm=rendererWarmer({deep_solve:solve,visualize:draw,video_lesson:lesson});
 expect(warm("unknown")).toBeUndefined();
 await Promise.all([warm("visualize"),warm("visualize")]);
 expect(solve).not.toHaveBeenCalled();
 expect(lesson).not.toHaveBeenCalled();
 expect(draw).toHaveBeenCalledTimes(1);
 await warm("video_lesson");await warm("deep_solve");
 expect(lesson).toHaveBeenCalledTimes(1);
 expect(solve).toHaveBeenCalledTimes(1);
});
it("does not keep a failed chunk",async()=>{
 const load=vi.fn().mockRejectedValueOnce(Error("offline")).mockResolvedValue(1);
 const warm=rendererWarmer({visualize:load});
 await warm("visualize");await warm("visualize");
 expect(load).toHaveBeenCalledTimes(2);
});

import {it,expect,afterEach,vi} from "vitest";
import {inspectPermission} from "@/app/tutor/settings/PrivacyCheck";
afterEach(()=>vi.unstubAllGlobals());
it("queries permission without requesting a device stream",async()=>{
 const getUserMedia=vi.fn(),query=vi.fn().mockResolvedValue({state:"denied"});
 vi.stubGlobal("navigator",{permissions:{query},mediaDevices:{getUserMedia}});
 expect(await inspectPermission("camera")).toBe("已阻止");
 expect(query).toHaveBeenCalledWith({name:"camera"});
 expect(getUserMedia).not.toHaveBeenCalled();
});
it("unsupported queries do not report permission granted",async()=>{
 vi.stubGlobal("navigator",{});
 expect(await inspectPermission("microphone")).toContain("系统设置");
});
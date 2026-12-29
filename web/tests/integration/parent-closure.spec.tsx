import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import ReviewBatch from "@/app/tutor/parent/ReviewBatch";
import LearningRecovery from "@/app/tutor/parent/LearningRecovery";
vi.mock("@/lib/homework-api", () => ({mistakeSnapshotUrl:(id:string,owner:string)=>"/image/"+id+"?child_id="+owner}));
vi.mock("@/components/common/RichInlineMarkdown",()=>({default:({content}:{content:string})=><span>{content}</span>}));
afterEach(()=>vi.unstubAllGlobals());
const items = [{id:"1", question_text:"Q1", revision:"v1",has_snapshot:true},{id:"2",question_text:"Q2",revision:"v2"}];
it("keeps decisions local until submit; refuses a second write after partial success",async()=>{
 const api=vi.fn().mockResolvedValueOnce(Response.json({ok:true})).mockResolvedValueOnce(Response.json({ok:false,message:"已变更"}));
 vi.stubGlobal("fetch",api);
 const user=userEvent.setup();
 const done=vi.fn();
 render(<ReviewBatch items={items} owner="a" onComplete={done}/>);
 expect(screen.getByAltText("原卷裁图").getAttribute("src")).toContain("child_id=a");
 await user.click(screen.getAllByText("其实做对了")[0]);
 await user.click(screen.getByText("撤销选择"));
 expect(api).not.toHaveBeenCalled();
 await user.click(screen.getAllByText("其实做对了")[0]);
 await user.click(screen.getAllByText("确认是错题")[1]);
 await user.click(screen.getByText("提交已选结果"));
 expect((await screen.findByRole("alert")).textContent).toContain("已变更");
 expect(api).toHaveBeenCalledTimes(2);
 expect(JSON.parse(api.mock.calls[0][1].body)).toEqual({id:"1",child_id:"a",revision:"v1",verdict:"correct"});
 expect(screen.queryByText("Q1")).toBeNull();
 expect(done).not.toHaveBeenCalled();
});
it("restores only a selected local backup",async()=>{
 const api=vi.fn().mockResolvedValueOnce(Response.json({ok:true,files:["backup.zip"]})).mockResolvedValueOnce(Response.json({ok:true,count:1,destination:"QA"}));
 vi.stubGlobal("fetch",api);
 const user=userEvent.setup();
 render(<LearningRecovery/>);
 await user.click(screen.getByText("恢复学习资料副本"));
 await user.click(screen.getByText("查找本机备份"));
 await user.click(await screen.findByText("恢复到新目录"));
 await waitFor(()=>expect(screen.getByText(/已恢复 1 个文件/)).toBeTruthy());
 expect(JSON.parse(api.mock.calls[1][1].body)).toEqual({name:"backup.zip"});
});

import {inspectLocalService} from "@/app/tutor/settings/ServiceCheck";
it("distinguishes local readiness, authorization and model configuration", async()=>{
 const api=vi.fn().mockResolvedValueOnce(Response.json({catalog:{services:{llm:{active_profile_id:"a"}}}}))
  .mockResolvedValueOnce(new Response("",{status:403})).mockRejectedValueOnce(new Error("offline"));
 vi.stubGlobal("fetch",api);
 expect(await inspectLocalService("/api/settings")).toContain("已选择");
 expect(await inspectLocalService("/api/system/storage")).toContain("未授权");
 expect(await inspectLocalService("/api/tutor/settings/status")).toContain("重启");
});

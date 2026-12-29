import {cleanup,render,screen,fireEvent} from "@testing-library/react";
import {afterEach,it,expect,vi} from "vitest";
import StudyLauncher from "@/components/tutor/StudyLauncher";
import {startSolveInChat} from "@/lib/solve-modes";
vi.mock("next/navigation",()=>({useRouter:()=>({push:vi.fn()})}));
vi.mock("@/lib/solve-modes",()=>({startSolveInChat:vi.fn()}));
vi.mock("@/lib/tutor-image",()=>({normalizeImage:async()=>"data:image/jpeg;base64,QQ=="}));
const docs=()=>({ok:true,pages:[{data_url:"first"},{data_url:"second"}]});
vi.mock("@/lib/homework-api",()=>({pdfToPages:docs}));
vi.mock("@/lib/docx-pages",()=>({docxToPages:docs}));
afterEach(()=>{cleanup();vi.clearAllMocks()});
const file=new File(["x"],"a.png",{type:"image/png"});
it.each([["对话解题","开始讲解","deep_solve"],["画图讲","开始画图","visualize"]])("paste for %s",async(label,send,id)=>{
 render(<StudyLauncher configured video/>);
 fireEvent.paste(screen.getByRole("textbox"),{clipboardData:{files:[file]}});
 await screen.findByAltText("待讲解题图");
 fireEvent.click(screen.getByText(label));
 expect(startSolveInChat).not.toHaveBeenCalled();
 fireEvent.click(screen.getByText(send));
 expect(startSolveInChat).toHaveBeenCalledWith(expect.objectContaining({mode:id,imageDataUrl:"data:image/jpeg;base64,QQ=="}),expect.any(Function));
});
it.each(["pdf","docx"])("selects a single page of %s",async ext=>{
 render(<StudyLauncher configured video/>);
 fireEvent.change(screen.getByLabelText("选择题目文件"),{target:{files:[new File(["x"],"x."+ext)]}});
 fireEvent.change(await screen.findByLabelText("选择题目页"),{target:{value:"1"}});
 fireEvent.change(screen.getByRole("textbox"),{target:{value:"第3题"}});
 fireEvent.click(screen.getByText("开始讲解"));
 expect(startSolveInChat).toHaveBeenCalledWith({mode:"deep_solve",text:"第3题",imageDataUrl:"second"},expect.any(Function));
});
it("drops and removes without submitting",async()=>{
 render(<StudyLauncher configured video/>);
 fireEvent.drop(screen.getByRole("textbox"),{dataTransfer:{files:[file]}});
 fireEvent.click(await screen.findByText("移除"));
 expect((screen.getByText("开始讲解") as HTMLButtonElement).disabled).toBe(true);
 fireEvent.paste(document,{clipboardData:{files:[file]}});
 await screen.findByAltText("待讲解题图");
 expect(startSolveInChat).not.toHaveBeenCalled();
});
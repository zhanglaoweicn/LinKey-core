import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { useRouter } from "next/navigation";

import PastedImageSolveDialog, { mergeReviewed, mathReadWarning, refineExamRows } from "@/components/chat/home/PastedImageSolveDialog";
import { readHomeworkPage } from "@/lib/homework-api";
import { cropProblemImage } from "@/lib/problem-crop";
import { setPendingPromptPayload } from "@/lib/pending-prompt";
import { startHintMode } from "@/lib/ask-question";

vi.mock("@/lib/homework-api", () => ({
  readHomeworkPage: vi.fn(),
  // 组件交接时用 problemPromptText 拼题面；mock 缺它会 TypeError，
  // 表现为「交接失败」而看不到任何 payload。
  problemPromptText: (problem: { question_text?: string }) => problem?.question_text ?? "",
}));

vi.mock("@/lib/problem-crop", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/problem-crop")>(),
  cropProblemImage: vi.fn(),
}));

vi.mock("@/lib/pending-prompt", () => ({
  setPendingPromptPayload: vi.fn(),
  setActivePaper: vi.fn(),
}));

vi.mock("@/lib/answer-mode", () => ({
  setAnswerMode: vi.fn(),
}));

vi.mock("@/lib/ask-question", () => ({
  problemKey: (text: string) => `p_${String(text || "").length}`,
  startHintMode: vi.fn(),
  // solve-modes.applySolveMode 在非 guided 模式下要清掉上一轮的提示状态；
  // mock 缺这个导出会让整个模块导入失败（表现为「交接失败」）。
  stopHintMode: vi.fn(),
}));

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
}));

const PROBLEM = {
  id: "p1",
  question_text: "先化简，再求值：(3x+2x²-1)-(x+3x²)，其中x=1。",
  bbox: [100, 200, 400, 120],
  figure_bbox: null,
};

it("读题后展示题目列表，点选后展示解题方式并交接", async () => {
  vi.mocked(readHomeworkPage).mockResolvedValue({
    ok: true,
    problems: [PROBLEM],
  });
  vi.mocked(cropProblemImage).mockResolvedValue("data:image/jpeg;base64,xxx");

  render(
    <PastedImageSolveDialog imageDataUrl="data:image/jpeg;base64,img" onClose={() => undefined} />,
  );

  // 读题调用
  await waitFor(() => {
    expect(readHomeworkPage).toHaveBeenCalledWith(
      expect.objectContaining({ imageDataUrl: "data:image/jpeg;base64,img" }),
    );
  });

  // 题目列表出现
  expect(await screen.findByText(/先化简，再求值/)).toBeInTheDocument();

  // 点选这道题
  fireEvent.click(screen.getByText(/先化简，再求值/));

  // 出现解题方式按钮（对话解题 / 画图解题 / 视频解题 / 先讲思路）；
  // 动画解题已于 2026-12-12 从全站入口下线
  expect(await screen.findByText("对话解题")).toBeInTheDocument();
  expect(screen.queryByText("动画解题")).toBeNull();
  expect(screen.getByText("画图解题")).toBeInTheDocument();
  expect(screen.getByText("视频解题")).toBeInTheDocument();
  expect(screen.getByText("先讲思路")).toBeInTheDocument();

  // 选「对话解题」→ 裁题图 + 交接 + 跳转
  fireEvent.click(screen.getByText("对话解题"));
  await waitFor(() => {
    expect(cropProblemImage).toHaveBeenCalled();
    expect(setPendingPromptPayload).toHaveBeenCalledWith(
      expect.objectContaining({ capability: "deep_solve" }),
    );
    expect(push).toHaveBeenCalledWith("/tutor/chat");
  });
});

it("读题失败时展示错误并可关闭", async () => {
  vi.mocked(readHomeworkPage).mockResolvedValue({
    ok: false,
    kind: "server",
    error: "读题服务返回了错误",
  });

  const onClose = vi.fn();
  render(<PastedImageSolveDialog imageDataUrl="data:image/jpeg;base64,img" onClose={onClose} />);

  expect(await screen.findByText(/读题服务返回了错误/)).toBeInTheDocument();
  // 顶部 X 与空态「关闭」都有「关闭」名称；空态按钮是文本按钮（非图标）。
  const closeButtons = screen.getAllByRole("button", { name: "关闭" });
  fireEvent.click(closeButtons[closeButtons.length - 1]);
  expect(onClose).toHaveBeenCalledOnce();
});

it("识别不到题目时给出空态提示", async () => {
  vi.mocked(readHomeworkPage).mockResolvedValue({ ok: true, problems: [] });

  render(
    <PastedImageSolveDialog imageDataUrl="data:image/jpeg;base64,img" onClose={() => undefined} />,
  );

  expect(await screen.findByText(/可能不够清楚/)).toBeInTheDocument();
});

it("选「先讲思路」走 hintMode 并归到 deep_solve，不再双重包裹提示词", async () => {
  vi.mocked(readHomeworkPage).mockResolvedValue({
    ok: true,
    problems: [PROBLEM],
  });
  vi.mocked(cropProblemImage).mockResolvedValue("data:image/jpeg;base64,xxx");

  render(
    <PastedImageSolveDialog imageDataUrl="data:image/jpeg;base64,img" onClose={() => undefined} />,
  );

  expect(await screen.findByText(/先化简，再求值/)).toBeInTheDocument();
  fireEvent.click(screen.getByText(/先化简，再求值/));

  fireEvent.click(await screen.findByText("先讲思路"));
  await waitFor(() => {
    expect(startHintMode).toHaveBeenCalled();
    expect(setPendingPromptPayload).toHaveBeenCalledWith(
      expect.objectContaining({ capability: "deep_solve" }),
    );
    expect(push).toHaveBeenCalledWith("/tutor/chat");
  });
});


it("uses the corrected photo as the basis for the selection and crop", async () => {
  const aligned = "data:image/jpeg;base64,aligned";
  vi.mocked(readHomeworkPage).mockResolvedValue({
    ok:true, image:{space:"corrected",url:aligned}, problems:[PROBLEM]
  });
  vi.mocked(cropProblemImage).mockResolvedValue("data:image/jpeg;base64,cut");
  render(<PastedImageSolveDialog imageDataUrl="data:image/jpeg;base64,original" onClose={() => undefined} />);
  fireEvent.click(await screen.findByText(/先化简，再求值/));
  fireEvent.click(await screen.findByText("对话解题"));
  await waitFor(() => expect(vi.mocked(cropProblemImage).mock.calls.at(-1)?.[0]).toBe(aligned));
});

it("首页选题保留画图讲、补充要求和裁图",async()=>{
  vi.mocked(cropProblemImage).mockResolvedValue("data:image/jpeg;base64,xxx");
  render(<PastedImageSolveDialog imageDataUrl="data:image/jpeg;base64,img" initialProblems={[PROBLEM]}
    onClose={()=>undefined} preferred={{id:"visualize",title:"画图讲",note:"重点讲符号"}}/>);
  fireEvent.click(await screen.findByText(/先化简，再求值/));
  fireEvent.click(await screen.findByText("确认选题 · 画图讲"));
  await waitFor(()=>expect(setPendingPromptPayload).toHaveBeenCalledWith(expect.objectContaining({
    capability:"visualize",text:expect.stringContaining("重点讲符号"),imageDataUrl:"data:image/jpeg;base64,xxx"
  })));
});

it("视频手动框选必须取得实际题干并等待核对",async()=>{
 vi.mocked(cropProblemImage).mockResolvedValue("data:image/jpeg;base64,xxx");
 vi.mocked(readHomeworkPage).mockResolvedValue({ok:true,problems:[PROBLEM]});
 const p={...PROBLEM,id:"manual-2",question_text:"（手动框选的题目）"};
 render(<PastedImageSolveDialog imageDataUrl="data:image/jpeg;base64,QQ==" initialProblems={[p]} preferred={{id:"video_lesson",title:"视频课件",note:""}} onClose={()=>undefined}/>);
 fireEvent.click(await screen.findByText(/手动框选的题目/));
 fireEvent.click(await screen.findByText("识别选区题干"));
 expect(await screen.findByDisplayValue(PROBLEM.question_text)).toBeTruthy();
 expect(setPendingPromptPayload).not.toHaveBeenCalled();
});
it("视频交接包含已读题干与裁图",async()=>{
 vi.mocked(cropProblemImage).mockResolvedValue("data:image/jpeg;base64,xxx");
 render(<PastedImageSolveDialog imageDataUrl="data:image/jpeg;base64,QQ==" initialProblems={[PROBLEM]} preferred={{id:"video_lesson",title:"视频课件",note:""}} onClose={()=>undefined}/>);
 fireEvent.click(await screen.findByText(/先化简，再求值/));
 fireEvent.click(await screen.findByText("确认选题 · 视频课件"));
 await waitFor(()=>expect(setPendingPromptPayload).toHaveBeenCalledWith(expect.objectContaining({capability:"video_lesson",text:expect.stringContaining("先化简"),imageDataUrl:"data:image/jpeg;base64,xxx"})));
});

beforeEach(()=>{sessionStorage.clear();vi.clearAllMocks();});
it("reuses the same paste, preserves the page on failure and refreshes on demand",async()=>{
 const url="data:image/jpeg;base64,repeat";
 vi.mocked(readHomeworkPage).mockResolvedValue({ok:true,problems:[PROBLEM]});
 const first=render(<PastedImageSolveDialog imageDataUrl={url} onClose={()=>undefined}/>);
 await screen.findByText(/先化简，再求值/);
 first.unmount();
 render(<PastedImageSolveDialog imageDataUrl={url} onClose={()=>undefined}/>);
 expect(await screen.findByText("已沿用本页识别结果")).toBeInTheDocument();
 expect(readHomeworkPage).toHaveBeenCalledTimes(1);
 vi.mocked(readHomeworkPage).mockResolvedValueOnce({ok:false});
 fireEvent.click(screen.getByText("重新识别本页"));
 expect(await screen.findByText(/已保留上次结果/)).toBeInTheDocument();
 expect(screen.getByText(/先化简，再求值/)).toBeInTheDocument();
 vi.mocked(readHomeworkPage).mockResolvedValueOnce({ok:true,problems:[{...PROBLEM,question_text:"新的识别结果"}]});
 fireEvent.click(screen.getByText("重新识别本页"));
 expect(await screen.findByText("新的识别结果")).toBeInTheDocument();
 expect(readHomeworkPage).toHaveBeenCalledTimes(3);
});

it("手动框选后对话解题发送识别出的原题", async () => {
  vi.mocked(cropProblemImage).mockResolvedValue("data:image/jpeg;base64,xxx");
  vi.mocked(readHomeworkPage).mockResolvedValue({ok:true,problems:[PROBLEM]});
  const p={...PROBLEM,id:"manual-2",question_text:"（手动框选的题目）"};
  render(<PastedImageSolveDialog imageDataUrl="data:image/jpeg;base64,QQ==" initialProblems={[p]} onClose={()=>undefined}/>);
  fireEvent.click(await screen.findByText(/手动框选的题目/));
  fireEvent.click(await screen.findByText("识别选区题干"));
  expect(await screen.findByDisplayValue(PROBLEM.question_text)).toBeTruthy();
  expect(setPendingPromptPayload).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("应用修改"));
  fireEvent.click(await screen.findByText("对话解题"));
  await waitFor(()=>expect(setPendingPromptPayload).toHaveBeenCalledWith(expect.objectContaining({
    capability:"deep_solve",text:expect.stringContaining(PROBLEM.question_text)
  })));
});

it("识别到聊天界面或占位文字时不发送解题请求", async () => {
  vi.mocked(cropProblemImage).mockResolvedValue("data:image/jpeg;base64,xxx");
  const p = {...PROBLEM, id:"manual-3", question_text:"（手动框选的题目）"};
  vi.mocked(readHomeworkPage).mockResolvedValue({ok:true, problems:[
    {...p, question_text:"深度解题 （手动框选的题目） homework-20261228134418.jpg"}
  ]});
  render(<PastedImageSolveDialog imageDataUrl="data:image/jpeg;base64,QQ==" initialProblems={[p]} onClose={()=>undefined}/>);
  fireEvent.click(await screen.findByText(/手动框选的题目/));
  fireEvent.click(await screen.findByText("识别选区题干"));
  expect(await screen.findByText(/尚未发送/)).toBeTruthy();
  expect(screen.queryByText(/识别到 1 道题/)).toBeNull();
  expect(setPendingPromptPayload).not.toHaveBeenCalled();
});

it("校对相同选区仅保留修正版，保留另一题",()=>{
 const manual={...PROBLEM,id:"manual-7",bbox:[.1,.2,.4,.12]};
 const other={...PROBLEM,id:"other",bbox:[100,600,400,120]};
 const fixed={...manual,question_text:"校对后的题目"};
 expect(mergeReviewed([PROBLEM,other,manual],manual,fixed)).toEqual([other,fixed]);
 expect(mergeReviewed([other,manual],manual,fixed)).toEqual([other,fixed]);
});
it("标出可疑区间但不擅自替换数字",()=>{
 const p={...PROBLEM,options:{D:"[-2,+0)"}};
 expect(mathReadWarning(p)).toContain("D");
 expect(p.options.D).toBe("[-2,+0)");
 expect(mathReadWarning({...p,options:{A:"1",B:"2",C:"3",D:"[-2,+∞)"}})).toBe("");
});

it("整卷略过注意事项，保留所有题号",async()=>{
 const rows=[{...PROBLEM,id:"notice",question_text:"注意事项：答卷前将考生号填在答题卡上"},...Array.from({length:7},(_,i)=>({...PROBLEM,id:String(i+1),question_text:(i+1)+". 已知集合，求并集"}))];
 render(<PastedImageSolveDialog imageDataUrl="data:image/jpeg;base64,QQ==" initialProblems={rows} onClose={()=>undefined}/>);
 expect(await screen.findByText(/识别到 7 道题/)).toBeTruthy();
 expect(screen.queryByText(/注意事项/)).toBeNull();
});
it("按行间空白修正单栏题框，去掉跨入邻题的误配图",()=>{
 const rows=[{...PROBLEM,id:"3",bbox:[45,520,938,118],figure_bbox:[81,605,538,88]},
 {...PROBLEM,id:"4",bbox:[43,647,780,59]},{...PROBLEM,id:"5",bbox:[45,700,784,67]}];
 const ink=Array(1000).fill(100);ink.fill(0,652,658);
 const result=refineExamRows(rows,ink);
 expect(result[0].figure_bbox).toBeNull();
 expect(result[0].bbox![3]).toBeGreaterThan(130);
 expect(result[1].bbox![1]).toBe(654);
 expect(refineExamRows(rows.map(p=>({...p,bbox:[510,100,400,120]})),ink)[0].figure_bbox).toBeTruthy();
});
it("缺少模或选项时提醒核对",()=>{
 expect(mathReadWarning({...PROBLEM,question_text:"若1+2i=iz，则 ="})).toContain("符号");
 expect(mathReadWarning({...PROBLEM,options:{A:"1",B:"2",C:"3"}})).toContain("3 个选项");
});

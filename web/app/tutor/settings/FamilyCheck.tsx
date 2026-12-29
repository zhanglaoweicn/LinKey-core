"use client";
import {useState} from "react";

const tasks=[
 ["准备","选择当前学生，确认学段。只使用无姓名、学校、学号和人脸的示例题。"],
 ["读题","导入或粘贴多题图片，核对题号、图形和单位。调整框选后再确认。"],
 ["讲题","先要一个提示，尝试暂停、追问上一步。画图讲中逐步展开，输入自己的预测。"],
 ["课件","打开已有课件，定位一步，重听或进入练习。核对预填内容，再返回同一步。"],
 ["复习","完成知识卡自评，查看复习时间。切换学生，确认看不到前一位学生的记录和草稿。"],
 ["收尾","关闭设备和预览，确认备份位置。隔天到期后再试一次独立作答。"],
] as const;
export default function FamilyCheck(){
 const [done,mark]=useState<number[]>([]);
 return <details className="mt-3 space-y-3 text-sm">
  <summary className="cursor-pointer font-medium">家庭试用清单</summary>
  <p>请家长陪同。清单勾选只在本页有效，不会开启设备、提交题目或调用模型。实际在线操作可能消耗额度。</p>
  {tasks.map(([name,help],i)=><label key={name} className="flex items-start gap-2">
    <input className="mt-1" type="checkbox" aria-label={name} checked={done.includes(i)}
     onChange={()=>mark(xs=>xs.includes(i)?xs.filter(x=>x!==i):[...xs,i])}/>
    <span><strong>{name}</strong> · {help}</span>
  </label>)}
  <p role="status">已勾选 {done.length} / {tasks.length}，仅供家庭自查。</p>
  <button type="button" className="lt-btn lt-btn-sm" onClick={()=>mark([])}>重新自查</button>
 </details>
}
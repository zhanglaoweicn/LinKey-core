"use client";
import {useState} from "react";
export async function inspectPermission(name:"camera"|"microphone"){
 try{
   const {state}=await navigator.permissions.query({name:name as PermissionName});
   return state==="granted"?"已允许":state==="denied"?"已阻止":"使用时询问";
 }catch{return "请在系统设置中查看"}
}
export default function PrivacyCheck(){
 const [result,set]=useState<string[]>([]);
 return <details className="mt-3 space-y-2 text-xs leading-relaxed">
  <summary className="cursor-pointer">设备权限与更新恢复</summary>
  <button type="button" className="lt-btn lt-btn-sm" onClick={async()=>set(await Promise.all([inspectPermission("camera"),inspectPermission("microphone")]))}>仅查询权限状态</button>
  {result.length>0&&<p role="status">摄像头 · {result[0]}　麦克风 · {result[1]}</p>}
  <p>查询不会开启设备。这里显示网页权限，实际使用还受 Windows 隐私设置限制。可在系统设置中查看摄像头和麦克风访问权限。</p>
  <p>使用在线识题或语音服务时，先移除姓名、学校等个人信息。共享电脑请分开使用系统账号。</p>
  <p>更新前请备份学习资料。若提示更新未完成，请退出应用并保留原安装目录与备份，使用可信的完整安装包修复。不要手动删除学习目录。</p>
 </details>
}
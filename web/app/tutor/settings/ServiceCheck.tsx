"use client";
import {useState} from "react";

const endpoints = [
  ["本机服务", "/api/tutor/settings/status"],
  ["学习数据目录", "/api/system/storage"],
  ["对话模型", "/api/settings"],
] as const;

export async function inspectLocalService(url: string) {
  try {
    const response = await fetch(url, {cache:"no-store", signal:AbortSignal.timeout(6000)});
    if ([401,403].includes(response.status)) return "访问未授权，请重新打开应用并解锁";
    if (!response.ok) return "服务暂不可用，请重启后复查";
    const data = await response.json();
    if (!data || data.ok === false) return "读取失败，请检查本机服务和目录权限";
    if (url === "/api/settings") {
      return data.catalog?.services?.llm?.active_profile_id ? "已选择配置，联网状态需另测" : "请先在模型设置中选择配置";
    }
    return "可访问";
  } catch (error) {
    return error instanceof Error && error.name === "TimeoutError"
      ? "响应超时，请稍后复查" : "无法连接，请退出后重启应用";
  }
}

export default function ServiceCheck() {
  const [results,setResults] = useState<string[]>([]);
  const [busy,setBusy] = useState(false);
  return <section className="lt-card p-5">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="lt-section-title">本机服务自检</h2>
      <button type="button" className="lt-link" disabled={busy} onClick={async()=>{
        setBusy(true);
        setResults(await Promise.all(endpoints.map(([,url])=>inspectLocalService(url))));
        setBusy(false);
      }}>{busy ? "正在检查…" : "运行自检"}</button>
    </div>
    <p className="mt-2 text-sm">仅检查本机服务和配置，不发起模型请求。联网测试和批改可能按服务商规则计费。</p>
    <div role="status">{results.map((value,i)=><p key={endpoints[i][0]} className="mt-2 text-sm">
      <strong>{endpoints[i][0]}</strong> · {value}</p>)}</div>
    <details className="mt-3 text-sm"><summary className="cursor-pointer">联网调用失败时如何处理</summary>
      <ul className="mt-2 list-disc space-y-1 pl-5">
        <li>认证失败时检查服务地址、密钥和模型权限，请勿把密钥贴进反馈。</li>
        <li>额度用完或请求过多时，先查余额和速率限制，再决定是否重试。</li>
        <li>超时后先检查结果是否已保存，避免重复提交或重复扣费。</li>
      </ul>
    </details>
  </section>;
}

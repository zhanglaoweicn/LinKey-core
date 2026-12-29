"use client";

import { useState } from "react";

export default function LearningRecovery() {
  const [files, setFiles] = useState<string[]>([]);
  const [selected, setSelected] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  async function run(recover: boolean) {
    if (busy || (recover && !selected)) return;
    setBusy(true);
    setNotice("");
    try {
      const response = await fetch("/api/parent/learning-recovery", recover
        ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({name:selected})}
        : {cache:"no-store"});
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (!data.ok) setNotice(data.error || "未能读取备份。");
      else if (recover) setNotice(`已恢复 ${data.count} 个文件到 ${data.destination}。当前学习档案未更改。`);
      else {
        setFiles(data.files);
        setSelected(data.files[0] || "");
        if (!data.files.length) setNotice("暂无备份，请先在设置中备份学习数据。");
      }
    } catch { setNotice("操作未完成，请检查本机服务和家长解锁状态。"); }
    finally { setBusy(false); }
  }
  return <details className="lt-card p-4">
    <summary className="cursor-pointer text-sm font-medium">恢复学习资料副本</summary>
    <p className="my-3 text-sm">备份可能包含本机多个学习档案的作业、错题和练习。恢复到独立目录，不覆盖当前记录，也不恢复聊天或模型密钥。</p>
    <div className="flex flex-wrap items-center gap-3 text-sm">
      <button type="button" className="lt-link" disabled={busy} onClick={() => void run(false)}>查找本机备份</button>
      {files.length > 0 && <>
        <select aria-label="选择备份" className="min-w-0 max-w-full rounded-lg border p-2" value={selected}
          disabled={busy} onChange={event => setSelected(event.target.value)}>
          {files.map(name => <option key={name}>{name}</option>)}
        </select>
        <button type="button" disabled={busy || !selected} className="rounded-lg border px-3 py-2"
          onClick={() => void run(true)}>恢复到新目录</button>
      </>}
    </div>
    <p role="status" className="mt-2 break-all text-sm">{busy ? "正在处理…" : notice}</p>
  </details>;
}

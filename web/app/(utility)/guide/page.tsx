"use client";

import { useRouter } from "next/navigation";
import { ArrowLeft } from "lucide-react";

/**
 * LinKey 发行版内置使用指南（静态内容，随桌面安装包发布）。
 * 内容面向本发行版：桌面壳行为、数据目录、更新方式与上游致谢。
 */

function Section({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <section className="mt-8 first:mt-4">
      <h2 className="text-[15px] font-semibold text-[var(--foreground)]">
        {title}
      </h2>
      <div className="mt-2 space-y-2 text-[13px] leading-relaxed text-[var(--muted-foreground)]">
        {children}
      </div>
    </section>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex flex-wrap gap-x-2">
      <span className="font-medium text-[var(--foreground)]">{k}</span>
      <span>{v}</span>
    </div>
  );
}

export default function GuidePage() {
  const router = useRouter();
  return (
    <div className="h-full overflow-y-auto [scrollbar-gutter:stable]">
      <div className="mx-auto w-full max-w-3xl px-6 py-10 pb-16">
      <button
        type="button"
        onClick={() => router.back()}
        className="mb-6 inline-flex items-center gap-1.5 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
      >
        <ArrowLeft size={14} />
        返回
      </button>

      <h1 className="text-xl font-semibold text-[var(--foreground)]">
        LinKey 使用指南
      </h1>
      <p className="mt-2 text-[13px] leading-relaxed text-[var(--muted-foreground)]">
        LinKey 是面向 K12 学习者的桌面学习应用：Rust
        壳负责拉起内置的 Python 后端与 Next.js 前端，双击即用，数据全部保存在本机。
      </p>

      <Section title="一、首次配置（三步开始对话）">
        <p>
          1. 进入 设置 → 提供方 →
          「添加提供方」，选择类型并填入 API
          Key。已内置 DeepSeek、Qianfan（百度千帆）、Zhipu AI、DashScope
          （通义）、Moonshot、OpenAI、Gemini 等常见提供方；百度千帆 v2
          默认地址为 <code>https://qianfan.baidubce.com/v2</code>。
        </p>
        <p>
          2. 到对应的模型页面（语言模型 / 嵌入 /
          搜索等）添加或选择模型，然后「保存草稿 → 应用」。
        </p>
        <p>
          3. 回到主页，在输入框下方的模型选择器中选中刚配置的模型即可开始对话。
        </p>
      </Section>

      <Section title="二、推荐模型提供方">
        <p>
          内置提供方中，DeepSeek、智谱（Zhipu AI）、百度千帆的注册、充值与调用均在国内完成，无需额外网络条件，推荐优先使用：
        </p>
        <Row
          k="DeepSeek"
          v="控制台 platform.deepseek.com，默认地址 https://api.deepseek.com；常用模型 deepseek-v4、deepseek-v4-flash（轻量、支持联网）、deepseek-v4-pro 与 deepseek-reasoner（深度推理）。"
        />
        <Row
          k="智谱 Zhipu AI"
          v="控制台 open.bigmodel.cn，默认地址 https://open.bigmodel.cn/api/paas/v4；常用 GLM 系列 glm-4.6、glm-4.7、glm-5 等，多模态可选 glm-4.5v / glm-4.6v。"
        />
        <Row
          k="百度千帆 Qianfan"
          v="控制台 console.bce.baidu.com（千帆平台），默认地址 https://qianfan.baidubce.com/v2；使用千帆 v2 的 API Key，模型以千帆控制台模型列表为准（ERNIE 系列）。"
        />
        <p>
          提示：知识库（RAG）还需要嵌入（Embedding）模型，DeepSeek
          不提供嵌入接口；可在「嵌入」服务中选择 SiliconFlow、阿里云
          DashScope 等，或以「Custom (OpenAI API)」接入智谱 embedding
          系列等 OpenAI 兼容端点。
        </p>
      </Section>

      <Section title="三、功能地图">
        <Row k="主页 / 聊天" v="多轮对话、智能体与子任务、附件与引用。" />
        <Row k="知识库" v="导入本地文档构建检索（RAG），对话中引用。" />
        <Row k="个性化学习 / 学习空间" v="学习计划、掌握度追踪与学习材料。" />
        <Row k="沉浸阅读" v="网页、视频与文档的伴随阅读；内嵌网页受目标站安全头限制，可用「在浏览器中打开」。" />
        <Row k="Co-Writer" v="内置写作画布，支持 AI 辅助草稿。" />
        <Row k="记忆" v="跨会话的长期记忆与整理。" />
      </Section>

      <Section title="四、数据与安全">
        <Row
          k="数据目录"
          v="%APPDATA%\app.linkey.desktop（会话、知识库、记忆均在此；覆盖安装/升级不会动它）"
        />
        <Row k="运行方式" v="后端、前端与模型调用都在本机发生；仅调用云端提供方时，相应内容才会发送给该提供方。" />
        <Row k="登录" v="桌面版默认单用户模式，未启用账号系统。" />
      </Section>

      <Section title="五、更新与版本">
        <p>
          设置 → 关于中显示的是<b>内核版本</b>（如 v1.7.2）；
          桌面安装包版本以安装包与任务栏程序属性为准。二者一起在
          LinKey 安装包中发布。
        </p>
        <Row
          k="更新方式"
          v="下载新版 LinKey 安装包直接覆盖安装（保留全部数据），或使用应用内更新器。"
        />
        <Row
          k="安装方式显示"
          v="关于页显示「LinKey 桌面版」即代表由桌面安装包统一管理，无需单独升级 Python 依赖。"
        />
      </Section>

      <Section title="六、常见问题">
        <Row
          k="内嵌网页空白或点链接没反应"
          v="许多网站出于安全原因拒绝被嵌入（iframe）。使用标签栏的「在浏览器中打开」，或直接点页面外链——会跳转到系统默认浏览器。"
        />
        <Row
          k="提供方连接测试失败"
          v="检查 API Key、_BASE 地址是否匹配提供方平台，以及系统代理（如 Clash）是否拦截了本机流量。"
        />
        <Row
          k="启动较慢"
          v="壳层要顺序拉起后端与前端并做健康检查，冷启动通常需要十几秒；请等待启动页完成。"
        />
        <Row
          k="点外部链接后应用没变化"
          v="这是预期行为：外链统一在系统浏览器打开，应用保持原页面。"
        />
      </Section>

      <Section title="七、关于与致谢">
        <p>
          LinKey 桌面版由 LinKey 团队维护。应用内使用的开源组件与第三方许可声明，
          见安装目录的 licenses/ 与第三方声明文件；模型服务由你在「设置 → 模型与服务」
          中自行配置，相关调用只发生在你与本机或所选提供方之间。
        </p>
        <p className="text-[12px] opacity-70">适用于 LinKey 0.3.6（内核 v1.7.2）。</p>
      </Section>
      </div>
    </div>
  );
}

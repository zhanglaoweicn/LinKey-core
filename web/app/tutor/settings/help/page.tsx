"use client";
/**
 * LinKey · 开通图文教程（2026-11-21）。
 *
 * 面向不会配置模型的家长：从注册火山方舟到拿到 AgentPlan 专属密钥，
 * 六个步骤配六张实拍截图，最后一步告诉他把密钥粘回「设置 → 快速配置」。
 * 放在学生壳内（/tutor/settings/help），不把用户带到上游设置体系。
 */

import Link from "next/link";
import { openExternalUrl } from "@/lib/open-external";
import { ArrowLeft, ExternalLink, ShieldCheck } from "lucide-react";

const CONSOLE =
  "https://console.volcengine.com/ark/region:cn-beijing/subscription/agent-plan";

const STEPS: Array<{
  title: string;
  detail: string;
  image?: string;
  alt?: string;
}> = [
  {
    title: "打开订阅页",
    detail: "用浏览器打开火山方舟 Agent Plan 订阅页，点「立即登录使用」。",
    image: "/help/agentplan/01-subscribe.png",
    alt: "火山方舟 Agent Plan 订阅页",
  },
  {
    title: "登录或注册火山引擎账号",
    detail: "用手机号 + 验证码登录；没有账号会自动注册。也可以用邮箱或抖音/头条账号。",
    image: "/help/agentplan/02-login.png",
    alt: "火山引擎登录窗口",
  },
  {
    title: "完成实名认证",
    detail:
      "按提示做个人实名认证：填姓名和身份证号，再用微信或抖音 App 扫码。认证只需一次。",
    image: "/help/agentplan/03-realname.png",
    alt: "个人实名认证页面",
  },
  {
    title: "选择套餐并订阅",
    detail:
      "按用量选套餐：入门可选 Small（¥9.9/月）；日常给孩子讲题、读题一般 Medium（¥49.9/月）够用。点「立即订阅」完成支付。",
    image: "/help/agentplan/04-plan.png",
    alt: "Agent Plan 套餐选择",
  },
  {
    title: "进入「开始使用 Agent Plan」，点「获取密钥」",
    detail:
      "订阅成功后回到控制台首页，在「开始使用 Agent Plan」区域点第 1 步的「获取密钥」。",
    image: "/help/agentplan/05-start.png",
    alt: "开始使用 Agent Plan 引导",
  },
  {
    title: "复制专属密钥，粘回设置页",
    detail:
      "弹窗里的 ark-… 就是 AgentPlan 专属密钥。点右侧复制图标（或小眼睛查看后复制），回到 LinKey「设置 → 快速配置」粘贴，点「一键应用」即可。",
    image: "/help/agentplan/06-apikey.png",
    alt: "获取专属 API Key 弹窗",
  },
];

export default function TutorSetupHelpPage() {
  return (
    <div className="lt-page lt-page-narrow lt-scroll">
      <header className="flex items-start gap-3">
        <Link
          href="/tutor/settings"
          className="lt-link mt-1 inline-flex items-center gap-1 text-[12px]"
        >
          <ArrowLeft size={13} />
          回设置
        </Link>
      </header>

      <div>
        <h1 className="lt-h1">开通模型：图文教程</h1>
        <p className="lt-sub">
          以下 6 步供家长开通在线讲解时参考。不使用在线服务可以直接返回。密钥只保存在这台电脑上，不会上传到我们的服务器。
        </p>
      </div>

      <div className="lt-card flex flex-wrap items-center gap-2 p-4 text-[12px] text-[var(--lt-muted)]">
        <ShieldCheck size={14} className="text-[var(--lt-teal)]" />
        <span>订阅与付款都在火山引擎官网完成，LinKey 不接触你的支付信息。</span>
        <button
          type="button"
          onClick={() => openExternalUrl(CONSOLE)}
          className="inline-flex items-center gap-1 font-medium text-[var(--lt-coral)] underline-offset-2 hover:underline"
        >
          打开订阅页
          <ExternalLink size={11} />
        </button>
      </div>

      <ol className="grid gap-4">
        {STEPS.map((step, index) => (
          <li key={step.title} className="lt-card overflow-hidden">
            <div className="flex items-start gap-3 p-4">
              <span className="grid h-7 w-7 flex-none place-items-center rounded-full bg-[var(--lt-coral)] text-[12px] font-semibold text-white">
                {index + 1}
              </span>
              <div className="min-w-0">
                <h2 className="text-[13.5px] font-semibold text-[var(--lt-ink)]">{step.title}</h2>
                <p className="mt-1 text-[12px] leading-relaxed text-[var(--lt-muted)]">{step.detail}</p>
              </div>
            </div>
            {step.image ? (
              <div className="border-t border-[var(--lt-line)] bg-[var(--lt-surface-2)] p-2">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={step.image}
                  alt={step.alt || step.title}
                  className="w-full rounded-lg border border-[var(--lt-line)] bg-white"
                  loading="lazy"
                />
              </div>
            ) : null}
          </li>
        ))}
      </ol>

      <div className="lt-card p-4">
        <p className="text-[12px] leading-relaxed text-[var(--lt-muted)]">
          配置完成后回到
          <Link href="/tutor/settings" className="lt-link mx-1">
            设置 → 快速配置
          </Link>
          粘贴密钥。若提示密钥无效，请确认复制的是「专属 API Key」（ark- 开头），不是控制台的其它 ID。
        </p>
      </div>
    </div>
  );
}

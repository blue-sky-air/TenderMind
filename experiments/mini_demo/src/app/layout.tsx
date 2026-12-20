import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "TenderMind Mini Demo · 合成演示数据",
  description:
    "EXP-05 TenderMind 核心价值链路 Mini Demo：要求、材料、匹配状态、风险与原文证据的交互原型（合成演示数据，未执行真实 AI 分析）。",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}

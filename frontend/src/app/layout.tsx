import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "TenderMind · Phase 1 证据工作台",
  description:
    "TenderMind Phase 1 前端：通过真实 API 完成项目、上传、分析任务状态、符合性矩阵、证据详情、风险待办与人工复核；仅在显式 NEXT_PUBLIC_DEMO_MODE=true 时使用 P1-00 契约示例 fixture。",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}

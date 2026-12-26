import type { Metadata } from "next";
import type { ReactNode } from "react";
import { ThemeProvider, themeInitScript } from "@/components/ThemeProvider";
import { ToastProvider } from "@/components/ui/Toast";
import "./globals.css";

export const metadata: Metadata = {
  title: "TenderMind · 招投标符合性分析工作台",
  description:
    "TenderMind 面向中文招投标场景的智能符合性分析工作台：上传招标文件与企业材料，提取要求、匹配证据、校验规则并完成人工复核。",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeInitScript }} />
      </head>
      <body>
        <ThemeProvider>
          <ToastProvider>{children}</ToastProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}

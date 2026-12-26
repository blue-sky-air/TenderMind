import Link from "next/link";
import type { ReactNode } from "react";
import { AlertTriangle, Info, Loader2, Monitor, Moon, RefreshCw, Sun } from "lucide-react";
import { Button } from "./ui/Button";
import { useTheme } from "./ThemeProvider";

export function AppHeader({
  mode,
  subtitle = "招投标符合性核查工作台",
  right,
}: {
  mode: "api" | "demo";
  subtitle?: string;
  right?: ReactNode;
}) {
  const { theme, setTheme } = useTheme();
  return (
    <header className="sticky top-0 z-40 border-b border-line/80 bg-canvas/85 backdrop-blur-xl">
      <div className="mx-auto flex max-w-[1440px] items-center justify-between gap-4 px-4 py-3 sm:px-6 lg:px-8">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            href="/"
            className="grid size-9 shrink-0 place-items-center rounded-xl border border-accent/40 bg-gradient-to-br from-accent/25 to-accent/5 font-mono text-sm font-bold tracking-tight text-accent-strong shadow-[0_0_24px_-10px_rgba(139,140,248,0.9)] transition-colors hover:border-accent/70"
            aria-label="返回项目列表"
          >
            TM
          </Link>
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-sm font-semibold tracking-wide text-ink">
              <Link href="/" className="transition-colors hover:text-accent-strong">
                TenderMind
              </Link>
            </div>
            <div className="truncate text-xs text-ink-faint">{subtitle}</div>
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center justify-end gap-2">
          {right}
          <label className="inline-flex items-center gap-2 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs text-ink-muted">
            {theme === "light" ? (
              <Sun className="size-3.5" aria-hidden="true" />
            ) : theme === "dark" ? (
              <Moon className="size-3.5" aria-hidden="true" />
            ) : (
              <Monitor className="size-3.5" aria-hidden="true" />
            )}
            <span className="sr-only">颜色主题</span>
            <select
              aria-label="颜色主题"
              value={theme}
              onChange={(event) => setTheme(event.target.value as "light" | "dark" | "system")}
              className="max-w-[76px] cursor-pointer bg-transparent text-xs text-ink outline-none"
            >
              <option value="system">跟随系统</option>
              <option value="light">浅色模式</option>
              <option value="dark">深色模式</option>
            </select>
          </label>
          {mode === "demo" ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-warn/35 bg-warn/10 px-2.5 py-1 text-xs font-medium text-warn">
              <span aria-hidden="true" className="size-1.5 rounded-full bg-warn" />
              <span className="hidden sm:inline">演示模式 · 示例数据</span>
              <span className="sm:hidden">演示模式</span>
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-ok/30 bg-ok/10 px-2.5 py-1 text-xs font-medium text-ok">
              <span aria-hidden="true" className="size-1.5 rounded-full bg-ok" />
              <span className="hidden sm:inline">实时 API 模式</span>
              <span className="sm:hidden">实时模式</span>
            </span>
          )}
        </div>
      </div>
    </header>
  );
}

export function DemoModeBanner() {
  return (
    <div
      role="note"
      aria-label="Fixture 演示模式边界"
      className="flex items-start gap-3 rounded-xl border border-warn/30 bg-warn/[0.06] px-4 py-3 text-sm leading-relaxed text-ink-muted"
    >
      <span
        className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-lg border border-warn/40 bg-warn/10 text-warn"
        aria-hidden="true"
      >
        <Info className="size-3.5" />
      </span>
      <p>
        <strong className="font-semibold text-warn">
          Fixture 演示模式，未执行真实 AI 分析。
        </strong>{" "}
        当前展示的是共享契约合成示例数据，项目、企业、证书编号与日期均为虚构；页面不会请求后端。仅显式设置{" "}
        <code className="rounded bg-warn/10 px-1 py-0.5 font-mono text-xs text-warn">
          NEXT_PUBLIC_DEMO_MODE=true
        </code>{" "}
        时启用，人工复核等操作仅更新本地状态，不持久化。
      </p>
    </div>
  );
}

export function LoadingPanel({ message = "正在加载…" }: { message?: string }) {
  return (
    <div
      role="status"
      className="flex flex-col items-center justify-center rounded-2xl border border-line bg-surface px-5 py-12 text-center text-sm text-ink-muted"
    >
      <Loader2 className="size-6 animate-spin text-accent" aria-hidden="true" />
      <p className="mt-3">{message}</p>
    </div>
  );
}

export function ErrorPanel({
  title = "请求失败",
  code,
  message,
  onRetry,
  retryLabel = "重试",
  children,
}: {
  title?: string;
  code?: string | null;
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
  children?: ReactNode;
}) {
  return (
    <div
      role="alert"
      className="rounded-2xl border border-risk/35 bg-risk/[0.06] px-5 py-5 text-sm text-ink-muted"
    >
      <div className="flex flex-wrap items-center gap-2">
        <AlertTriangle className="size-4 text-risk" aria-hidden="true" />
        <span className="font-semibold text-risk">{title}</span>
        {code ? (
          <code className="rounded-md border border-risk/30 bg-risk/10 px-1.5 py-0.5 font-mono text-xs text-risk">
            {code}
          </code>
        ) : null}
      </div>
      <p className="mt-2 leading-relaxed">{message}</p>
      <p className="mt-2 text-xs text-ink-faint">
        请确认后端服务可用后重试；系统不会自动切换到演示数据来冒充成功。
      </p>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        {onRetry ? (
          <Button variant="outline" size="sm" onClick={onRetry}>
            <RefreshCw className="size-3.5" aria-hidden="true" />
            {retryLabel}
          </Button>
        ) : null}
        {children}
      </div>
    </div>
  );
}

export function SiteFooter() {
  return (
    <footer className="mt-10 space-y-4 border-t border-line/70 py-6 text-xs leading-relaxed text-ink-faint">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span>TenderMind · 招投标符合性分析工作台</span>
        <span>AI 辅助分析，所有结论均需人工复核</span>
      </div>
      <section
        aria-label="MinerU 使用署名"
        className="rounded-xl border border-line bg-surface/60 px-4 py-3"
      >
        <div className="font-medium text-ink-muted">关于与开源署名</div>
        <p className="mt-1">
          文档解析可选使用{" "}
          <a
            href="https://github.com/opendatalab/MinerU"
            target="_blank"
            rel="noreferrer"
            className="text-accent-strong underline decoration-accent/40 underline-offset-2 transition-colors hover:text-ink"
          >
            MinerU
          </a>
          （OpenDataLab 开源项目）处理扫描件或复杂版面 PDF。MinerU 采用{" "}
          <code className="font-mono">LicenseRef-MinerU-Open-Source-License</code>
          （Apache-2.0 及附加条款）；按照其附加条款，基于 MinerU 向第三方提供在线服务时，须在产品界面或公开文档显著位置标明使用了
          MinerU。本前端不内置 MinerU SDK 或本地模型权重，仅在文档显式允许外部处理后由后端调用远程解析服务。
        </p>
      </section>
    </footer>
  );
}

import Link from "next/link";
import type { ReactNode } from "react";

export function AppHeader({
  mode,
  subtitle = "招投标符合性核查 · Phase 1 证据工作台",
  right,
}: {
  mode: "api" | "demo";
  subtitle?: string;
  right?: ReactNode;
}) {
  return (
    <header className="sticky top-0 z-30 border-b border-line/70 bg-abyss-950/85 backdrop-blur-xl">
      <div className="mx-auto flex max-w-[1440px] items-center justify-between gap-4 px-4 py-3 sm:px-6 lg:px-8">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            href="/"
            className="grid size-9 shrink-0 place-items-center rounded-lg border border-signal/40 bg-signal/10 font-mono text-sm font-bold text-signal"
            aria-label="返回项目列表"
          >
            TM
          </Link>
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-sm font-semibold tracking-wide text-mist-100">
              <Link href="/" className="hover:text-signal">
                TenderMind
              </Link>
              <span className="hidden whitespace-nowrap rounded border border-line px-1.5 py-0.5 font-mono text-[10px] font-normal text-mist-500 sm:inline">
                P1-04
              </span>
            </div>
            <div className="truncate text-[11px] text-mist-500">{subtitle}</div>
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center justify-end gap-2">
          {right}
          {mode === "demo" ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-warn/35 bg-warn/10 px-2.5 py-1 text-[11px] font-medium text-warn">
              <span aria-hidden="true">!</span>
              <span className="hidden sm:inline">Fixture 演示模式 · 未执行真实分析</span>
              <span className="sm:hidden">Fixture 演示</span>
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-signal/35 bg-signal/10 px-2.5 py-1 text-[11px] font-medium text-signal">
              <span aria-hidden="true">●</span>
              <span className="hidden sm:inline">真实 API 模式 · 请求后端服务</span>
              <span className="sm:hidden">真实 API</span>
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
      className="flex items-start gap-3 rounded-xl border border-warn/30 bg-warn/5 px-4 py-3 text-sm leading-relaxed text-mist-300"
    >
      <span
        className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border border-warn/40 bg-warn/10 font-mono text-xs text-warn"
        aria-hidden="true"
      >
        !
      </span>
      <p>
        <strong className="font-semibold text-warn">
          Fixture 演示模式，未执行真实 AI 分析。
        </strong>{" "}
        当前数据来自 P1-00 共享契约示例（contracts/examples/complete_analysis.json），项目、企业、证书编号与日期均为合成演示数据。仅显式设置{" "}
        <code className="font-mono text-xs text-warn">NEXT_PUBLIC_DEMO_MODE=true</code>{" "}
        时启用；页面不会请求后端，人工复核仅更新本地状态，不持久化。
      </p>
    </div>
  );
}

export function LoadingPanel({ message = "正在加载…" }: { message?: string }) {
  return (
    <div
      role="status"
      className="rounded-2xl border border-line bg-abyss-900/70 px-5 py-10 text-center text-sm text-mist-300"
    >
      <div className="mx-auto h-6 w-6 animate-spin rounded-full border-2 border-line border-t-signal" aria-hidden="true" />
      <p className="mt-3">{message}</p>
    </div>
  );
}

export function ErrorPanel({
  title = "请求失败",
  code,
  message,
  onRetry,
  children,
}: {
  title?: string;
  code?: string | null;
  message: string;
  onRetry?: () => void;
  children?: ReactNode;
}) {
  return (
    <div
      role="alert"
      className="rounded-2xl border border-risk/35 bg-risk/5 px-5 py-5 text-sm text-mist-300"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold text-risk">{title}</span>
        {code ? (
          <code className="rounded border border-risk/30 bg-risk/10 px-1.5 py-0.5 font-mono text-[11px] text-risk">
            {code}
          </code>
        ) : null}
      </div>
      <p className="mt-2 leading-relaxed">{message}</p>
      <p className="mt-2 text-xs text-mist-500">
        默认模式不会自动切换到 Fixture 或 Mock 冒充成功；请确认后端可用后重试。
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {onRetry ? (
          <button
            type="button"
            onClick={onRetry}
            className="rounded-lg border border-signal/40 bg-signal/10 px-3 py-1.5 text-xs font-medium text-signal transition hover:bg-signal/15"
          >
            重试
          </button>
        ) : null}
        {children}
      </div>
    </div>
  );
}

export function SiteFooter() {
  return (
    <footer className="mt-8 space-y-4 border-t border-line/60 py-5 text-[11px] leading-relaxed text-mist-500">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span>TenderMind · Phase 1 真实数据垂直闭环与证据工作台</span>
        <span className="font-mono">PDF 高亮 / 完整 PDF Viewer 属于 Phase 2，未在 Phase 1 实现</span>
      </div>
      <section
        aria-label="MinerU 使用署名"
        className="rounded-xl border border-line/70 bg-abyss-950/35 px-4 py-3"
      >
        <div className="font-medium text-mist-300">关于与开源署名</div>
        <p className="mt-1">
          文档解析可选使用{" "}
          <a
            href="https://github.com/opendatalab/MinerU"
            target="_blank"
            rel="noreferrer"
            className="text-signal underline decoration-signal/40 underline-offset-2 hover:text-mist-100"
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

import Link from "next/link";
import { ArrowRight, Github, Sparkles, Zap, FileText, Terminal, Cpu, Shield, Clock } from "lucide-react";
import { cn } from "@/lib/utils";

/* ====================================================================
   ⚠️  MOCKUP NOTICE
   This is an exploratory prototype. Numbers, creators and progress are
   fictional, used only to validate the visual language before wiring
   the real DCE-001 CLI backend.
   ==================================================================== */

const features = [
  {
    icon: Sparkles,
    title: "解析主页",
    description: "粘贴一条抖音博主主页链接,工具自动从公开接口获取当前可访问的全部视频元数据。",
    detail: "支持 sec_uid / share URL",
  },
  {
    icon: Cpu,
    title: "本地转写",
    description: "下载音频后用 faster-whisper 在本地转写为简体中文,断网可跑,Cookie 不上传。",
    detail: "faster-whisper · tiny → turbo",
  },
  {
    icon: FileText,
    title: "Markdown 输出",
    description: "每条视频生成一份连续正文 Markdown,自动汇总任务索引,可直接进入个人知识库。",
    detail: "简体中文 · OpenCC 简转",
  },
];

const steps = [
  {
    n: "01",
    title: "粘贴链接",
    body: "把博主主页链接丢进工作台,可选 5 / 10 / 50 / 100 / 全部,或自定义 N。",
  },
  {
    n: "02",
    title: "看进度",
    body: "实时查看每一阶段的耗时与日志,失败单条不阻断整批,可断点续传。",
  },
  {
    n: "03",
    title: "读 Markdown",
    body: "浏览器内直接读转写正文,或打开 output/<sec_uid>/ 下的本地文件。",
  },
];

export default function Page() {
  return (
    <main className="relative min-h-screen overflow-hidden">
      {/* Background layers */}
      <div className="pointer-events-none absolute inset-0 grid-bg" aria-hidden />
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[640px] bg-grid-fade" aria-hidden />

      {/* ========================== NAV ========================== */}
      <nav className="sticky top-0 z-50 border-b border-border-subtle bg-bg-base/70 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-6">
          <Link href="/" className="group flex items-center gap-3">
            <div className="grid h-8 w-8 place-items-center rounded-md border border-border-default bg-bg-surface transition-colors group-hover:border-accent/60">
              <span className="font-mono text-[13px] font-semibold text-accent">D</span>
            </div>
            <div className="flex items-baseline gap-2">
              <span className="font-mono text-sm font-semibold tracking-tight text-fg-primary">
                DCE-001
              </span>
              <span className="hidden font-mono text-[11px] text-fg-tertiary sm:inline">
                douyin-content-extraction
              </span>
            </div>
          </Link>

          <div className="flex items-center gap-1 sm:gap-2">
            <Link
              href="#features"
              className="hidden rounded-md px-3 py-1.5 text-sm text-fg-secondary transition-colors hover:text-fg-primary md:inline-block"
            >
              功能
            </Link>
            <Link
              href="#how"
              className="hidden rounded-md px-3 py-1.5 text-sm text-fg-secondary transition-colors hover:text-fg-primary md:inline-block"
            >
              流程
            </Link>
            <a
              href="#"
              className="hidden items-center gap-1.5 rounded-md px-3 py-1.5 text-sm text-fg-secondary transition-colors hover:text-fg-primary sm:inline-flex"
              aria-label="GitHub"
            >
              <Github className="h-4 w-4" />
            </a>
            <Link
              href="/app"
              className={cn(
                "group inline-flex items-center gap-1.5 rounded-md border border-border-default bg-bg-surface px-3 py-1.5",
                "text-sm font-medium text-fg-primary transition-all",
                "hover:border-accent/60 hover:bg-accent-muted hover:text-accent"
              )}
            >
              打开工作台
              <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
            </Link>
          </div>
        </div>
      </nav>

      {/* ========================== HERO ========================== */}
      <section className="relative mx-auto max-w-7xl px-6 pb-24 pt-16 sm:pt-24 lg:pb-32 lg:pt-32">
        <div className="grid grid-cols-1 gap-12 lg:grid-cols-12 lg:gap-8">
          {/* Left: copy */}
          <div className="lg:col-span-7">
            <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-border-default bg-bg-surface/60 px-3 py-1 text-xs text-fg-secondary">
              <span className="relative flex h-1.5 w-1.5">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-accent opacity-75" />
                <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-accent" />
              </span>
              <span className="font-mono">DCE-001-A04</span>
              <span className="text-fg-tertiary">·</span>
              <span>全新工作台</span>
            </div>

            <h1 className="font-mono text-4xl font-semibold leading-[1.05] tracking-tight text-fg-primary sm:text-5xl lg:text-[64px]">
              把抖音主页
              <br />
              <span className="text-accent">一键转成</span>
              <br />
              Markdown 逐字稿
            </h1>

            <p className="mt-6 max-w-xl text-pretty text-base leading-relaxed text-fg-secondary sm:text-lg">
              粘贴一个博主主页链接,本地下载音频、用 faster-whisper 转写、生成简体中文
              Markdown 文档——全程不离开浏览器,不需要敲命令。
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link
                href="/app"
                className={cn(
                  "group inline-flex h-11 items-center gap-2 rounded-md bg-accent px-5 text-sm font-semibold text-fg-inverse",
                  "transition-all hover:bg-accent-hover hover:shadow-[0_0_24px_-6px_rgba(94,234,212,0.5)]"
                )}
              >
                打开工作台
                <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
              </Link>
              <a
                href="#"
                className="inline-flex h-11 items-center gap-2 rounded-md border border-border-default bg-bg-surface px-5 text-sm font-medium text-fg-primary transition-colors hover:border-border-strong"
              >
                <Github className="h-4 w-4" />
                在 GitHub 查看
              </a>
            </div>

            <div className="mt-10 flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-fg-tertiary">
              <div className="flex items-center gap-1.5">
                <Shield className="h-3.5 w-3.5 text-success" />
                <span>Cookie 仅存本地 .env</span>
              </div>
              <div className="flex items-center gap-1.5">
                <Zap className="h-3.5 w-3.5 text-accent" />
                <span>GPU 加速可选</span>
              </div>
              <div className="flex items-center gap-1.5">
                <Clock className="h-3.5 w-3.5 text-fg-tertiary" />
                <span>5 条视频 ≈ 2 分钟</span>
              </div>
            </div>
          </div>

          {/* Right: mock terminal — the memorable detail */}
          <div className="lg:col-span-5">
            <MockTerminal />
          </div>
        </div>
      </section>

      {/* ========================== FEATURES ========================== */}
      <section id="features" className="relative border-t border-border-subtle">
        <div className="mx-auto max-w-7xl px-6 py-24">
          <div className="mb-12 max-w-2xl">
            <div className="mb-3 font-mono text-xs uppercase tracking-widest text-accent">
              features
            </div>
            <h2 className="text-3xl font-semibold tracking-tight sm:text-4xl">
              三件事,把视频变成可读文本
            </h2>
            <p className="mt-3 text-pretty text-fg-secondary">
              DCE-001 不做摘要、不做观点提炼、也不替你判断内容好坏——它只负责把视频
              里说的每一个字,变成你可以搜索、引用、归档的简体中文。
            </p>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {features.map((f) => (
              <div
                key={f.title}
                className={cn(
                  "group relative overflow-hidden rounded-lg border border-border-subtle bg-bg-surface p-6",
                  "transition-all hover:border-border-default hover:bg-bg-raised"
                )}
              >
                <div className="mb-4 inline-flex h-9 w-9 items-center justify-center rounded-md border border-border-default bg-bg-base text-accent">
                  <f.icon className="h-4 w-4" />
                </div>
                <h3 className="text-lg font-semibold tracking-tight">{f.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-fg-secondary">
                  {f.description}
                </p>
                <div className="mt-6 font-mono text-[11px] text-fg-tertiary">
                  {f.detail}
                </div>
                <div
                  className="pointer-events-none absolute -right-12 -top-12 h-32 w-32 rounded-full bg-accent/0 blur-2xl transition-all group-hover:bg-accent/10"
                  aria-hidden
                />
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ========================== HOW IT WORKS ========================== */}
      <section id="how" className="relative border-t border-border-subtle bg-bg-base">
        <div className="mx-auto max-w-7xl px-6 py-24">
          <div className="mb-12 max-w-2xl">
            <div className="mb-3 font-mono text-xs uppercase tracking-widest text-accent">
              how it works
            </div>
            <h2 className="text-3xl font-semibold tracking-tight sm:text-4xl">
              三步,从链接到正文
            </h2>
          </div>

          <div className="grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-border-subtle bg-border-subtle md:grid-cols-3">
            {steps.map((s) => (
              <div
                key={s.n}
                className="relative bg-bg-surface p-8 transition-colors hover:bg-bg-raised"
              >
                <div className="font-mono text-3xl font-semibold text-accent/80">
                  {s.n}
                </div>
                <h3 className="mt-4 text-xl font-semibold tracking-tight">
                  {s.title}
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-fg-secondary">
                  {s.body}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ========================== CTA BAND ========================== */}
      <section className="relative border-t border-border-subtle">
        <div className="mx-auto max-w-7xl px-6 py-24">
          <div className="relative overflow-hidden rounded-xl border border-border-default bg-gradient-to-br from-bg-surface via-bg-surface to-bg-raised p-10 sm:p-16">
            <div
              className="pointer-events-none absolute -right-32 -top-32 h-64 w-64 rounded-full bg-accent/10 blur-3xl"
              aria-hidden
            />
            <div
              className="pointer-events-none absolute -bottom-32 -left-32 h-64 w-64 rounded-full bg-accent/5 blur-3xl"
              aria-hidden
            />
            <div className="relative grid grid-cols-1 items-center gap-8 lg:grid-cols-2">
              <div>
                <div className="mb-3 font-mono text-xs uppercase tracking-widest text-accent">
                  ready
                </div>
                <h2 className="text-3xl font-semibold tracking-tight sm:text-4xl">
                  试试把第一条链接丢进去
                </h2>
                <p className="mt-3 max-w-md text-pretty text-fg-secondary">
                  工作台里粘贴链接,选 5 条,等两分钟,你就会在浏览器里看到第一条
                  Markdown 全文。
                </p>
              </div>
              <div className="flex flex-col gap-3 sm:flex-row lg:justify-end">
                <Link
                  href="/app"
                  className={cn(
                    "group inline-flex h-12 items-center justify-center gap-2 rounded-md bg-accent px-6",
                    "text-sm font-semibold text-fg-inverse transition-all",
                    "hover:bg-accent-hover hover:shadow-[0_0_24px_-6px_rgba(94,234,212,0.5)]"
                  )}
                >
                  <Terminal className="h-4 w-4" />
                  打开工作台
                  <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
                </Link>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ========================== FOOTER ========================== */}
      <footer className="border-t border-border-subtle">
        <div className="mx-auto max-w-7xl px-6 py-12">
          <div className="flex flex-col items-start justify-between gap-6 sm:flex-row sm:items-center">
            <div className="flex items-center gap-3">
              <div className="grid h-7 w-7 place-items-center rounded-md border border-border-default bg-bg-surface">
                <span className="font-mono text-xs font-semibold text-accent">D</span>
              </div>
              <div>
                <div className="font-mono text-sm font-semibold text-fg-primary">
                  DCE-001
                </div>
                <div className="text-xs text-fg-tertiary">
                  个人项目 · 抖音内容提取 · v0.4.0
                </div>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-fg-tertiary">
              <span>只处理公开可访问内容</span>
              <span className="text-fg-tertiary/50">·</span>
              <span>遵守平台规则</span>
              <span className="text-fg-tertiary/50">·</span>
              <span>Cookie 不入前端</span>
            </div>
          </div>
          <div className="mt-6 border-t border-border-subtle pt-6 font-mono text-[11px] text-fg-tertiary">
            // mockup · visual preview before CLI wiring
          </div>
        </div>
      </footer>
    </main>
  );
}

/* ====================================================================
   MockTerminal — the memorable detail
   A simulated live-progress view of one extraction job.
   ==================================================================== */
function MockTerminal() {
  const lines = [
    { t: "$ dce-001 run --url https://www.douyin.com/user/...", muted: true },
    { t: "→ 正在解析博主标识: MS4wLjABAAAA...", ok: true },
    { t: "→ 发现 24 个可访问视频 · 限制 5 条" },
    { t: "  [1/5] 下载音频 · 8.2 MB · 2.1s", ok: true },
    { t: "  [1/5] 转写中 · faster-whisper / turbo / cuda", working: true },
    { t: "  [1/5] ✓ 生成 Markdown · 1,243 字 · 4.6s", ok: true },
  ];

  return (
    <div className="relative">
      {/* glow */}
      <div
        className="pointer-events-none absolute -inset-4 rounded-2xl bg-accent/10 blur-2xl"
        aria-hidden
      />
      <div
        className={cn(
          "relative overflow-hidden rounded-xl border border-border-default bg-bg-surface",
          "shadow-[0_24px_64px_-24px_rgba(0,0,0,0.6)]"
        )}
      >
        {/* window chrome */}
        <div className="flex items-center justify-between border-b border-border-subtle bg-bg-raised/60 px-4 py-2.5">
          <div className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#FF5F57]" />
            <span className="h-2.5 w-2.5 rounded-full bg-[#FEBC2E]" />
            <span className="h-2.5 w-2.5 rounded-full bg-[#28C840]" />
          </div>
          <div className="font-mono text-[11px] text-fg-tertiary">
            ~/dce-001 · task #a1f2
          </div>
          <div className="w-12" />
        </div>

        {/* body */}
        <div className="space-y-1.5 p-5 font-mono text-[12.5px] leading-relaxed scrollbar-thin">
          {lines.map((l, i) => (
            <div
              key={i}
              className={cn(
                "flex items-start gap-2",
                l.muted && "text-fg-tertiary",
                l.ok && "text-fg-primary",
                l.working && "text-accent"
              )}
            >
              <span className="select-none text-fg-tertiary">›</span>
              <span className="flex-1">
                {l.t}
                {l.working && (
                  <span className="ml-2 inline-block h-3 w-1.5 translate-y-0.5 animate-blink bg-accent" />
                )}
              </span>
            </div>
          ))}

          {/* progress bar */}
          <div className="pt-2">
            <div className="mb-1.5 flex items-center justify-between text-[11px] text-fg-tertiary">
              <span>progress</span>
              <span>1 / 5 · 20%</span>
            </div>
            <div className="h-1 overflow-hidden rounded-full bg-bg-base">
              <div
                className="h-full w-[20%] rounded-full bg-gradient-to-r from-accent/60 to-accent"
                style={{ animation: "fadeUp 1.2s ease-out both" }}
              />
            </div>
          </div>
        </div>

        {/* footer strip */}
        <div className="flex items-center justify-between border-t border-border-subtle bg-bg-raised/40 px-4 py-2 font-mono text-[11px]">
          <div className="flex items-center gap-3 text-fg-tertiary">
            <span className="flex items-center gap-1.5">
              <span className="h-1.5 w-1.5 animate-pulse-slow rounded-full bg-accent" />
              <span>live</span>
            </span>
            <span>cuda · int8_float16</span>
            <span className="hidden sm:inline">model: turbo</span>
          </div>
          <div className="text-fg-tertiary">↑ 1.2 MB/s</div>
        </div>
      </div>
    </div>
  );
}

import type { Metadata } from "next";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import "./globals.css";

export const metadata: Metadata = {
  title: "DCE-001 · 抖音内容提取工作台",
  description:
    "粘贴一个抖音博主主页链接,自动获取全部可访问视频,转写为简体中文 Markdown 文档。",
  metadataBase: new URL("http://localhost:3000"),
  openGraph: {
    title: "DCE-001 · 抖音内容提取工作台",
    description: "把抖音博主主页一键转成可检索的 Markdown 逐字稿。",
    type: "website",
  },
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html
      lang="zh-CN"
      className={`${GeistSans.variable} ${GeistMono.variable}`}
      suppressHydrationWarning
    >
      <body className="font-sans antialiased bg-bg-base text-fg-primary min-h-screen">
        {children}
      </body>
    </html>
  );
}

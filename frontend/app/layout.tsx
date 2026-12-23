import type { Metadata, Viewport } from "next";
import { Nav } from "@/components/Nav";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI 台股量化研究（模擬交易）",
  description: "模擬交易研究系統。所有績效皆為模擬，非真實投資成績。",
};
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-Hant-TW">
      <body>
        <Nav />
        <div className="sim-banner" role="note">
          模擬交易：不連接任何券商、不使用真實資金；績效皆為模擬並已扣除手續費、證交稅與滑價。
          行情為官方收盤後日資料（非即時），收盤後決策、隔一交易日開盤成交。
        </div>
        <main>{children}</main>
      </body>
    </html>
  );
}

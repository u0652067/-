"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

export const PAGES = [
  { href: "/", label: "總覽", en: "Dashboard" },
  { href: "/live", label: "模擬交易", en: "Live Trading" },
  { href: "/portfolio", label: "持倉與績效", en: "Portfolio" },
  { href: "/strategies", label: "策略中心", en: "Strategy Center" },
  { href: "/learning", label: "AI 學習中心", en: "AI Learning Center" },
  { href: "/scanner", label: "選股掃描", en: "Stock Scanner" },
  { href: "/settings", label: "設定", en: "Settings" },
];

export function Nav() {
  const path = usePathname();
  return (
    <nav className="nav" aria-label="主選單">
      <div className="brand">AI 台股量化<span className="badge">模擬</span></div>
      <ul>
        {PAGES.map((p) => (
          <li key={p.href}>
            <Link href={p.href} className={path === p.href ? "active" : ""} title={p.en}>{p.label}</Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

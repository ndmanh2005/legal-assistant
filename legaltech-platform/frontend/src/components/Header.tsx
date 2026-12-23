"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Scale, ArrowUpRight } from "lucide-react";
export default function Header() {
  const path = usePathname();
  return (
    <header className="header">
      <div className="shell header-inner">
        <Link href="/" className="brand">
          <span className="brand-mark">
            <Scale size={24} />
          </span>
          Pháp Điển<span className="brand-dot">.</span>
        </Link>
        <nav aria-label="Điều hướng chính">
          <Link className={path === "/" ? "active" : ""} href="/">
            Tổng quan
          </Link>
          <Link
            className={
              path.startsWith("/search") || path.startsWith("/documents")
                ? "active"
                : ""
            }
            href="/search"
          >
            Thư viện pháp luật
          </Link>
          <Link
            className={path === "/assistant" ? "active" : ""}
            href="/assistant"
          >
            Trợ lý pháp lý <ArrowUpRight size={14} />
          </Link>
        </nav>
        <span className="demo-pill">LORA LOCAL</span>
      </div>
    </header>
  );
}

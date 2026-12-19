"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

const SunIcon = (
  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.6">
    <circle cx="12" cy="12" r="4" />
    <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
  </svg>
);
const MoonIcon = (
  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.6">
    <path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5Z" />
  </svg>
);

const LINKS = [
  { href: "/", label: "App" },
  { href: "/docs", label: "API Docs" },
];

/** Top navigation shared by every page: brand, page links, theme toggle. */
export default function Topbar() {
  const pathname = usePathname();
  // The theme lives on <html data-theme> (set before paint by the script in layout.tsx).
  // This component only READS it on mount - it never writes a default - so navigating
  // between pages (each mounts a new Topbar) keeps whatever theme is active.
  const [theme, setTheme] = useState<"light" | "dark">("light");

  useEffect(() => {
    setTheme(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
  }, []);

  function toggleTheme() {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    setTheme(next);
    try {
      localStorage.setItem("theme", next);
    } catch {}
  }

  return (
    <header className="topbar">
      <div className="topbar-inner">
        <Link href="/" className="brand">
          PAGE PICKER <span className="brand-rule" />
        </Link>
        <div className="topbar-right">
          <nav className="nav">
            {LINKS.map((l) => (
              <Link
                key={l.href}
                href={l.href}
                className={`nav-link${pathname === l.href ? " active" : ""}`}
                aria-current={pathname === l.href ? "page" : undefined}
              >
                {l.label}
              </Link>
            ))}
          </nav>
          <span className="tagline">PDF → RELEVANT PAGES</span>
          <button className="icon-btn round" onClick={toggleTheme} aria-label="Toggle theme">
            {theme === "dark" ? MoonIcon : SunIcon}
          </button>
        </div>
      </div>
    </header>
  );
}

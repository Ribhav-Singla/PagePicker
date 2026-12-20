import type { Metadata } from "next";
import { Inter_Tight, JetBrains_Mono } from "next/font/google";
import "./globals.css";

const sans = Inter_Tight({ subsets: ["latin"], variable: "--font-sans" });
const mono = JetBrains_Mono({ subsets: ["latin"], variable: "--font-mono" });

export const metadata: Metadata = {
  metadataBase: new URL("https://pagepicker.vercel.app"),
  title: "Page Picker",
  description: "Cut a PDF down to the pages that hold the fields in your schema.",
  verification: {
    google: "-1sJ_LNur8nLpcPspCb6nNOQ0h-gVu_rWH-IO4isb7c",
  },
};

// Set the theme before paint so there is no light/dark flash: the saved choice, else the
// system preference. Topbar reads it from <html data-theme> and the toggle updates it.
const themeScript = `try{var t=localStorage.getItem("theme");if(t!=="dark"&&t!=="light")t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";document.documentElement.dataset.theme=t}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body>{children}</body>
    </html>
  );
}

"use client";

import { useState } from "react";

/** A dark code panel with a title bar and a copy button. */
export default function CodeBlock({ title, code }: { title: string; code: string }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 1400);
    } catch {}
  }

  return (
    <div className="code-block">
      <div className="code-block-head">
        <span>{title}</span>
        <button className="code-copy" onClick={copy} aria-label={`Copy ${title}`}>
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre>
        <code>{code}</code>
      </pre>
    </div>
  );
}

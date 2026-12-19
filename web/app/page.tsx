"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import defaultSchema from "./defaultSchema.json";
import Hero from "@/components/Hero";
import Topbar from "@/components/Topbar";

type PageScore = { page: number; kept: boolean; fields_found: string[] };
type Report = {
  source_pdf: string;
  total_pages: number;
  selected_pages: number[];
  concepts_found: Record<string, string[]>;
  concepts_not_found: Record<string, string[]>;
  pages: PageScore[];
};
type Result = {
  fileName: string;
  url: string;
  sizeBytes: number;
  originalSizeBytes: number;
  report: Report;
  markdown: { fileName: string; url: string; sizeBytes: number; text: string } | null;
  timings: {
    totalMs: number; // click -> PDF ready in the browser
    serverMs: number | null; // request handled by the API route
    pipelineMs: number | null; // Python pipeline only
    markdownMs: number | null; // PDF -> Markdown conversion (when asked for)
  };
};

function formatDuration(ms: number) {
  if (ms < 1000) return `${Math.round(ms)} ms`;
  const s = ms / 1000;
  if (s < 60) return `${s.toFixed(1)}s`;
  return `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
}

const DEFAULT_SCHEMA = JSON.stringify(defaultSchema, null, 2);
const MAX_CHARS = 20_000;

/* ------------------------------------------------------------------ helpers */

function formatBytes(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

function validateSchema(text: string): { ok: true; value: object } | { ok: false; error: string } {
  if (!text.trim()) return { ok: false, error: "Empty schema" };
  try {
    const value = JSON.parse(text);
    if (!value || typeof value !== "object" || Array.isArray(value)) {
      return { ok: false, error: "Must be a JSON object" };
    }
    if (Object.keys(value).length === 0) return { ok: false, error: "Schema has no fields" };
    return { ok: true, value };
  } catch (e) {
    const msg = e instanceof Error ? e.message.replace(/^JSON\.parse: /, "") : "Invalid JSON";
    return { ok: false, error: msg.length > 48 ? "Invalid JSON" : msg };
  }
}

function leafPaths(node: unknown, prefix = ""): string[] {
  if (Array.isArray(node)) return node.length ? leafPaths(node[0], `${prefix}[]`) : [prefix];
  if (node && typeof node === "object") {
    return Object.entries(node).flatMap(([k, v]) => leafPaths(v, prefix ? `${prefix}.${k}` : k));
  }
  return [prefix];
}

function escapeHtml(s: string) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

const TOKEN = /"(?:\\.|[^"\\])*"(\s*:)?|\b(?:true|false|null)\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|[{}[\],:]/g;

function highlightJson(src: string) {
  let out = "";
  let last = 0;
  for (const m of src.matchAll(TOKEN)) {
    const i = m.index ?? 0;
    out += escapeHtml(src.slice(last, i));
    const tok = m[0];
    let cls = "tk-punct";
    if (tok.startsWith('"')) cls = m[1] ? "tk-key" : "tk-str";
    else if (/^[\d-]/.test(tok)) cls = "tk-num";
    else if (/^[a-z]/.test(tok)) cls = "tk-lit";
    if (cls === "tk-key") {
      const keyPart = tok.slice(0, tok.length - m[1]!.length);
      out += `<span class="tk-key">${escapeHtml(keyPart)}</span><span class="tk-punct">${escapeHtml(m[1]!)}</span>`;
    } else {
      out += `<span class="${cls}">${escapeHtml(tok)}</span>`;
    }
    last = i + tok.length;
  }
  return out + escapeHtml(src.slice(last)) + "\n";
}

function base64ToBlob(b64: string, type: string) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new Blob([bytes], { type });
}

/* -------------------------------------------------------------------- icons */

const Icon = {
  upload: (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.6">
      <path d="M7 18a4.5 4.5 0 0 1-.6-8.96A6 6 0 0 1 18 8.5a4 4 0 0 1-.5 7.97" />
      <path d="M12 12v8M9 15l3-3 3 3" />
    </svg>
  ),
  file: (
    <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.6">
      <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
      <path d="M14 3v5h5M9 13h6M9 17h4" />
    </svg>
  ),
  play: (
    <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor">
      <path d="M7 4.5v15l12.5-7.5z" />
    </svg>
  ),
  eye: (
    <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.6">
      <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  ),
  reset: (
    <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M3 12a9 9 0 1 0 3-6.7L3 8" />
      <path d="M3 3v5h5" />
    </svg>
  ),
  copy: (
    <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.6">
      <rect x="8" y="8" width="12" height="12" rx="2" />
      <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" />
    </svg>
  ),
  check: (
    <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M5 12.5l4.5 4.5L19 7.5" />
    </svg>
  ),
  x: (
    <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M6 6l12 12M18 6L6 18" />
    </svg>
  ),
  download: (
    <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M12 4v11M7 10l5 5 5-5M5 20h14" />
    </svg>
  ),
};

/* --------------------------------------------------------------------- page */

export default function Home() {
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [schemaText, setSchemaText] = useState(DEFAULT_SCHEMA);
  const [showFields, setShowFields] = useState(false);
  const [copied, setCopied] = useState(false);
  const [minFields, setMinFields] = useState(3);
  const [wantMarkdown, setWantMarkdown] = useState(false);
  const [running, setRunning] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<{ message: string; detail?: string } | null>(null);
  const [result, setResult] = useState<Result | null>(null);

  const inputRef = useRef<HTMLInputElement>(null);
  const resultRef = useRef<HTMLElement>(null);

  const validation = useMemo(() => validateSchema(schemaText), [schemaText]);
  const fields = useMemo(() => (validation.ok ? leafPaths(validation.value) : []), [validation]);
  const lineCount = schemaText.split("\n").length;
  const highlighted = useMemo(() => highlightJson(schemaText), [schemaText]);

  useEffect(() => {
    if (!running) return;
    const start = Date.now();
    setElapsed(0);
    const id = setInterval(() => setElapsed(Date.now() - start), 100);
    return () => clearInterval(id);
  }, [running]);

  useEffect(() => () => {
    if (result) URL.revokeObjectURL(result.url);
    if (result?.markdown) URL.revokeObjectURL(result.markdown.url);
  }, [result]);

  function pickFile(f: File | undefined | null) {
    if (!f) return;
    if (!f.name.toLowerCase().endsWith(".pdf") && f.type !== "application/pdf") {
      setError({ message: "Only PDF files are supported." });
      return;
    }
    setError(null);
    setResult(null);
    setFile(f);
  }

  function formatSchema() {
    if (validation.ok) setSchemaText(JSON.stringify(validation.value, null, 2));
  }

  async function copySchema() {
    try {
      await navigator.clipboard.writeText(schemaText);
      setCopied(true);
      setTimeout(() => setCopied(false), 1400);
    } catch {}
  }

  async function run() {
    if (!file || !validation.ok || running) return;
    setRunning(true);
    setError(null);
    setResult(null);
    try {
      const body = new FormData();
      body.append("pdf", file);
      body.append("schema", JSON.stringify(validation.value));
      body.append("minFields", String(minFields));
      body.append("markdown", String(wantMarkdown));
      const t0 = performance.now();
      const res = await fetch("/api/process", { method: "POST", body });
      const data = await res.json().catch(() => null);
      if (!res.ok || !data) {
        setError({
          message:
            data?.error ??
            (res.status === 413
              ? "The PDF is too large for the server (the hosted version accepts up to about 4 MB)."
              : `Request failed (${res.status})`),
          detail: [data?.detail, `Failed after ${formatDuration(performance.now() - t0)}`]
            .filter(Boolean)
            .join("\n"),
        });
        return;
      }
      const blob = base64ToBlob(data.pdf, "application/pdf");
      const mdBlob =
        typeof data.markdown === "string"
          ? new Blob([data.markdown], { type: "text/markdown;charset=utf-8" })
          : null;
      setResult({
        fileName: data.fileName,
        url: URL.createObjectURL(blob),
        sizeBytes: data.sizeBytes,
        originalSizeBytes: data.originalSizeBytes,
        report: data.report,
        markdown: mdBlob
          ? {
              fileName: data.markdownFileName,
              url: URL.createObjectURL(mdBlob),
              sizeBytes: mdBlob.size,
              text: data.markdown,
            }
          : null,
        timings: {
          totalMs: performance.now() - t0,
          serverMs: data.timings?.serverMs ?? null,
          pipelineMs: data.timings?.pipelineMs ?? null,
          markdownMs: data.timings?.markdownMs ?? null,
        },
      });
      requestAnimationFrame(() => resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
    } catch (e) {
      setError({ message: e instanceof Error ? e.message : "Network error" });
    } finally {
      setRunning(false);
    }
  }

  const canRun = !!file && validation.ok && !running;

  return (
    <>
      <Topbar />

      <main className="container">
        <Hero />

        <section className="grid">
          {/* 01 SOURCE PDF ------------------------------------------------ */}
          <div className="card card-source">
            <div className="card-head">
              <h2>
                <span className="step">01</span> SOURCE PDF
              </h2>
              <span className="meta">
                {Icon.file} PDF ONLY
              </span>
            </div>

            {!file ? (
              <div
                className={`dropzone${dragging ? " dragging" : ""}`}
                role="button"
                tabIndex={0}
                onClick={() => inputRef.current?.click()}
                onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && inputRef.current?.click()}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragging(false);
                  pickFile(e.dataTransfer.files?.[0]);
                }}
              >
                <span className="upload-icon">{Icon.upload}</span>
                <strong>Drop your PDF here or click to upload</strong>
                <span className="hint">One document at a time · PDF only</span>
              </div>
            ) : (
              <div className="file-chip">
                <span className="file-badge">PDF</span>
                <div className="file-info">
                  <strong title={file.name}>{file.name}</strong>
                  <span>{formatBytes(file.size)}</span>
                </div>
                <button
                  className="icon-btn"
                  onClick={() => {
                    setFile(null);
                    setResult(null);
                  }}
                  aria-label="Remove file"
                  disabled={running}
                >
                  {Icon.x}
                </button>
              </div>
            )}
            <input
              ref={inputRef}
              type="file"
              accept="application/pdf,.pdf"
              hidden
              onChange={(e) => {
                pickFile(e.target.files?.[0]);
                e.target.value = "";
              }}
            />

            <div className="setting">
              <div>
                <label htmlFor="minFields">Strictness</label>
                <p>Keep a page when at least this many schema fields appear on it.</p>
              </div>
              <div className="stepper">
                <button onClick={() => setMinFields((v) => Math.max(1, v - 1))} disabled={running} aria-label="Less strict">−</button>
                <output id="minFields">{minFields}</output>
                <button onClick={() => setMinFields((v) => Math.min(10, v + 1))} disabled={running} aria-label="More strict">+</button>
              </div>
            </div>

            <div className="setting setting-tight">
              <div>
                <label htmlFor="wantMarkdown">Markdown</label>
                <p>Also get the kept pages as a .md file (text and tables).</p>
              </div>
              <button
                id="wantMarkdown"
                type="button"
                role="switch"
                aria-checked={wantMarkdown}
                className={`switch${wantMarkdown ? " on" : ""}`}
                onClick={() => setWantMarkdown((v) => !v)}
                disabled={running}
              >
                <span className="switch-knob" />
              </button>
            </div>

            <button className="run-btn" onClick={run} disabled={!canRun}>
              {running ? (
                <>
                  <span className="spinner" /> Analysing…{" "}
                  <span className="timer">{(elapsed / 1000).toFixed(1)}s</span>
                </>
              ) : (
                <>
                  {Icon.play} Run analysis
                </>
              )}
            </button>
            {!running && (!file || !validation.ok) && (
              <p className="run-hint">
                {!file ? "Upload a PDF to start." : "Fix the schema to continue."}
              </p>
            )}
            {error && (
              <div className="error" role="alert">
                <strong>{error.message}</strong>
                {error.detail && <pre>{error.detail}</pre>}
              </div>
            )}
          </div>

          {/* 02 EXTRACTION SCHEMA ---------------------------------------- */}
          <div className="card card-schema">
            <div className="card-head">
              <h2>
                <span className="step">02</span> EXTRACTION SCHEMA{" "}
                <span className={`count${schemaText.length > MAX_CHARS ? " over" : ""}`}>
                  ({schemaText.length.toLocaleString()}/{MAX_CHARS.toLocaleString()})
                </span>
              </h2>
              <div className="tools">
                <span className={`status ${validation.ok ? "ok" : "bad"}`} title={validation.ok ? "" : validation.error}>
                  <i /> {validation.ok ? "VALID SCHEMA" : validation.error.toUpperCase()}
                </span>
                <button
                  className={`tool${showFields ? " active" : ""}`}
                  onClick={() => setShowFields((v) => !v)}
                  title="Preview fields"
                  aria-pressed={showFields}
                  disabled={!validation.ok}
                >
                  {Icon.eye}
                </button>
                <button className="tool" onClick={formatSchema} disabled={!validation.ok}>
                  {"{ }"} FORMAT
                </button>
                <button className="tool" onClick={() => setSchemaText(DEFAULT_SCHEMA)}>
                  {Icon.reset} RESET
                </button>
              </div>
            </div>

            {showFields && validation.ok ? (
              <div className="editor fields-view">
                <div className="fields-title">{fields.length} fields</div>
                <ul>
                  {fields.map((f) => (
                    <li key={f}>{f}</li>
                  ))}
                </ul>
              </div>
            ) : (
              <div className="editor">
                <button className="copy-btn" onClick={copySchema} aria-label="Copy schema">
                  {copied ? Icon.check : Icon.copy}
                </button>
                <div className="editor-scroll">
                  <div className="gutter" aria-hidden>
                    {Array.from({ length: lineCount }, (_, i) => (
                      <span key={i}>{i + 1}</span>
                    ))}
                  </div>
                  <div className="code-area">
                    <pre aria-hidden dangerouslySetInnerHTML={{ __html: highlighted }} />
                    <textarea
                      value={schemaText}
                      onChange={(e) => setSchemaText(e.target.value)}
                      spellCheck={false}
                      wrap="off"
                      aria-label="Extraction schema JSON"
                      onKeyDown={(e) => {
                        if (e.key === "Tab") {
                          e.preventDefault();
                          const t = e.currentTarget;
                          const { selectionStart: s, selectionEnd: end } = t;
                          const next = schemaText.slice(0, s) + "  " + schemaText.slice(end);
                          setSchemaText(next);
                          requestAnimationFrame(() => t.setSelectionRange(s + 2, s + 2));
                        }
                      }}
                    />
                  </div>
                </div>
              </div>
            )}
          </div>
        </section>

        {/* 03 RESULT ------------------------------------------------------ */}
        {result && <ResultCard result={result} innerRef={resultRef} />}
      </main>

      <footer className="footer">Schema-driven</footer>
    </>
  );
}

function TimingBreakdown({ timings }: { timings: Result["timings"] }) {
  const { totalMs, serverMs, pipelineMs, markdownMs } = timings;
  if (serverMs == null || pipelineMs == null) return null;

  const md = markdownMs ?? 0;
  const parts = [
    { key: "pipeline", label: "Pipeline", ms: pipelineMs },
    ...(markdownMs != null ? [{ key: "markdown", label: "Markdown", ms: md }] : []),
    { key: "server", label: "Server overhead", ms: Math.max(0, serverMs - pipelineMs - md) },
    { key: "transfer", label: "Upload & download", ms: Math.max(0, totalMs - serverMs) },
  ];

  return (
    <div className="timing">
      <div className="timing-head">
        <h3>Time taken</h3>
        <span className="timing-total">{formatDuration(totalMs)}</span>
      </div>
      <div className="timing-bar" role="img" aria-label="Time breakdown">
        {parts.map((p) => (
          <span
            key={p.key}
            className={`seg seg-${p.key}`}
            style={{ width: `${(p.ms / totalMs) * 100}%` }}
            title={`${p.label}: ${formatDuration(p.ms)}`}
          />
        ))}
      </div>
      <ul className="timing-legend">
        {parts.map((p) => (
          <li key={p.key}>
            <i className={`dot seg-${p.key}`} />
            {p.label}
            <b>{formatDuration(p.ms)}</b>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ----------------------------------------------------------- markdown view */

// Inline **bold** only: the converter emits nothing else inline.
function inline(text: string): React.ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") && part.length > 4 ? (
      <strong key={i}>{part.slice(2, -2)}</strong>
    ) : (
      part
    ),
  );
}

const tableCells = (line: string) =>
  line.trim().replace(/^\|/, "").replace(/\|$/, "").split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));

// Renders the subset of Markdown that pdf_to_markdown.py produces:
// #/##/### headings, paragraphs, **bold** and pipe tables. Built as React
// elements (no innerHTML), so text from the PDF is never treated as HTML.
function renderMarkdown(md: string): React.ReactNode[] {
  const lines = md.split("\n");
  const out: React.ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const heading = /^(#{1,6})\s+(.*)$/.exec(line);
    if (!line.trim()) {
      i++;
    } else if (heading) {
      const level = Math.min(heading[1].length + 1, 6);
      const Tag = `h${level}` as "h2";
      out.push(<Tag key={i}>{inline(heading[2])}</Tag>);
      i++;
    } else if (line.trim().startsWith("|")) {
      const rows: string[][] = [];
      let header: string[] | null = null;
      const start = i;
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        const cells = tableCells(lines[i]);
        if (cells.every((c) => /^:?-{2,}:?$/.test(c))) header = rows.pop() ?? null;
        else rows.push(cells);
        i++;
      }
      out.push(
        <div className="md-table" key={start}>
          <table>
            {header && (
              <thead>
                <tr>{header.map((c, j) => <th key={j}>{inline(c)}</th>)}</tr>
              </thead>
            )}
            <tbody>
              {rows.map((row, r) => (
                <tr key={r}>{row.map((c, j) => <td key={j}>{inline(c)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
    } else {
      const start = i;
      const para: string[] = [];
      while (i < lines.length && lines[i].trim() && !/^#{1,6}\s/.test(lines[i]) && !lines[i].trim().startsWith("|")) {
        para.push(lines[i]);
        i++;
      }
      out.push(<p key={start}>{inline(para.join(" "))}</p>);
    }
  }
  return out;
}

function MarkdownPanel({ markdown }: { markdown: NonNullable<Result["markdown"]> }) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<"preview" | "raw">("preview");
  const [copied, setCopied] = useState(false);
  const rendered = useMemo(() => (open ? renderMarkdown(markdown.text) : null), [open, markdown.text]);
  const lineCount = useMemo(() => markdown.text.split("\n").length, [markdown.text]);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(markdown.text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard blocked: nothing to do */
    }
  };

  return (
    <div className={`md-panel${open ? " open" : ""}`}>
      <button className="md-toggle" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <span className="md-chevron" aria-hidden>▸</span>
        <span className="md-title">Markdown</span>
        <span className="md-meta">
          {markdown.fileName} · {lineCount} lines · {formatBytes(markdown.sizeBytes)}
        </span>
      </button>
      {open && (
        <div className="md-body">
          <div className="md-tools">
            <div className="md-tabs" role="tablist">
              <button role="tab" aria-selected={view === "preview"} className={view === "preview" ? "active" : ""} onClick={() => setView("preview")}>
                Preview
              </button>
              <button role="tab" aria-selected={view === "raw"} className={view === "raw" ? "active" : ""} onClick={() => setView("raw")}>
                Raw
              </button>
            </div>
            <button className="tool" onClick={copy}>
              {copied ? Icon.check : Icon.copy} {copied ? "COPIED" : "COPY"}
            </button>
          </div>
          {view === "preview" ? (
            <div className="md-preview">{rendered}</div>
          ) : (
            <pre className="md-raw">{markdown.text}</pre>
          )}
        </div>
      )}
    </div>
  );
}

function ResultCard({ result, innerRef }: { result: Result; innerRef: React.Ref<HTMLElement> }) {
  const { report } = result;
  const kept = report.selected_pages.length;
  const pct = Math.round((1 - kept / report.total_pages) * 100);
  // Used by the hidden page-scores / fields section below.
  // const maxScore = Math.max(1, ...report.pages.map((p) => p.fields_found.length));
  // const found = Object.keys(report.concepts_found);
  // const missing = Object.keys(report.concepts_not_found);

  return (
    <section className="card result" ref={innerRef}>
      <div className="card-head">
        <h2>
          <span className="step">03</span> RELEVANT PAGES
        </h2>
        <span className="meta">{report.source_pdf}</span>
      </div>

      <div className="result-top">
        <div className="stats">
          <div className="stat">
            <span className="stat-num">{report.total_pages}</span>
            <span className="stat-label">pages in</span>
          </div>
          <span className="arrow">→</span>
          <div className="stat">
            <span className="stat-num accent">{kept}</span>
            <span className="stat-label">pages out</span>
          </div>
          <div className="stat">
            <span className="stat-num">{pct}%</span>
            <span className="stat-label">removed</span>
          </div>
          <div className="stat">
            <span className="stat-num">{formatDuration(result.timings.totalMs)}</span>
            <span className="stat-label">total time</span>
          </div>
        </div>
        <div className="downloads">
          <a className="run-btn download" href={result.url} download={result.fileName}>
            {Icon.download} Download {result.fileName}
            <span className="size">{formatBytes(result.sizeBytes)}</span>
          </a>
          {result.markdown && (
            <a className="run-btn download secondary" href={result.markdown.url} download={result.markdown.fileName}>
              {Icon.download} Download {result.markdown.fileName}
              <span className="size">{formatBytes(result.markdown.sizeBytes)}</span>
            </a>
          )}
        </div>
      </div>

      <TimingBreakdown timings={result.timings} />

      {result.markdown && <MarkdownPanel markdown={result.markdown} />}

      {/* Hidden for now: page scores and found / not-found fields.
      <div className="result-grid">
        <div>
          <h3>Page scores</h3>
          <p className="sub">Candidate pages after the section filter. Kept pages are highlighted.</p>
          <ul className="bars">
            {report.pages.map((p) => (
              <li key={p.page} className={p.kept ? "kept" : ""} title={p.fields_found.join(", ") || "no fields"}>
                <span className="bar-label">p{p.page}</span>
                <span className="bar-track">
                  <span className="bar-fill" style={{ width: `${(p.fields_found.length / maxScore) * 100}%` }} />
                </span>
                <span className="bar-num">{p.fields_found.length}</span>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <h3>Fields found ({found.length})</h3>
          <div className="chips">
            {found.map((c) => (
              <span key={c} className="chip ok" title={report.concepts_found[c].join("\n")}>
                {c}
              </span>
            ))}
          </div>
          <h3 className="gap">Not found on kept pages ({missing.length})</h3>
          <div className="chips">
            {missing.length === 0 && <span className="sub">Every field was found.</span>}
            {missing.map((c) => (
              <span key={c} className="chip miss" title={report.concepts_not_found[c].join("\n")}>
                {c}
              </span>
            ))}
          </div>
        </div>
      </div>
      */}
    </section>
  );
}

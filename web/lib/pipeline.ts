// Shared runner for the Python pipeline (relevant_pages_pipeline.py), used by the web
// UI route (/api/process) and the public API (/api/v1/relevant-pages).
import { spawn } from "node:child_process";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";

// The Python pipeline lives one folder up from this app (override with env vars).
const PIPELINE_DIR = process.env.PIPELINE_DIR ?? path.resolve(process.cwd(), "..");
const PYTHON_BIN =
  process.env.PYTHON_BIN ??
  path.join(
    PIPELINE_DIR,
    process.platform === "win32" ? "venv/Scripts/python.exe" : "venv/bin/python",
  );
const SCRIPT = path.join(PIPELINE_DIR, "relevant_pages_pipeline.py");

export const MAX_PDF_BYTES = 50 * 1024 * 1024;
export const MAX_SCHEMA_CHARS = 20_000;
const TIMEOUT_MS = 5 * 60 * 1000;

export type Report = {
  source_pdf: string;
  schema: string;
  total_pages: number;
  selected_pages: number[];
  skipped_sections: string[];
  concepts_found: Record<string, string[]>;
  concepts_not_found: Record<string, string[]>;
  pages: { page: number; kept: boolean; fields_found: string[]; labels: Record<string, string> }[];
};

export type PipelineInput = {
  pdf: unknown; // a File from the form
  schemaText: unknown; // JSON text
  minFields?: unknown;
  aliasesText?: unknown; // optional JSON text: {"PlanID": ["UIN"]}
};

export type PipelineResult = {
  fileName: string;
  pdfBytes: Buffer;
  originalSizeBytes: number;
  report: Report;
  timings: { pipelineMs: number; serverMs: number };
};

/** A failure with an HTTP status, a short message and optional detail. */
export class PipelineError extends Error {
  constructor(
    message: string,
    public status = 400,
    public detail?: string,
  ) {
    super(message);
  }
}

function parseJsonObject(text: unknown, what: "schema" | "aliases", required: boolean) {
  if (text === null || text === undefined || (typeof text === "string" && !text.trim())) {
    if (required) throw new PipelineError("Add an extraction schema.");
    return undefined;
  }
  const label = `The ${what}`;
  if (typeof text !== "string") throw new PipelineError(`${label} must be JSON text.`);
  if (text.length > MAX_SCHEMA_CHARS) throw new PipelineError(`${label} is too long (max ${MAX_SCHEMA_CHARS} chars).`, 413);
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    throw new PipelineError(`${label} is not valid JSON.`);
  }
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new PipelineError(`${label} must be a JSON object.`);
  }
  return value;
}

function runPython(args: string[]) {
  return new Promise<{ code: number | null; stdout: string; stderr: string }>((resolve) => {
    const child = spawn(/*turbopackIgnore: true*/ PYTHON_BIN, args, {
      cwd: PIPELINE_DIR,
      env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" },
      windowsHide: true,
    });
    let stdout = "";
    let stderr = "";
    const timer = setTimeout(() => child.kill(), TIMEOUT_MS);
    child.stdout.on("data", (d) => (stdout += d));
    child.stderr.on("data", (d) => (stderr += d));
    child.on("error", (err) => {
      clearTimeout(timer);
      resolve({ code: -1, stdout, stderr: `${stderr}\n${err.message}` });
    });
    child.on("close", (code) => {
      clearTimeout(timer);
      resolve({ code, stdout, stderr });
    });
  });
}

/** Validate the inputs, run the pipeline, return the trimmed PDF and its report.
 *  Throws PipelineError for bad input (4xx) or a pipeline failure (500). */
export async function runPipeline(input: PipelineInput): Promise<PipelineResult> {
  const { pdf } = input;
  if (!(pdf instanceof File)) throw new PipelineError("Attach a PDF file.");
  if (!pdf.name.toLowerCase().endsWith(".pdf")) throw new PipelineError("Only PDF files are supported.", 415);
  if (pdf.size === 0) throw new PipelineError("The PDF is empty.");
  if (pdf.size > MAX_PDF_BYTES) throw new PipelineError("The PDF is larger than 50 MB.", 413);

  const schema = parseJsonObject(input.schemaText, "schema", true);
  const aliases = parseJsonObject(input.aliasesText, "aliases", false);
  const minFields = Math.min(10, Math.max(1, Number(input.minFields ?? 3) || 3));

  const bytes = Buffer.from(await pdf.arrayBuffer());
  if (bytes.subarray(0, 5).toString("latin1") !== "%PDF-") {
    throw new PipelineError("That file does not look like a PDF.", 415);
  }

  const startedAt = performance.now();
  const work = await mkdtemp(path.join(os.tmpdir(), "page-picker-"));
  try {
    const inPdf = path.join(work, "input.pdf");
    const inSchema = path.join(work, "schema.json");
    const outPdf = path.join(work, "relevant.pdf");
    const outReport = path.join(work, "relevant_report.json");

    await writeFile(inPdf, bytes);
    await writeFile(inSchema, JSON.stringify(schema), "utf-8");
    const args = [SCRIPT, inPdf, inSchema, "--out", outPdf, "--min-fields", String(minFields)];
    if (aliases) {
      const inAliases = path.join(work, "aliases.json");
      await writeFile(inAliases, JSON.stringify(aliases), "utf-8");
      args.push("--aliases", inAliases);
    }

    const pipelineStart = performance.now();
    const { code, stdout, stderr } = await runPython(args);
    const pipelineMs = Math.round(performance.now() - pipelineStart);

    if (code !== 0) {
      console.error("[pipeline] failed", { code, stdout, stderr });
      throw new PipelineError(
        "The pipeline failed on this PDF.",
        500,
        stderr.trim().split("\n").slice(-3).join("\n"),
      );
    }

    const [pdfBytes, reportText] = await Promise.all([
      readFile(outPdf),
      readFile(outReport, "utf-8"),
    ]);
    const report = JSON.parse(reportText) as Report;
    report.source_pdf = pdf.name;

    const base = pdf.name.replace(/\.pdf$/i, "").replace(/[^\w\- ]+/g, "_") || "document";
    return {
      fileName: `${base}_relevant.pdf`,
      pdfBytes,
      originalSizeBytes: bytes.length,
      report,
      timings: { pipelineMs, serverMs: Math.round(performance.now() - startedAt) },
    };
  } finally {
    await rm(work, { recursive: true, force: true });
  }
}

import { spawn } from "node:child_process";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 300;

// The Python pipeline lives one folder up from this app (override with env vars).
const PIPELINE_DIR = process.env.PIPELINE_DIR ?? path.resolve(process.cwd(), "..");
const PYTHON_BIN =
  process.env.PYTHON_BIN ??
  path.join(
    PIPELINE_DIR,
    process.platform === "win32" ? "venv/Scripts/python.exe" : "venv/bin/python",
  );
const SCRIPT = path.join(PIPELINE_DIR, "relevant_pages_pipeline.py");

const MAX_PDF_BYTES = 50 * 1024 * 1024;
const MAX_SCHEMA_CHARS = 20_000;
const TIMEOUT_MS = 5 * 60 * 1000;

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

function fail(message: string, status = 400, detail?: string) {
  return Response.json({ error: message, detail }, { status });
}

export async function POST(request: Request) {
  let form: FormData;
  try {
    form = await request.formData();
  } catch {
    return fail("Expected a multipart form upload.");
  }

  const pdf = form.get("pdf");
  const schemaText = form.get("schema");
  const minFields = Math.min(10, Math.max(1, Number(form.get("minFields") ?? 3) || 3));

  if (!(pdf instanceof File)) return fail("Attach a PDF file.");
  if (!pdf.name.toLowerCase().endsWith(".pdf")) return fail("Only PDF files are supported.");
  if (pdf.size === 0) return fail("The PDF is empty.");
  if (pdf.size > MAX_PDF_BYTES) return fail("The PDF is larger than 50 MB.");

  if (typeof schemaText !== "string" || !schemaText.trim()) return fail("Add an extraction schema.");
  if (schemaText.length > MAX_SCHEMA_CHARS) return fail("The schema is too long.");
  let schema: unknown;
  try {
    schema = JSON.parse(schemaText);
  } catch {
    return fail("The schema is not valid JSON.");
  }
  if (!schema || typeof schema !== "object" || Array.isArray(schema)) {
    return fail("The schema must be a JSON object.");
  }

  const bytes = Buffer.from(await pdf.arrayBuffer());
  if (bytes.subarray(0, 5).toString("latin1") !== "%PDF-") {
    return fail("That file does not look like a PDF.");
  }

  const startedAt = performance.now();
  const work = await mkdtemp(path.join(os.tmpdir(), "schema-extract-"));
  try {
    const inPdf = path.join(work, "input.pdf");
    const inSchema = path.join(work, "schema.json");
    const outPdf = path.join(work, "relevant.pdf");
    const outReport = path.join(work, "relevant_report.json");

    await writeFile(inPdf, bytes);
    await writeFile(inSchema, JSON.stringify(schema), "utf-8");

    const pipelineStart = performance.now();
    const { code, stdout, stderr } = await runPython([
      SCRIPT,
      inPdf,
      inSchema,
      "--out",
      outPdf,
      "--min-fields",
      String(minFields),
    ]);
    const pipelineMs = Math.round(performance.now() - pipelineStart);

    if (code !== 0) {
      console.error("[process] pipeline failed", { code, stdout, stderr });
      return fail("The pipeline failed on this PDF.", 500, stderr.trim().split("\n").slice(-3).join("\n"));
    }

    const [outBytes, reportText] = await Promise.all([
      readFile(outPdf),
      readFile(outReport, "utf-8"),
    ]);
    const report = JSON.parse(reportText);
    report.source_pdf = pdf.name;

    const base = pdf.name.replace(/\.pdf$/i, "").replace(/[^\w\- ]+/g, "_") || "document";
    return Response.json({
      fileName: `${base}_relevant.pdf`,
      pdf: outBytes.toString("base64"),
      sizeBytes: outBytes.length,
      originalSizeBytes: bytes.length,
      timings: {
        pipelineMs,
        serverMs: Math.round(performance.now() - startedAt),
      },
      report,
    });
  } finally {
    await rm(work, { recursive: true, force: true });
  }
}

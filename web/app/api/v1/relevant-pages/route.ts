// Public API: POST a PDF + extraction schema, get back a PDF with only the relevant pages.
//
//   curl -X POST http://localhost:3000/api/v1/relevant-pages \
//        -F "file=@policy.pdf" -F "schema=@schema.json" -o policy_relevant.pdf
//
// Full reference: the /docs page, GET /api/v1/relevant-pages, or web/API.md.
import { MAX_PDF_BYTES, MAX_SCHEMA_CHARS, PipelineError, runPipeline } from "@/lib/pipeline";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 300;

// Which browser origins may call the API (CORS). Default: any.
const CORS_ORIGIN = process.env.PAGE_PICKER_CORS_ORIGIN ?? "*";

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": CORS_ORIGIN,
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
  "Access-Control-Expose-Headers":
    "Content-Disposition, X-Total-Pages, X-Selected-Pages, X-Fields-Found, X-Fields-Not-Found, X-Processing-Ms",
};

function error(message: string, status: number, detail?: string) {
  return Response.json({ error: message, ...(detail ? { detail } : {}) }, { status, headers: CORS_HEADERS });
}

/** A form field that may be sent as text (-F "schema={...}") or as a file (-F "schema=@s.json"). */
async function textField(value: FormDataEntryValue | null) {
  if (value instanceof File) {
    if (value.size > MAX_SCHEMA_CHARS * 4) return "x".repeat(MAX_SCHEMA_CHARS + 1); // too long
    return await value.text();
  }
  return value;
}

export async function OPTIONS() {
  return new Response(null, { status: 204, headers: CORS_HEADERS });
}

export async function GET() {
  return Response.json(
    {
      name: "Page Picker API",
      endpoint: "POST /api/v1/relevant-pages",
      description: "Send a PDF and an extraction schema; get back a PDF holding only the pages where the schema's fields appear.",
      request: {
        contentType: "multipart/form-data",
        fields: {
          file: `required. The PDF (max ${MAX_PDF_BYTES / 1024 / 1024} MB). Field name 'pdf' also accepted.`,
          schema: `required. Extraction schema as JSON text or a .json file (template JSON or JSON Schema, max ${MAX_SCHEMA_CHARS} chars).`,
          minFields: "optional, 1-10, default 3. Keep a page when at least this many schema fields appear on it.",
          aliases: 'optional. JSON of extra labels per field, e.g. {"PlanID": ["UIN"]}.',
        },
        query: {
          format: "'pdf' (default): the trimmed PDF as the body, report summary in X-* headers. 'json': JSON with the PDF base64-encoded plus the full report.",
        },
      },
      responseHeaders: {
        "X-Total-Pages": "pages in the input PDF",
        "X-Selected-Pages": "comma-separated page numbers kept, e.g. 1,3,4,6,10",
        "X-Fields-Found": "number of schema fields found on the kept pages",
        "X-Fields-Not-Found": "number of schema fields not found",
        "X-Processing-Ms": "server processing time",
      },
      errors: "JSON {error, detail?} with status 400 (bad input), 413 (too large), 415 (not a PDF), 500 (pipeline failure).",
      example: 'curl -X POST <host>/api/v1/relevant-pages -F "file=@policy.pdf" -F "schema=@schema.json" -o policy_relevant.pdf',
    },
    { headers: CORS_HEADERS },
  );
}

export async function POST(request: Request) {
  let form: FormData;
  try {
    form = await request.formData();
  } catch {
    return error("Send the request as multipart/form-data with 'file' and 'schema' fields.", 400);
  }

  const format = (new URL(request.url).searchParams.get("format") ?? "pdf").toLowerCase();
  if (format !== "pdf" && format !== "json") return error("format must be 'pdf' or 'json'.", 400);

  try {
    const result = await runPipeline({
      pdf: form.get("file") ?? form.get("pdf"),
      schemaText: await textField(form.get("schema")),
      minFields: form.get("minFields") ?? form.get("min_fields"),
      aliasesText: await textField(form.get("aliases")),
    });
    const { report } = result;

    if (format === "json") {
      return Response.json(
        {
          fileName: result.fileName,
          pdfBase64: result.pdfBytes.toString("base64"),
          sizeBytes: result.pdfBytes.length,
          originalSizeBytes: result.originalSizeBytes,
          totalPages: report.total_pages,
          selectedPages: report.selected_pages,
          fieldsFound: report.concepts_found,
          fieldsNotFound: report.concepts_not_found,
          pages: report.pages,
          timings: result.timings,
        },
        { headers: CORS_HEADERS },
      );
    }

    return new Response(new Uint8Array(result.pdfBytes), {
      status: 200,
      headers: {
        ...CORS_HEADERS,
        "Content-Type": "application/pdf",
        "Content-Length": String(result.pdfBytes.length),
        "Content-Disposition": `attachment; filename="${result.fileName.replace(/"/g, "")}"`,
        "X-Total-Pages": String(report.total_pages),
        "X-Selected-Pages": report.selected_pages.join(","),
        "X-Fields-Found": String(Object.keys(report.concepts_found).length),
        "X-Fields-Not-Found": String(Object.keys(report.concepts_not_found).length),
        "X-Processing-Ms": String(result.timings.serverMs),
      },
    });
  } catch (e) {
    if (e instanceof PipelineError) return error(e.message, e.status, e.detail);
    console.error("[api/v1] unexpected", e);
    return error("Unexpected server error.", 500);
  }
}

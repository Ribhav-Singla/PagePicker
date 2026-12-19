// Internal route used by the web UI. Public callers should use /api/v1/relevant-pages.
import { PipelineError, runPipeline } from "@/lib/pipeline";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 300;

export async function POST(request: Request) {
  let form: FormData;
  try {
    form = await request.formData();
  } catch {
    return Response.json({ error: "Expected a multipart form upload." }, { status: 400 });
  }

  try {
    const result = await runPipeline({
      pdf: form.get("pdf"),
      schemaText: form.get("schema"),
      minFields: form.get("minFields"),
    });
    return Response.json({
      fileName: result.fileName,
      pdf: result.pdfBytes.toString("base64"),
      sizeBytes: result.pdfBytes.length,
      originalSizeBytes: result.originalSizeBytes,
      timings: result.timings,
      report: result.report,
    });
  } catch (e) {
    if (e instanceof PipelineError) {
      return Response.json({ error: e.message, detail: e.detail }, { status: e.status });
    }
    throw e;
  }
}

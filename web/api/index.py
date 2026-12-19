"""Page Picker API (Flask). Deployed by Vercel as a Python serverless function; run locally
by `npm run dev` (scripts/api-server.mjs), with Next.js forwarding /api/* to it.

Routes
    POST /api/process               used by the web UI: JSON with the PDF base64-encoded
    GET  /api/v1/relevant-pages     API reference (JSON)
    POST /api/v1/relevant-pages     public API: the trimmed PDF (?format=markdown: .md, ?format=json: JSON)
"""
import base64
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

from flask import Flask, Response, jsonify, request

# The pipeline and the vendored pageindex package live in api/_lib.
sys.path.insert(0, str(Path(__file__).resolve().parent / "_lib"))
import relevant_pages_pipeline as pipeline  # noqa: E402
from pdf_to_markdown import pdf_to_markdown  # noqa: E402

ON_VERCEL = bool(os.environ.get("VERCEL"))
# Vercel functions accept request bodies up to 4.5 MB; leave room for the form fields.
MAX_PDF_BYTES = int(4.3 * 1024 * 1024) if ON_VERCEL else 50 * 1024 * 1024
MAX_PDF_LABEL = "4.3 MB" if ON_VERCEL else "50 MB"
MAX_SCHEMA_CHARS = 20_000
CORS_ORIGIN = os.environ.get("PAGE_PICKER_CORS_ORIGIN", "*")
CORS_HEADERS = {
    "Access-Control-Allow-Origin": CORS_ORIGIN,
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Expose-Headers": "Content-Disposition, X-Total-Pages, X-Selected-Pages, "
                                     "X-Fields-Found, X-Fields-Not-Found, X-Processing-Ms",
}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_PDF_BYTES + 1024 * 1024  # PDF + form fields


class ApiError(Exception):
    def __init__(self, message, status=400, detail=None):
        super().__init__(message)
        self.message, self.status, self.detail = message, status, detail


def error_response(message, status, detail=None, cors=False):
    body = {"error": message}
    if detail:
        body["detail"] = detail
    resp = jsonify(body)
    resp.status_code = status
    if cors:
        resp.headers.update(CORS_HEADERS)
    return resp


@app.errorhandler(413)
def too_large(_):
    return error_response(f"The PDF is larger than {MAX_PDF_LABEL}.", 413, cors=True)


# --------------------------------------------------------------------------- #
# Running the pipeline
# --------------------------------------------------------------------------- #

def text_field(name):
    """A form field sent as text (-F "schema={...}") or as a file (-F "schema=@s.json")."""
    if name in request.files:
        data = request.files[name].read(MAX_SCHEMA_CHARS * 4 + 1)
        return data.decode("utf-8", errors="replace")
    return request.form.get(name)


def parse_json_object(text, what, required):
    if text is None or not str(text).strip():
        if required:
            raise ApiError("Add an extraction schema.")
        return None
    label = f"The {what}"
    if len(text) > MAX_SCHEMA_CHARS:
        raise ApiError(f"{label} is too long (max {MAX_SCHEMA_CHARS} chars).", 413)
    try:
        value = json.loads(text)
    except ValueError:
        raise ApiError(f"{label} is not valid JSON.")
    if not isinstance(value, dict):
        raise ApiError(f"{label} must be a JSON object.")
    return value


def truthy(value):
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def run_pipeline(pdf, schema_text, min_fields, aliases_text, markdown=False):
    """Validate the inputs, run the pipeline, return the trimmed PDF and its report
    (and, with markdown=True, the trimmed PDF converted to Markdown)."""
    if pdf is None or not pdf.filename:
        raise ApiError("Attach a PDF file.")
    if not pdf.filename.lower().endswith(".pdf"):
        raise ApiError("Only PDF files are supported.", 415)
    pdf_bytes = pdf.read()
    if not pdf_bytes:
        raise ApiError("The PDF is empty.")
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise ApiError(f"The PDF is larger than {MAX_PDF_LABEL}.", 413)
    if not pdf_bytes.startswith(b"%PDF-"):
        raise ApiError("That file does not look like a PDF.", 415)

    schema = parse_json_object(schema_text, "schema", True)
    aliases = parse_json_object(aliases_text, "aliases", False)
    try:
        min_fields = min(10, max(1, int(min_fields or 3)))
    except ValueError:
        min_fields = 3

    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="page-picker-") as work:
        work = Path(work)
        in_pdf, in_schema = work / "input.pdf", work / "schema.json"
        out_pdf = work / "relevant.pdf"
        in_pdf.write_bytes(pdf_bytes)
        in_schema.write_text(json.dumps(schema), encoding="utf-8")
        aliases_path = None
        if aliases:
            aliases_path = work / "aliases.json"
            aliases_path.write_text(json.dumps(aliases), encoding="utf-8")

        log = io.StringIO()
        pipeline_start = time.perf_counter()
        try:
            with contextlib.redirect_stdout(log):
                out_path, report = pipeline.run(in_pdf, in_schema, out_pdf, min_fields, aliases_path)
        except pipeline.NoRelevantPages as e:
            raise ApiError(str(e), 422,
                           "Check that the schema's field names match this document "
                           "(e.g. an invoice schema on an insurance policy finds nothing).")
        except SystemExit as e:  # the pipeline exits on input it cannot use
            raise ApiError(str(e.code) if e.code else "The schema has no fields to look for.")
        except Exception as e:
            print("[pipeline] failed:", repr(e), "\n", log.getvalue(), file=sys.stderr)
            raise ApiError("The pipeline failed on this PDF.", 500, str(e)[-300:])
        pipeline_ms = round((time.perf_counter() - pipeline_start) * 1000)
        out_bytes = Path(out_path).read_bytes()

        base = re.sub(r"[^\w\- ]+", "_", re.sub(r"\.pdf$", "", pdf.filename, flags=re.I), flags=re.A) or "document"
        md_text, markdown_ms = None, None
        if markdown:
            md_start = time.perf_counter()
            try:
                md_text = pdf_to_markdown(out_path, report["selected_pages"], title=f"{base} (relevant pages)")
            except Exception as e:
                print("[markdown] failed:", repr(e), file=sys.stderr)
                raise ApiError("Converting the kept pages to Markdown failed.", 500, str(e)[-300:])
            markdown_ms = round((time.perf_counter() - md_start) * 1000)

    report["source_pdf"] = pdf.filename
    timings = {"pipelineMs": pipeline_ms}
    if markdown_ms is not None:
        timings["markdownMs"] = markdown_ms
    timings["serverMs"] = round((time.perf_counter() - started) * 1000)
    return {
        "fileName": f"{base}_relevant.pdf",
        "markdownFileName": f"{base}_relevant.md",
        "pdf_bytes": out_bytes,
        "markdown": md_text,
        "originalSizeBytes": len(pdf_bytes),
        "report": report,
        "timings": timings,
    }


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #

@app.post("/api/process")
def process():
    """Used by the web UI."""
    try:
        r = run_pipeline(request.files.get("pdf"), request.form.get("schema"),
                         request.form.get("minFields"), None, truthy(request.form.get("markdown")))
    except ApiError as e:
        return error_response(e.message, e.status, e.detail)
    body = {
        "fileName": r["fileName"],
        "pdf": base64.b64encode(r["pdf_bytes"]).decode("ascii"),
        "sizeBytes": len(r["pdf_bytes"]),
        "originalSizeBytes": r["originalSizeBytes"],
        "timings": r["timings"],
        "report": r["report"],
    }
    if r["markdown"] is not None:
        body["markdown"] = r["markdown"]
        body["markdownFileName"] = r["markdownFileName"]
    return jsonify(body)


@app.route("/api/v1/relevant-pages", methods=["OPTIONS"])
def api_options():
    return Response(status=204, headers=CORS_HEADERS)


@app.get("/api/v1/relevant-pages")
def api_reference():
    resp = jsonify({
        "name": "Page Picker API",
        "endpoint": "POST /api/v1/relevant-pages",
        "description": "Send a PDF and an extraction schema; get back a PDF holding only the pages "
                       "where the schema's fields appear.",
        "docs": "/docs",
        "request": {
            "contentType": "multipart/form-data",
            "fields": {
                "file": f"required. The PDF (max {MAX_PDF_LABEL}). Field name 'pdf' also accepted.",
                "schema": f"required. Extraction schema as JSON text or a .json file (template JSON or "
                          f"JSON Schema, max {MAX_SCHEMA_CHARS} chars).",
                "minFields": "optional, 1-10, default 3. Keep a page when at least this many schema "
                             "fields appear on it.",
                "aliases": 'optional. JSON of extra labels per field, e.g. {"PlanID": ["UIN"]}.',
                "markdown": "optional, true/false. With format=json, also return the kept pages as Markdown.",
            },
            "query": {"format": "'pdf' (default): the trimmed PDF. 'markdown': the kept pages as a "
                                ".md file. 'json': PDF base64 + report (+ Markdown with markdown=true)."},
        },
        "errors": "JSON {error, detail?}: 400 bad input, 413 too large, 415 not a PDF, 422 no schema field found in the PDF, 500 pipeline failure.",
        "example": 'curl -X POST <host>/api/v1/relevant-pages -F "file=@policy.pdf" '
                   '-F "schema=@schema.json" -o policy_relevant.pdf',
    })
    resp.headers.update(CORS_HEADERS)
    return resp


@app.post("/api/v1/relevant-pages")
def api_relevant_pages():
    """Public API."""
    fmt = (request.args.get("format") or "pdf").lower()
    if fmt not in ("pdf", "json", "markdown", "md"):
        return error_response("format must be 'pdf', 'markdown' or 'json'.", 400, cors=True)
    want_md = fmt in ("markdown", "md") or truthy(request.form.get("markdown") or request.args.get("markdown"))
    try:
        r = run_pipeline(request.files.get("file") or request.files.get("pdf"),
                         text_field("schema"),
                         request.form.get("minFields") or request.form.get("min_fields"),
                         text_field("aliases"), want_md)
    except ApiError as e:
        return error_response(e.message, e.status, e.detail, cors=True)

    report = r["report"]
    summary = {
        "X-Total-Pages": str(report["total_pages"]),
        "X-Selected-Pages": ",".join(map(str, report["selected_pages"])),
        "X-Fields-Found": str(len(report["concepts_found"])),
        "X-Fields-Not-Found": str(len(report["concepts_not_found"])),
        "X-Processing-Ms": str(r["timings"]["serverMs"]),
    }
    if fmt in ("markdown", "md"):
        return Response(r["markdown"], status=200, mimetype="text/markdown", headers={
            **CORS_HEADERS, **summary,
            "Content-Disposition": f'attachment; filename="{r["markdownFileName"]}"',
        })
    if fmt == "json":
        body = {
            "fileName": r["fileName"],
            "pdfBase64": base64.b64encode(r["pdf_bytes"]).decode("ascii"),
            "sizeBytes": len(r["pdf_bytes"]),
            "originalSizeBytes": r["originalSizeBytes"],
            "totalPages": report["total_pages"],
            "selectedPages": report["selected_pages"],
            "fieldsFound": report["concepts_found"],
            "fieldsNotFound": report["concepts_not_found"],
            "pages": report["pages"],
            "timings": r["timings"],
        }
        if r["markdown"] is not None:
            body["markdown"] = r["markdown"]
        resp = jsonify(body)
        resp.headers.update(CORS_HEADERS)
        return resp

    return Response(r["pdf_bytes"], status=200, mimetype="application/pdf", headers={
        **CORS_HEADERS, **summary,
        "Content-Disposition": f'attachment; filename="{r["fileName"]}"',
    })


if __name__ == "__main__":  # local development: npm run dev starts this on port 5328
    app.run(host="127.0.0.1", port=int(os.environ.get("API_PORT", "5328")), threaded=True)

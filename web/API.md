# Page Picker API

Send a PDF and an extraction schema. You get back a PDF that holds only the pages where the schema's fields appear, or those same pages as Markdown.

```
POST https://pagepicker.vercel.app/api/v1/relevant-pages
```

If you run the app yourself, use its address instead (for example `http://localhost:3000`).

There is no sign-up and no key. The same reference is on the app's **API Docs** page (`/docs`), and `GET /api/v1/relevant-pages` returns it as JSON.

## Request

Send the request as `multipart/form-data`.

| Field | Required | Description |
|---|---|---|
| `file` | yes | The PDF: up to 4.3 MB on the hosted (Vercel) version, 50 MB when self-hosted. The field can also be named `pdf`. |
| `schema` | yes | The extraction schema as JSON, up to 20,000 characters. Send it as text (`-F "schema={...}"`) or as a file (`-F "schema=@schema.json"`). It can be template JSON (`{"FullName": "string"}`) or JSON Schema. |
| `minFields` | no | A number from 1 to 10. The default is 3. A page is kept when at least this many schema fields appear on it. |
| `aliases` | no | JSON of extra labels per field, sent as text or as a file. Example: `{"PlanID": ["UIN"]}`. |

| Query | Description |
|---|---|
| `format=pdf` (default) | The response body is the trimmed PDF. A summary is in the response headers listed below. |
| `format=json` | The response is JSON. It holds the PDF base64-encoded, plus the selected pages and the fields found and not found. |
| `format=markdown` | The response body is the kept pages as Markdown (`text/markdown`), one `## Page N` section per page, with tables kept as Markdown tables. The summary headers are the same as for `format=pdf`. |
| `markdown=true` | With `format=json`, adds a `markdown` field holding the Markdown of the kept pages. Can also be sent as a form field. |

## Response (`format=pdf`)

The body is the trimmed PDF, sent with `Content-Type: application/pdf` and `Content-Disposition: attachment; filename="<name>_relevant.pdf"`.

| Header | Example | Meaning |
|---|---|---|
| `X-Total-Pages` | `57` | Pages in the input PDF |
| `X-Selected-Pages` | `1,3,4,6,10` | Pages kept |
| `X-Fields-Found` | `19` | Schema fields found on the kept pages |
| `X-Fields-Not-Found` | `19` | Schema fields not found |
| `X-Processing-Ms` | `9651` | Server processing time in milliseconds |

## Response (`format=json`)

```json
{
  "fileName": "policy_relevant.pdf",
  "pdfBase64": "JVBERi0xLjcK...",
  "sizeBytes": 864259,
  "originalSizeBytes": 917515,
  "totalPages": 57,
  "selectedPages": [1, 3, 4, 6, 10],
  "fieldsFound": { "policynumber": ["PolicyDetails.PolicyNumber"] },
  "fieldsNotFound": { "panno": ["ProposerDetail.PanNo"] },
  "pages": [{ "page": 1, "kept": true, "fields_found": ["address", "mobilenumber", "policynumber"] }],
  "markdown": "# policy (relevant pages)\n\n## Page 1\n...",
  "timings": { "pipelineMs": 9345, "markdownMs": 1040, "serverMs": 10393 }
}
```

`markdown` and `timings.markdownMs` are present only when you send `markdown=true`.

## Errors

Errors are returned as JSON in the form `{"error": "...", "detail": "..."}`.

| Status | When |
|---|---|
| 400 | A field is missing, the schema is not valid JSON, or `format` has a bad value |
| 413 | The PDF is over the size limit (4.3 MB hosted, 50 MB self-hosted) or the schema is too long |
| 415 | The file is not a PDF |
| 422 | None of the schema's fields appear anywhere in the PDF (the schema does not fit this document), so there is no PDF to return |
| 500 | The pipeline failed on this PDF |

A request takes about 10–25 seconds for a 50-page PDF. Set your client's timeout to at least 5 minutes.

## Examples

**curl:** save the trimmed PDF and print the summary headers.

```bash
curl -X POST https://pagepicker.vercel.app/api/v1/relevant-pages \
  -F "file=@policy.pdf" \
  -F "schema=@schema.json" \
  -F "minFields=3" \
  -D - -o policy_relevant.pdf
```

**curl:** get the kept pages as Markdown instead of a PDF.

```bash
curl -X POST "https://pagepicker.vercel.app/api/v1/relevant-pages?format=markdown" \
  -F "file=@policy.pdf" \
  -F "schema=@schema.json" \
  -o policy_relevant.md
```

**curl:** get both the PDF (base64) and the Markdown in one JSON response.

```bash
curl -X POST "https://pagepicker.vercel.app/api/v1/relevant-pages?format=json" \
  -F "file=@policy.pdf" \
  -F "schema=@schema.json" \
  -F "markdown=true"
```

**Python (requests):**

```python
import requests

with open("policy.pdf", "rb") as pdf, open("schema.json", "rb") as schema:
    r = requests.post(
        "https://pagepicker.vercel.app/api/v1/relevant-pages",
        files={"file": pdf, "schema": schema},
        data={"minFields": "3"},
        timeout=300,
    )
r.raise_for_status()
open("policy_relevant.pdf", "wb").write(r.content)
print("kept pages:", r.headers["X-Selected-Pages"])
```

**JavaScript (fetch):**

```js
const form = new FormData();
form.append("file", pdfFile);                       // a File or Blob
form.append("schema", JSON.stringify(schema));
const res = await fetch("https://pagepicker.vercel.app/api/v1/relevant-pages?format=json", {
  method: "POST",
  body: form,
});
const data = await res.json();                      // data.selectedPages, data.pdfBase64, ...
```

## Server settings (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `PAGE_PICKER_CORS_ORIGIN` | `*` | The browser origins allowed to call the API |
| `API_PORT` | `5328` | Local only: the port of the Python API that Next.js forwards `/api/*` to |
| `PYTHON_BIN` | `../venv` Python | Local only: the Python interpreter that runs the API |

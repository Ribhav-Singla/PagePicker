# Page Picker API

Send a PDF and an extraction schema. You get back a PDF that holds only the pages where the schema's fields appear.

```
POST /api/v1/relevant-pages
```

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
  "timings": { "pipelineMs": 9345, "serverMs": 9353 }
}
```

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
curl -X POST http://localhost:3000/api/v1/relevant-pages \
  -F "file=@policy.pdf" \
  -F "schema=@schema.json" \
  -F "minFields=3" \
  -D - -o policy_relevant.pdf
```

**Python (requests):**

```python
import requests

with open("policy.pdf", "rb") as pdf, open("schema.json", "rb") as schema:
    r = requests.post(
        "http://localhost:3000/api/v1/relevant-pages",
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
const res = await fetch("http://localhost:3000/api/v1/relevant-pages?format=json", {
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

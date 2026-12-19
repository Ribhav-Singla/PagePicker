import type { Metadata } from "next";
import CodeBlock from "@/components/CodeBlock";
import Hero from "@/components/Hero";
import Topbar from "@/components/Topbar";

export const metadata: Metadata = {
  title: "Page Picker: API docs",
  description: "Call Page Picker from your own code: POST a PDF and a schema, get back only the relevant pages.",
};

const BASE = "https://pagepicker.vercel.app";
const ENDPOINT = `${BASE}/api/v1/relevant-pages`;

const SECTIONS = [
  ["quick-start", "Quick start"],
  ["request", "Request"],
  ["response", "Response"],
  ["examples", "curl examples"],
  ["errors", "Errors"],
  ["code", "Python & JavaScript"],
] as const;

const SAMPLE_SCHEMA = `{
  "PolicyDetails": {
    "PolicyNumber": "string",
    "PolicyStartDate": "string",
    "PolicyEndDate": "string",
    "SumInsured": "number",
    "Premium": "number"
  },
  "ProposerDetail": {
    "FullName": "string",
    "DateOfBirth": "string",
    "MobileNumber": "string"
  }
}`;

const QUICK_START = `curl -X POST ${ENDPOINT} \\
  -F "file=@policy.pdf" \\
  -F "schema=@schema.json" \\
  -o policy_relevant.pdf`;

const EXAMPLES: { title: string; note: string; code: string }[] = [
  {
    title: "Schema as inline text",
    note: "Pass the schema JSON directly instead of a file.",
    code: `curl -X POST ${ENDPOINT} \\
  -F "file=@invoice.pdf" \\
  -F 'schema={"InvoiceNumber":"string","InvoiceDate":"string","TotalAmount":"number"}' \\
  -o invoice_relevant.pdf`,
  },
  {
    title: "Stricter page selection",
    note: "Keep only pages where at least 5 schema fields appear (default 3, range 1-10).",
    code: `curl -X POST ${ENDPOINT} \\
  -F "file=@policy.pdf" \\
  -F "schema=@schema.json" \\
  -F "minFields=5" \\
  -o policy_relevant.pdf`,
  },
  {
    title: "See which pages were kept",
    note: "-D - prints the response headers: X-Selected-Pages, X-Total-Pages, ...",
    code: `curl -X POST ${ENDPOINT} \\
  -F "file=@policy.pdf" \\
  -F "schema=@schema.json" \\
  -D - -o policy_relevant.pdf`,
  },
  {
    title: "JSON response",
    note: "?format=json returns the PDF base64-encoded plus the full report.",
    code: `curl -X POST "${ENDPOINT}?format=json" \\
  -F "file=@policy.pdf" \\
  -F "schema=@schema.json"`,
  },
  {
    title: "Markdown of the kept pages",
    note: "?format=markdown returns the kept pages as Markdown (text, headings and tables) instead of the PDF.",
    code: `curl -X POST "${ENDPOINT}?format=markdown" \\
  -F "file=@policy.pdf" \\
  -F "schema=@schema.json" \\
  -o policy_relevant.md`,
  },
  {
    title: "PDF and Markdown in one call",
    note: "With ?format=json, add markdown=true to get the Markdown next to the base64 PDF.",
    code: `curl -X POST "${ENDPOINT}?format=json" \\
  -F "file=@policy.pdf" \\
  -F "schema=@schema.json" \\
  -F "markdown=true"`,
  },
  {
    title: "Extra labels for a field",
    note: "When a document prints a field under a name the schema doesn't use (PlanID printed as \"UIN\").",
    code: `curl -X POST ${ENDPOINT} \\
  -F "file=@policy.pdf" \\
  -F "schema=@schema.json" \\
  -F 'aliases={"PlanID":["UIN"],"DateOfEnrollment":["insured since"]}' \\
  -o policy_relevant.pdf`,
  },
];

const HEADERS_SAMPLE = `HTTP/1.1 200 OK
Content-Type: application/pdf
Content-Disposition: attachment; filename="policy_relevant.pdf"
X-Total-Pages: 57
X-Selected-Pages: 1,3,4,6,10
X-Fields-Found: 19
X-Fields-Not-Found: 19
X-Processing-Ms: 9651`;

const JSON_SAMPLE = `{
  "fileName": "policy_relevant.pdf",
  "pdfBase64": "JVBERi0xLjcK...",
  "sizeBytes": 864259,
  "originalSizeBytes": 917515,
  "totalPages": 57,
  "selectedPages": [1, 3, 4, 6, 10],
  "fieldsFound": { "policynumber": ["PolicyDetails.PolicyNumber"] },
  "fieldsNotFound": { "panno": ["ProposerDetail.PanNo"] },
  "pages": [
    { "page": 1, "kept": true, "fields_found": ["address", "mobilenumber", "policynumber"] }
  ],
  "markdown": "# policy (relevant pages)\\n\\n## Page 1\\n...",
  "timings": { "pipelineMs": 9345, "markdownMs": 1040, "serverMs": 10393 }
}`;

const ERROR_SAMPLE = `{ "error": "The schema is not valid JSON." }`;

const PYTHON = `import requests

with open("policy.pdf", "rb") as pdf, open("schema.json", "rb") as schema:
    r = requests.post(
        "${ENDPOINT}",
        files={"file": pdf, "schema": schema},
        data={"minFields": "3"},
        timeout=300,
    )

r.raise_for_status()
with open("policy_relevant.pdf", "wb") as out:
    out.write(r.content)

print("kept pages:", r.headers["X-Selected-Pages"],
      "of", r.headers["X-Total-Pages"])`;

const JAVASCRIPT = `const form = new FormData();
form.append("file", pdfFile);                  // a File or Blob
form.append("schema", JSON.stringify(schema));
form.append("minFields", "3");

const res = await fetch("${ENDPOINT}", { method: "POST", body: form });
if (!res.ok) throw new Error((await res.json()).error);

const keptPages = res.headers.get("X-Selected-Pages");   // "1,3,4,6,10"
const trimmedPdf = await res.blob();                      // application/pdf`;

export default function DocsPage() {
  return (
    <>
      <Topbar />
      <main className="container">
        <Hero />

        <div className="docs">
          <aside className="docs-toc">
            <span className="docs-toc-title">On this page</span>
            {SECTIONS.map(([id, label]) => (
              <a key={id} href={`#${id}`}>
                {label}
              </a>
            ))}
          </aside>

          <article className="docs-body">
            <div className="endpoint">
              <span className="method">POST</span>
              <code>/api/v1/relevant-pages</code>
            </div>
            <p className="docs-lead">
              Send a PDF and an extraction schema; get back a PDF holding only the pages where the
              schema&apos;s fields appear, or the same pages as Markdown. No sign-up or key needed.
              The hosted API is at <code>{BASE}</code>; if you run the app yourself, use its address
              instead.
            </p>

            {/* ---------------------------------------------------- quick start */}
            <section id="quick-start">
              <h2>Quick start</h2>
              <p>
                1. Save your schema as <code>schema.json</code>, the same JSON you paste into the
                app. Field names are matched against the labels printed in the PDF.
              </p>
              <CodeBlock title="schema.json" code={SAMPLE_SCHEMA} />
              <p>2. Upload the PDF with the schema. The trimmed PDF is written to the output file.</p>
              <CodeBlock title="curl" code={QUICK_START} />
            </section>

            {/* -------------------------------------------------------- request */}
            <section id="request">
              <h2>Request</h2>
              <p>
                <code>multipart/form-data</code> with these fields:
              </p>
              <table>
                <thead>
                  <tr>
                    <th>Field</th>
                    <th>Required</th>
                    <th>Description</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><code>file</code></td>
                    <td>yes</td>
                    <td>The PDF: up to 4.3 MB on the hosted (Vercel) version, 50 MB when self-hosted. <code>pdf</code> is accepted as the field name too.</td>
                  </tr>
                  <tr>
                    <td><code>schema</code></td>
                    <td>yes</td>
                    <td>
                      The extraction schema as JSON (max 20,000 characters): a file{" "}
                      (<code>-F &quot;schema=@schema.json&quot;</code>) or inline text. Template JSON{" "}
                      (<code>{`{"FullName": "string"}`}</code>) or JSON Schema both work.
                    </td>
                  </tr>
                  <tr>
                    <td><code>minFields</code></td>
                    <td>no</td>
                    <td>1-10, default 3. A page is kept when at least this many schema fields appear on it.</td>
                  </tr>
                  <tr>
                    <td><code>aliases</code></td>
                    <td>no</td>
                    <td>
                      JSON of extra labels per field, e.g. <code>{`{"PlanID": ["UIN"]}`}</code>, for
                      wording the field name does not contain.
                    </td>
                  </tr>
                  <tr>
                    <td><code>markdown</code></td>
                    <td>no</td>
                    <td>
                      <code>true</code> to also convert the kept pages to Markdown. Used with{" "}
                      <code>format=json</code> (adds a <code>markdown</code> field). Can also be sent
                      as a query parameter.
                    </td>
                  </tr>
                </tbody>
              </table>
              <table>
                <thead>
                  <tr>
                    <th>Query</th>
                    <th>Description</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><code>format=pdf</code></td>
                    <td>Default. The body is the trimmed PDF; a summary is in the response headers.</td>
                  </tr>
                  <tr>
                    <td><code>format=json</code></td>
                    <td>JSON with the PDF base64-encoded, the kept pages and the fields found / not found.</td>
                  </tr>
                  <tr>
                    <td><code>format=markdown</code></td>
                    <td>The body is the kept pages as Markdown (<code>text/markdown</code>), one <code>## Page N</code> section per page. Same summary headers.</td>
                  </tr>
                </tbody>
              </table>
            </section>

            {/* ------------------------------------------------------- response */}
            <section id="response">
              <h2>Response</h2>
              <p>
                By default the body is the PDF (<code>application/pdf</code>). These headers tell you
                what was kept:
              </p>
              <table>
                <thead>
                  <tr>
                    <th>Header</th>
                    <th>Meaning</th>
                  </tr>
                </thead>
                <tbody>
                  <tr><td><code>X-Total-Pages</code></td><td>Pages in the input PDF</td></tr>
                  <tr><td><code>X-Selected-Pages</code></td><td>Comma-separated page numbers kept</td></tr>
                  <tr><td><code>X-Fields-Found</code></td><td>Schema fields found on the kept pages</td></tr>
                  <tr><td><code>X-Fields-Not-Found</code></td><td>Schema fields not found</td></tr>
                  <tr><td><code>X-Processing-Ms</code></td><td>Server processing time</td></tr>
                </tbody>
              </table>
              <CodeBlock title="Response headers" code={HEADERS_SAMPLE} />
              <p>
                With <code>?format=json</code> (<code>markdown</code> appears only when you send{" "}
                <code>markdown=true</code>):
              </p>
              <CodeBlock title="JSON response" code={JSON_SAMPLE} />
              <p className="note">
                A 50-page PDF takes about 10-25 seconds. Give your client a timeout of at least 5
                minutes.
              </p>
            </section>

            {/* ------------------------------------------------------- examples */}
            <section id="examples">
              <h2>curl examples</h2>
              {EXAMPLES.map((ex) => (
                <div key={ex.title} className="example">
                  <h3>{ex.title}</h3>
                  <p>{ex.note}</p>
                  <CodeBlock title="curl" code={ex.code} />
                </div>
              ))}
            </section>

            {/* --------------------------------------------------------- errors */}
            <section id="errors">
              <h2>Errors</h2>
              <p>
                Errors come back as JSON with an <code>error</code> message (and sometimes a{" "}
                <code>detail</code>):
              </p>
              <CodeBlock title="400 Bad Request" code={ERROR_SAMPLE} />
              <table>
                <thead>
                  <tr>
                    <th>Status</th>
                    <th>When</th>
                  </tr>
                </thead>
                <tbody>
                  <tr><td><code>400</code></td><td>Missing file or schema, schema not valid JSON, bad <code>format</code></td></tr>
                  <tr><td><code>413</code></td><td>PDF over the size limit (4.3 MB hosted, 50 MB self-hosted) or schema too long</td></tr>
                  <tr><td><code>415</code></td><td>The file is not a PDF</td></tr>
                  <tr><td><code>422</code></td><td>None of the schema&apos;s fields appear anywhere in the PDF (the schema doesn&apos;t fit this document), so there is no PDF to return</td></tr>
                  <tr><td><code>500</code></td><td>The pipeline failed on this PDF</td></tr>
                </tbody>
              </table>
            </section>

            {/* ----------------------------------------------------------- code */}
            <section id="code">
              <h2>Python &amp; JavaScript</h2>
              <h3>Python (requests)</h3>
              <CodeBlock title="python" code={PYTHON} />
              <h3>JavaScript (fetch)</h3>
              <CodeBlock title="javascript" code={JAVASCRIPT} />
            </section>
          </article>
        </div>
      </main>
      <footer className="footer">Schema-driven</footer>
    </>
  );
}

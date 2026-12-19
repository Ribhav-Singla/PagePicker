// Headline, intro and the "pages filtering" animation, shared by the app and docs pages.

// Which flying pages are "relevant" (land in the output PDF).
const FLY_PAGES = [false, true, false, false, true];

export default function Hero() {
  return (
    <section className="hero">
      <div>
        <h1>
          Cut any PDF down to
          <br />
          the pages that matter.
        </h1>
        <p className="lede">
          Policies, invoices, contracts, reports: upload a PDF, describe the fields you need, and get
          back a smaller PDF holding only the pages where those fields appear. No LLM, no API key.
        </p>
      </div>
      {/* Pages leave the source PDF, pass the schema lens; relevant ones land in the
          output PDF, the rest fall away. Pure CSS loop (see "hero animation" in CSS). */}
      <div className="illustration" aria-hidden>
        <div className="stack stack-src">
          <i style={{ width: "78%" }} />
          <i style={{ width: "56%" }} />
          <i style={{ width: "68%" }} />
          <i style={{ width: "44%" }} />
          <i style={{ width: "62%" }} />
          <span className="pdf-tag">PDF</span>
          <span className="stack-label">all pages</span>
        </div>
        <div className="lens">
          <span>{"{ }"}</span>
        </div>
        <div className="stack stack-out">
          <span className="pdf-tag accent">PDF</span>
          <span className="stack-label">relevant only</span>
        </div>
        {FLY_PAGES.map((keep, i) => (
          <div
            key={i}
            className={`fly ${keep ? "keep" : "drop"}`}
            style={{ animationDelay: `${i * 1.2}s`, ["--o" as string]: `${(i % 3) * 4}px` } as React.CSSProperties}
          >
            <i style={{ width: "80%" }} />
            {keep ? <b /> : <i style={{ width: "55%" }} />}
            <i style={{ width: "66%" }} />
            <i style={{ width: "42%" }} />
          </div>
        ))}
      </div>
    </section>
  );
}

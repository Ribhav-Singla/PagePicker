"""Page Picker: PDF + extraction schema -> Markdown of only the pages relevant to the schema.

    from index import pdf_to_relevant_markdown
    md = pdf_to_relevant_markdown("policy.pdf", {"Customer": {"FullName": "string"}})

No LLM, no API key. Every PDF handle is closed before the function returns, and all
intermediate files live in a temporary folder that is deleted afterwards.
"""
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

# The pipeline and the vendored pageindex package live in _lib.
sys.path.insert(0, str(Path(__file__).resolve().parent / "_lib"))
import relevant_pages_pipeline as pipeline  # noqa: E402
from pdf_to_markdown import pdf_to_markdown  # noqa: E402

NoRelevantPages = pipeline.NoRelevantPages

__all__ = ["pdf_to_relevant_markdown", "NoRelevantPages"]


def _load_schema(schema):
    """A dict, a JSON string, or a path to a .json file -> dict."""
    if isinstance(schema, dict):
        return schema
    if isinstance(schema, Path) or (isinstance(schema, str) and not schema.lstrip().startswith("{")):
        path = Path(schema)
        if not path.is_file():
            raise FileNotFoundError(f"Schema file not found: {path}")
        schema = path.read_text(encoding="utf-8")
    try:
        value = json.loads(schema)
    except (TypeError, ValueError) as e:
        raise ValueError(f"The schema is not valid JSON: {e}") from None
    if not isinstance(value, dict):
        raise ValueError("The schema must be a JSON object.")
    return value


def pdf_to_relevant_markdown(pdf_path, schema, min_fields=3, aliases=None, use_tree=True,
                             verbose=False):
    """Return the pages of `pdf_path` that hold the schema's fields, as Markdown.

    pdf_path    path to the PDF
    schema      dict, JSON string, or path to a .json file (template JSON or JSON Schema)
    min_fields  keep a page when at least this many schema fields appear on it (default 3)
    aliases     optional dict of extra labels per field, e.g. {"PlanID": ["UIN"]}
    use_tree    False skips the PageIndex section tree (faster, less boilerplate filtering)
    verbose     True prints the pipeline's progress log

    Raises FileNotFoundError, ValueError (bad schema), NoRelevantPages (no schema field
    found anywhere in the PDF).
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    schema = _load_schema(schema)
    if aliases is not None and not isinstance(aliases, dict):
        raise ValueError("aliases must be a dict.")

    with tempfile.TemporaryDirectory(prefix="page-picker-") as work:
        work = Path(work)
        schema_path = work / "schema.json"
        schema_path.write_text(json.dumps(schema), encoding="utf-8")
        aliases_path = None
        if aliases:
            aliases_path = work / "aliases.json"
            aliases_path.write_text(json.dumps(aliases), encoding="utf-8")
        out_pdf = work / "relevant.pdf"

        log = contextlib.nullcontext() if verbose else contextlib.redirect_stdout(io.StringIO())
        try:
            with log:
                # run() closes the source PDF in a finally block; write_pdf closes the output
                _, report = pipeline.run(pdf_path, schema_path, out_pdf, min_fields,
                                         aliases_path, use_tree)
        except SystemExit as e:  # the pipeline exits on a schema without fields
            raise ValueError(str(e.code) if e.code else "The schema has no fields to look for.") from None

        # pdfplumber opens the trimmed PDF in a `with` block, so it is closed on return
        return pdf_to_markdown(out_pdf, report["selected_pages"],
                               title=f"{pdf_path.stem} (relevant pages)")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit("Usage: python index.py file.pdf schema.json [out.md]")
    md = pdf_to_relevant_markdown(sys.argv[1], sys.argv[2])
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(md, encoding="utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(md)

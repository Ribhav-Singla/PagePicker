# Page Picker

Give Page Picker a PDF and an extraction schema. It returns Markdown that contains only the pages where the schema's fields appear.

It doesn't use an LLM and doesn't need an API key. It builds field labels from your schema's own field names when it runs, so it works with any document type and any schema.

## Install

Tested with Python 3.12.

```bash
pip install -r requirements.txt
```

## Usage

```python
from index import pdf_to_relevant_markdown

schema = {
    "Customer": {"FullName": "string", "DateOfBirth": "string"},
    "Policy": {"PolicyNumber": "string", "PolicyStartDate": "string"},
}

md = pdf_to_relevant_markdown("policy.pdf", schema)
print(md)
```

Output:

```markdown
# policy (relevant pages)

## Page 2

Policy Schedule

Full Name: John Smith
...
```

Each page starts with `## Page N`, where N is the page's number in the original PDF. Tables become Markdown tables. Lines in a clearly larger font become headings. Header and footer lines that repeat on most pages are dropped.

From the command line:

```bash
python index.py policy.pdf schema.json            # prints the Markdown
python index.py policy.pdf schema.json out.md     # writes it to out.md
```

## `pdf_to_relevant_markdown(pdf_path, schema, min_fields=3, aliases=None, use_tree=True, verbose=False) -> str`

| Argument     | Description |
|--------------|-------------|
| `pdf_path`   | Path to the PDF. |
| `schema`     | The extraction schema: a `dict`, a JSON string, or a path to a `.json` file. Template JSON and JSON Schema both work. |
| `min_fields` | A page is kept when at least this many schema fields appear on it. Default 3. If no page reaches this number, the single best-matching page is returned. |
| `aliases`    | Optional dict of extra labels per field, e.g. `{"PlanID": ["UIN"]}`. |
| `use_tree`   | Set to `False` to skip the section tree. This is faster, but boilerplate sections such as terms and conditions are checked too. |
| `verbose`    | Set to `True` to print the pipeline's progress log. |

It raises these errors:

| Exception           | When |
|---------------------|------|
| `FileNotFoundError` | The PDF or the schema file doesn't exist. |
| `ValueError`        | The schema isn't valid JSON, isn't an object, or has no fields. |
| `NoRelevantPages`   | None of the schema's fields appear anywhere in the PDF, for example when you use an invoice schema on an insurance policy. Import it with `from index import NoRelevantPages`. |

```python
from index import pdf_to_relevant_markdown, NoRelevantPages

try:
    md = pdf_to_relevant_markdown("policy.pdf", "schema.json", min_fields=2)
except NoRelevantPages:
    md = None  # the schema doesn't fit this document
```

### Resources

Nothing stays open after the function returns, even when it raises an error:

- The source PDF and the trimmed PDF are both closed.
- Intermediate files go in a temporary folder that is deleted afterwards.
- No files are written next to your PDF.

You can call it repeatedly in a long-running process.

## Schemas

**Template JSON:**

```json
{ "Customer": { "FullName": "string", "DateOfBirth": "string" } }
```

**JSON Schema:**

```json
{ "type": "object", "properties": { "FullName": { "type": "string", "x-aliases": ["Insured name"] } } }
```

In JSON Schema, a property's `title` and `x-aliases` are used as extra labels. Fields with `"type": "boolean"` are not looked for.

A field counts on a page when one of its labels is followed right away by a value of the right kind. For example, a date field needs a date and a number field needs digits.

### When a document uses different wording

Sometimes a document labels a field with words that aren't in its name. For example, `PlanID` might be printed as "UIN". There are two ways to handle this:

- **For one call:** pass `aliases`, for example `{"PlanID": ["UIN"], "PolicyDetails.PolicyStartDate": ["period from"]}`.
  - A key can be a field name or a full dotted path.
  - Each value is a phrase. Start it with `re:` to use a regular expression instead.
- **For every call:** add the wording to `_lib/field_vocabulary.json`. An entry there is used only when the schema has a field with that name.

## Folder layout

```
index.py                          pdf_to_relevant_markdown()
requirements.txt
_lib/
  relevant_pages_pipeline.py      picks the relevant pages
  pdf_to_markdown.py              converts the kept pages to Markdown
  field_vocabulary.json           extra field wordings, loaded automatically
  pageindex/                      bundled PageIndex 0.8.13 (MIT), layout-only section tree
```

## License

`_lib/pageindex` is PageIndex 0.8.13 by Vectify AI, under the MIT license. See `_lib/pageindex/LICENSE` and `_lib/pageindex/VENDORED.md`.

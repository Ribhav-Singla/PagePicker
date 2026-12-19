"""PDF + extraction schema  ->  new PDF holding only the pages relevant to the schema.

No LLM, no API key.

Steps
    1. Tree      : PageIndex Flash (layout only) builds the section tree.
    2. Sections  : drop generic policy wording (numbered clauses, exclusions, terms,
                   branch lists...) using the tree titles  -> candidate pages.
    3. Pages     : score each candidate page by how many schema fields have a label
                   (and a value-looking token) on it  -> keep pages above threshold.
    4. Output    : write <name>_relevant.pdf + <name>_relevant_report.json.

Usage
    python relevant_pages_pipeline.py "Niva PC.pdf" schema.json
    python relevant_pages_pipeline.py "Niva PC.pdf" schema.json --min-fields 3 --out out.pdf
    python relevant_pages_pipeline.py            # asks for both paths
"""
import argparse
import json
import re
import sys
from pathlib import Path

import pypdfium2 as pdfium
from pageindex import page_index_flash

from filter_tree import classify, iter_nodes

# --------------------------------------------------------------------------- #
# Schema -> field labels
# --------------------------------------------------------------------------- #

# Extra wordings documents use for common field names. Keys are lower-case
# leaf names; any schema leaf not listed still gets its own split name.
SYNONYMS = {
    "dateofbirth":        [r"date\s*of\s*birth", r"\bdob\b", r"birth\s*date"],
    "fullname":           [r"\bname\b"],
    "gender":             [r"\bgender\b", r"\bsex\b"],
    "relationwithproposer": [r"relation(ship)?"],
    "dateofenrollment":   [r"enrol", r"insured\s*since", r"member\s*since", r"\(since\)",
                           r"first\s*polic(y|ies)\s*(inception|start)"],
    "suminsured":         [r"sum\s*insured", r"cover\s*amount"],
    "heightininch":       [r"\bheight\b"],
    "weightinkgs":        [r"\bweight\b(?!\s*control)"],
    "policynumber":       [r"policy\s*(no\.?|number|#)"],
    "policystartdate":    [r"commencement", r"policy\s*start", r"period\s*from", r"\bfrom\b\s*\d"],
    "policyenddate":      [r"expiry", r"policy\s*end", r"\bto\b\s*\d"],
    "policyterminyears":  [r"policy\s*(period|term|tenure)"],
    "premium":            [r"premium"],
    "noclaimbonus":       [r"no\s*claim\s*bonus", r"\bncb\b", r"cumulative\s*bonus", r"booster"],
    "planname":           [r"plan\s*name", r"product\s*name", r"plan\s*opted", r"variant"],
    "planid":             [r"plan\s*id", r"\buin\b"],
    "suppliername":       [r"insurance\s*co(mpany|\.)?\s*(ltd|limited)", r"insurer"],
    "address":            [r"address"],
    "addressline1":       [r"address"],
    "pincode":            [r"pin\s*code", r"\b\d{6}\b"],
    "mobilenumber":       [r"mobile", r"phone", r"contact\s*no"],
    "emailid":            [r"e-?mail\s*(id)?\s*[:\-]?\s*[\w.]+@"],
    "panno":              [r"\bpan\s*(no|number|card)?\s*[:\-]", r"\b[A-Z]{5}\d{4}[A-Z]\b"],
    "nomineedetails":     [r"nominee"],
    "preexistingdiseases": [r"pre[-\s]?existing\s*(disease|condition|illness)"],
    "diseasename":        [r"pre[-\s]?existing\s*(disease|condition|illness)", r"disease"],
    "portalitydetails":   [r"previous\s*(insurer|policy)", r"ported\s*from", r"portability\s*details"],
    "previousinsurername": [r"previous\s*insurer"],
}

# Fields that describe the document, not data printed in it.
META_FIELDS = {"invalidreason", "isvalidpolicydocument"}

# Leaves that are parts of one thing on the page: counted once, as their group.
CONCEPT_GROUPS = {
    "address": {"address", "addressline1", "addressline2", "addressline3",
                "city", "state", "country", "pincode"},
}

# Single words too common in any page to count as a label on their own.
WEAK_WORDS = {"name", "treatment", "date", "details", "policy", "plan", "state",
              "city", "country", "address", "id", "number"}

# Tokens that look like a filled-in value (date, amount, ID, person title).
VALUE_PATTERN = re.compile(
    r"\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}"      # date
    r"|\d{1,3}(,\d{2,3})+(\.\d+)?"            # 7,50,000 / 19,451.00
    r"|\b\d{6,}\b"                             # policy no, pincode, ID
    r"|\b(mr|ms|mrs|miss|dr)\.?\s+[a-z]",      # person name
    re.I,
)


def split_camel(name):
    words = re.findall(r"[A-Z]+(?=[A-Z][a-z]|\b|\d)|[A-Z]?[a-z]+|\d+", name)
    return [w.lower() for w in words]


def schema_fields(schema, prefix=""):
    """Yield (path, leaf_name) for every leaf of the schema, lists included."""
    if isinstance(schema, list):
        if schema:
            yield from schema_fields(schema[0], prefix)
        return
    if isinstance(schema, dict):
        for key, value in schema.items():
            path = f"{prefix}.{key}" if prefix else key
            if isinstance(value, (dict, list)):
                # a container is a label only if documents print it ("NomineeDetails"),
                # not for grouping names like "CoveredMembers"
                if key.lower() in SYNONYMS:
                    yield path, key
                yield from schema_fields(value, path)
            else:
                yield path, key


def concept_of(leaf):
    key = leaf.lower()
    for group, members in CONCEPT_GROUPS.items():
        if key in members:
            return group
    return key


def build_field_patterns(schema):
    """concept -> {"paths": [...schema paths], "patterns": [compiled regex]}.

    Several schema paths with the same leaf (FullName of proposer, member, nominee)
    share one concept, so one label on a page counts once."""
    concepts = {}
    for path, leaf in schema_fields(schema):
        key = leaf.lower()
        if key in META_FIELDS:
            continue
        words = split_camel(leaf)
        # drop unit / filler words so "HeightInInch" -> "height"
        core = [w for w in words if w not in {"in", "inch", "kgs", "id", "no", "details", "with"}]
        own = []
        if core and not (len(core) == 1 and core[0] in WEAK_WORDS):
            own = [r"\b" + r"\s*".join(map(re.escape, core)) + r"\b"]
        pats = SYNONYMS.get(key, []) + own
        if not pats:  # e.g. container "PolicyDetails": nothing specific to look for
            continue
        concept = concept_of(leaf)
        entry = concepts.setdefault(concept, {"paths": [], "patterns": []})
        entry["paths"].append(path)
        for p in pats:
            if p not in [c.pattern for c in entry["patterns"]]:
                entry["patterns"].append(
                    re.compile(p, 0 if re.search(r"\[A-Z\]", p) else re.I))
    return concepts


def strip_repeated_lines(texts, ratio=0.4):
    """Remove header/footer lines that appear on more than `ratio` of the pages."""
    from collections import Counter

    # compare letters/digits only: "Name: X | UIN" and "Name: X, UIN" are the same footer
    norm = lambda line: re.sub(r"[^a-z0-9]+", "", line.lower())
    counts = Counter()
    for t in texts:
        counts.update({norm(l) for l in t.splitlines() if norm(l)})
    limit = max(2, ratio * len(texts))
    repeated = {l for l, c in counts.items() if c >= limit}
    return ["\n".join(l for l in t.splitlines() if norm(l) not in repeated) for t in texts]


# --------------------------------------------------------------------------- #
# Steps
# --------------------------------------------------------------------------- #

def build_tree(pdf_path):
    result = page_index_flash(str(pdf_path), summary=False, optimize="merge")
    return result["structure"]


def candidate_pages(tree, n_pages):
    """Pages from KEEP/REVIEW sections, plus everything before the first DROP section
    (customer-specific pages come before policy wording in these documents)."""
    decisions, keep, review = {}, set(), set()
    first_drop_page = n_pages + 1
    for node, _, parent in iter_nodes(tree):
        decision, _ = classify(node, decisions.get(parent["node_id"]) if parent else None)
        decisions[node["node_id"]] = decision
        pages = set(range(node["start_index"], node["end_index"] + 1))
        if decision == "KEEP":
            keep |= pages
        elif decision == "REVIEW":
            review |= pages
        elif decision == "DROP":
            first_drop_page = min(first_drop_page, node["start_index"])
    front = set(range(1, first_drop_page))
    cands = keep | review | front
    return (cands or set(range(1, n_pages + 1))), decisions


def score_page(text, concepts):
    """Concepts whose label appears on the page with a value-looking token close after it."""
    hits = []
    for concept, entry in concepts.items():
        for pat in entry["patterns"]:
            for m in pat.finditer(text):
                window = text[m.start(): m.end() + 250]
                if VALUE_PATTERN.search(window):
                    hits.append(concept)
                    break
            else:
                continue
            break
    return hits


def write_pdf(src, page_numbers, out_path):
    new = pdfium.PdfDocument.new()
    new.import_pages(src, [p - 1 for p in page_numbers])
    new.save(str(out_path))


# --------------------------------------------------------------------------- #

def run(pdf_path, schema_path, out_path=None, min_fields=3):
    pdf_path, schema_path = Path(pdf_path), Path(schema_path)
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    field_patterns = build_field_patterns(schema)

    src = pdfium.PdfDocument(str(pdf_path))
    n_pages = len(src)
    texts = strip_repeated_lines(
        [src[i].get_textpage().get_text_range() for i in range(n_pages)])

    print(f"[1/4] Building PageIndex tree for {pdf_path.name} ({n_pages} pages)...")
    tree = build_tree(pdf_path)

    print("[2/4] Filtering sections by title...")
    cands, _ = candidate_pages(tree, n_pages)
    print(f"      candidate pages: {sorted(cands)}")

    print(f"[3/4] Scoring pages against {len(field_patterns)} schema field concepts "
          f"(keep if >= {min_fields})...")
    page_report, selected, covered = [], [], set()
    for p in sorted(cands):
        hits = score_page(texts[p - 1], field_patterns)
        keep = len(hits) >= min_fields
        page_report.append({"page": p, "kept": keep, "fields_found": hits})
        print(f"      p{p:<3} {'KEEP' if keep else 'drop'}  {len(hits):>2} fields")
        if keep:
            selected.append(p)
            covered.update(hits)

    if not selected:  # never return an empty PDF: fall back to the best page(s)
        best = max(page_report, key=lambda r: len(r["fields_found"]))
        selected = [best["page"]]
        covered.update(best["fields_found"])

    out_path = Path(out_path) if out_path else pdf_path.with_name(f"{pdf_path.stem}_relevant.pdf")
    print(f"[4/4] Writing {out_path.name} with pages {selected}...")
    write_pdf(src, selected, out_path)

    not_found = sorted(set(field_patterns) - covered)
    report = {
        "source_pdf": pdf_path.name,
        "schema": schema_path.name,
        "total_pages": n_pages,
        "selected_pages": selected,
        "concepts_found": {c: field_patterns[c]["paths"] for c in sorted(covered)},
        "concepts_not_found": {c: field_patterns[c]["paths"] for c in not_found},
        "pages": page_report,
    }
    report_path = out_path.with_name(f"{out_path.stem}_report.json")
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"\nDone: {n_pages} pages -> {len(selected)} pages")
    print(f"PDF    : {out_path}")
    print(f"Report : {report_path}")
    print(f"Fields not found on selected pages ({len(not_found)}): {', '.join(not_found) or '-'}")
    return out_path, report


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", nargs="?", help="input PDF")
    ap.add_argument("schema", nargs="?", help="extraction schema JSON")
    ap.add_argument("--out", help="output PDF path (default: <pdf>_relevant.pdf)")
    ap.add_argument("--min-fields", type=int, default=3,
                    help="a page is kept when at least this many schema fields are on it (default 3)")
    args = ap.parse_args()

    pdf = args.pdf or input("PDF path: ").strip().strip('"')
    schema = args.schema or input("Schema JSON path: ").strip().strip('"')
    for path in (pdf, schema):
        if not Path(path).is_file():
            sys.exit(f"File not found: {path}")

    run(pdf, schema, args.out, args.min_fields)


if __name__ == "__main__":
    main()

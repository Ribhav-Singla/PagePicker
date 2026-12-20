"""PDF + extraction schema  ->  new PDF holding only the pages relevant to the schema.

Generic: nothing here is tied to one document type or one schema. Field labels are
derived from the schema's own field names at run time. No LLM, no API key.

Steps
    1. Schema    : read every leaf field (template JSON or JSON Schema) and turn its
                   name into label patterns ("DateOfBirth" -> "date of birth", "DOB").
    2. Tree      : PageIndex Flash (layout only) builds the section tree; sections
                   whose titles are generic boilerplate (definitions, terms and
                   conditions, contents, disclaimer...) or multi-level numbered clauses
                   ("4.9", "5.1.2" - contract wording) are skipped, as are pages that
                   open with a boilerplate heading.
    3. Pages     : a field counts on a page when one of its labels appears with a
                   value of the right kind right after it (a date for a date field,
                   digits for a number field...). Keep pages with >= --min-fields.
    4. Output    : write <name>_relevant.pdf + <name>_relevant_report.json.

Schema formats
    Template JSON   {"Customer": {"FullName": "string", "DateOfBirth": "string"}}
    JSON Schema     {"type": "object", "properties": {"FullName": {"type": "string"}}}
                    ("title" and "x-aliases" of a property are used as extra labels;
                     "type": "boolean" fields are not looked for)

Extra wording
    Documents sometimes label a field with words its name does not contain
    (DateOfEnrollment printed as "Insured since", PlanID as "UIN").
    - field_vocabulary.json (next to this file, loaded automatically): regexes keyed
      by field name. An entry is used only when the schema has a field of that name,
      so it never affects other schemas. Add wordings there as you meet new documents.
      --no-vocabulary turns it off, --vocabulary other.json swaps it.
    - --aliases aliases.json, for one run:
        {"PlanID": ["UIN"], "PolicyDetails.PolicyStartDate": ["period from"]}
      Keys are a leaf name or a full dotted path; values are phrases ("re:" = regex).

Usage
    python relevant_pages_pipeline.py doc.pdf schema.json
    python relevant_pages_pipeline.py doc.pdf schema.json --min-fields 3 --out out.pdf
    python relevant_pages_pipeline.py doc.pdf schema.json --aliases aliases.json
    python relevant_pages_pipeline.py            # asks for both paths
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pypdfium2 as pdfium


class NoRelevantPages(Exception):
    """None of the schema's fields appear on any page of the PDF."""

    def __init__(self, total_pages):
        super().__init__(f"None of the schema's fields were found in this PDF "
                         f"({total_pages} pages), so no pages were kept.")
        self.total_pages = total_pages

# --------------------------------------------------------------------------- #
# Generic language knowledge (not tied to any schema or document type)
# --------------------------------------------------------------------------- #

# Small words dropped from a field name; the label pattern lets them appear or not.
FILLER = {"of", "the", "a", "an", "in", "for", "with", "and", "to", "by", "on", "at",
          "is", "has", "per"}

# Common ways a word is written on documents (abbreviations, near-synonyms).
WORD_VARIANTS = {
    "number":      r"(?:number|no\.?|num\.?|nbr|#)",
    "no":          r"(?:number|no\.?|num\.?|#)",
    "num":         r"(?:number|no\.?|num\.?|#)",
    "id":          r"(?:id|identifier|no\.?|number|code)",
    "date":        r"(?:date|dt\.?)",
    "amount":      r"(?:amount|amt\.?)",
    "address":     r"(?:address|addr\.?)",
    "phone":       r"(?:phone|tel(?:ephone)?|mobile|contact)",
    "telephone":   r"(?:telephone|tel\.?|phone)",
    "mobile":      r"(?:mobile|cell|phone)",
    "email":       r"(?:e-?\s?mail)",
    "mail":        r"(?:e-?\s?mail|mail)",
    "quantity":    r"(?:quantity|qty\.?)",
    "reference":   r"(?:reference|ref\.?)",
    "account":     r"(?:account|a/c|acct\.?)",
    "description": r"(?:description|desc\.?)",
    "percentage":  r"(?:percentage|percent|%)",
    "pincode":     r"(?:pin\s*code|zip\s*code|postal\s*code|post\s*code)",
    "zipcode":     r"(?:zip\s*code|pin\s*code|postal\s*code)",
    "postcode":    r"(?:post\s*code|postal\s*code|zip\s*code)",
    "gender":      r"(?:gender|sex)",
    "relation":    r"(?:relation(?:ship)?)",
    "start":       r"(?:start|from|commencement|effective|begin(?:ning)?)",
    "end":         r"(?:end|expiry|expiration|till|until)",
    "previous":    r"(?:previous|prior|earlier)",
    "dob":         r"(?:dob|d\.o\.b\.?)",
}

# Words too common to identify a field when they are the whole label: a match on
# them needs a value right next to it.
WEAK = {"name", "date", "type", "number", "no", "id", "code", "details", "detail",
        "value", "status", "amount", "total", "line", "address", "city", "state",
        "country", "plan", "policy", "document", "year", "years", "period", "from",
        "to", "term", "insured", "end", "start", "first", "last", "full"}

# Last words that only say "this is an identifier / a value": "Mobile Number" is often
# printed as just "Mobile", "Tax Amount" as just "Tax".
ID_WORDS = {"number", "no", "num", "id", "code", "amount", "value"}

# Parts of a postal address: printed together, so they count as one field "address".
ADDRESS_PARTS = {"address", "addressline", "street", "city", "town", "district", "state",
                 "province", "country", "pincode", "pin", "zip", "zipcode", "postcode",
                 "postalcode", "landmark"}

# Extra labels per field name (domain wording such as "UIN" for PlanID). See the file.
VOCABULARY_FILE = Path(__file__).with_name("field_vocabulary.json")

# Words marking a field about the document/extraction itself, not printed data.
META_WORDS = {"valid", "invalid", "reason", "confidence", "error", "errors"}

# Section titles that are boilerplate in any kind of document.
BOILERPLATE_TITLES = re.compile(
    r"\b(definitions?|glossary|abbreviations|terms\s*(and|&)\s*conditions|terms\s*of\s*"
    r"(use|service|business)|general\s*(terms|conditions)|exclusions?|disclaimers?|"
    r"table\s*of\s*contents|privacy|grievances?|frequently\s*asked|faqs?|legal\s*notice)\b",
    re.I,
)
CONTENTS_TITLE = re.compile(r"^\s*(contents|index)\s*$", re.I)
CLAUSE_NUMBER = re.compile(r"^\s*\d+\.\d+(\.\d+)*\.?\s")

MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE_VALUE = re.compile(
    r"\b\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}\b"
    r"|\b\d{4}[/\-.]\d{1,2}[/\-.]\d{1,2}\b"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?[\s\-/]*{MONTH}[\s\-/,]*\d{{2,4}}\b"
    rf"|\b{MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}\b",
    re.I,
)
# a stand-alone number; not part of a code ("Excl06") and not a clause number ("4.10")
NUMBER_VALUE = re.compile(r"(?<![\w.\-/])(?!\d{1,2}\.\d{1,2}(?![\d,]))\d[\d,]*(?:\.\d+)?(?!\w)")
EMAIL_VALUE = re.compile(r"[\w.*+-]+@[\w*-]+(\.[\w*-]+)+")
ANY_VALUE = re.compile(
    DATE_VALUE.pattern
    + r"|\d{1,3}(?:,\d{2,3})+(?:\.\d+)?"                     # 7,50,000 / 1,234.50
    r"|\b\d{4,}\b"                                           # IDs, numbers, years
    r"|\b(?=[A-Z0-9-]*\d)(?=[A-Z0-9-]*[A-Z])[A-Z0-9-]{6,}\b"  # ABCDE1234F, INV-2024-01
    r"|[\w.*+-]+@[\w*-]+\.\w+"                               # e-mail
    r"|\b(?:mr|ms|mrs|miss|dr)\.?\s+[a-z]"                   # person name
    r"|^[ \t]*[:\-\u2013=|][ \t]*\S",                        # "Label: value"
    re.I,
)
VALUE_CHECK = {"date": DATE_VALUE, "number": NUMBER_VALUE, "email": EMAIL_VALUE, "any": ANY_VALUE}

STRONG_WINDOW = 250   # chars after a specific label in which its value must appear
WEAK_WINDOW = 50      # ... after a weak label ("Name", "Date", "City")
MAX_PROSE_WORDS = 2   # more lower-case words than this between label and value = a sentence
LOWER_WORD = re.compile(r"(?<![A-Za-z])[a-z]{2,}\b")

TYPE_NAMES = {"string", "str", "text", "number", "integer", "int", "float", "double",
              "decimal", "boolean", "bool", "date", "datetime", "date-time", "null"}

# --------------------------------------------------------------------------- #
# Schema -> fields
# --------------------------------------------------------------------------- #

def is_json_schema(schema):
    return isinstance(schema, dict) and (
        "properties" in schema or "$schema" in schema
        or schema.get("type") in ("object", "array"))


def container(path, name):
    return {"path": path, "name": name, "type": "object", "format": None, "aliases": [],
            "container": True}


def walk_template(node, path, out, name=None):
    """Template JSON: keys are field names, leaves are type names or example values."""
    if isinstance(node, dict):
        if name:
            out.append(container(path, name))
        for key, value in node.items():
            walk_template(value, f"{path}.{key}" if path else key, out, key)
    elif isinstance(node, list):
        if node:
            walk_template(node[0], path, out, name)
    elif name:
        if isinstance(node, bool):
            typ = "boolean"
        elif isinstance(node, (int, float)):
            typ = "number"
        elif isinstance(node, str) and node.strip().lower() in TYPE_NAMES:
            typ = node.strip().lower()
        else:
            typ = "string"
        out.append({"path": path, "name": name, "type": typ, "format": None, "aliases": []})


def walk_json_schema(node, path, out, name=None):
    if not isinstance(node, dict):
        return
    typ = node.get("type")
    if isinstance(typ, list):
        typ = next((t for t in typ if t != "null"), None)
    if "properties" in node or typ == "object":
        if name:
            out.append({**container(path, name),
                        "aliases": [a for a in [node.get("title")] + list(node.get("x-aliases") or []) if a]})
        for key, value in node.get("properties", {}).items():
            walk_json_schema(value, f"{path}.{key}" if path else key, out, key)
        return
    if typ == "array" or "items" in node:
        walk_json_schema(node.get("items", {}), path, out, name)
        return
    if not typ:  # {"anyOf": [{"type": "string"}, {"type": "null"}]}
        for combo in ("anyOf", "oneOf", "allOf"):
            for option in node.get(combo, []):
                if isinstance(option, dict) and option.get("type") != "null":
                    walk_json_schema({**option, "title": node.get("title"),
                                      "x-aliases": node.get("x-aliases", [])}, path, out, name)
                    return
    if name:
        aliases = [a for a in [node.get("title")] + list(node.get("x-aliases") or []) if a]
        out.append({"path": path, "name": name, "type": str(typ or "string").lower(),
                    "format": node.get("format"), "aliases": aliases})


def schema_fields(schema):
    fields = []
    (walk_json_schema if is_json_schema(schema) else walk_template)(schema, "", fields)
    return fields


def split_words(name):
    """'DateOfBirth' / 'date_of_birth' / 'PlanID' / 'AddressLine2' -> lower-case words."""
    return [w.lower() for w in
            re.findall(r"[A-Z]+(?=[A-Z][a-z]|\b|\d|_)|[A-Z]?[a-z]+|[A-Z]+|\d+", name)]


def value_kind(words, typ, fmt):
    if typ in ("boolean", "bool"):
        return None
    if (fmt in ("date", "date-time") or typ in ("date", "datetime", "date-time")
            or {"date", "dob", "birthday"} & set(words)):
        return "date"
    if fmt == "email" or {"email", "mail"} & set(words):
        return "email"
    if typ in ("number", "integer", "int", "float", "double", "decimal"):
        return "number"
    return "any"


def word_rx(word):
    if word in WORD_VARIANTS:
        return WORD_VARIANTS[word]
    if word.isdigit():
        return re.escape(word)
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return re.escape(word[:-1]) + r"s?"          # "diseases" ~ "disease"
    return re.escape(word) + (r"s?" if len(word) > 2 else "")


SEP = r"[\s_\-./:()]*(?:(?:of|the|in|for|with|and|&)\s+)?"


def phrase_rx(words):
    return re.compile(r"(?<![a-z0-9])" + SEP.join(word_rx(w) for w in words) + r"(?![a-z0-9])",
                      re.I)


def alias_rx(alias):
    if alias.startswith("re:"):
        return re.compile(alias[3:], re.I)
    words = [re.escape(w) for w in alias.split()]
    return re.compile(r"(?<![a-z0-9])" + r"\s*".join(words) + r"(?![a-z0-9])", re.I)


def field_labels(words, aliases):
    """[(regex, specificity, weak)] for one field name. More specific labels win when
    two fields' labels match the same text ("policy number" vs "previous policy number")."""
    # "HeightInInch" / "PolicyTermInYears": the part after "in" is a unit
    if "in" in words[1:] and words.index("in", 1) >= len(words) - 2:
        words = words[:words.index("in", 1)]
    if any(w.isdigit() for w in words):                       # AddressLine2 -> address
        words = [w for w in words if not w.isdigit() and w not in {"line", "part"}] or words
    content = [w for w in words if w not in FILLER] or words
    if not content:
        return []

    labels = [(alias_rx(a), 100, False) for a in aliases]
    weak_full = len(content) == 1 and content[0] in WEAK
    labels.append((phrase_rx(content), 10 * len(content), weak_full))

    # acronyms: "DateOfBirth" -> DOB, "NoClaimBonus" -> NCB
    if len(content) >= 2:
        for acr in {"".join(w[0] for w in words), "".join(w[0] for w in content)}:
            if len(acr) >= 3:
                labels.append((re.compile(r"(?<![a-z0-9])" + r"\.?".join(acr) + r"\.?(?![a-z0-9])",
                                          re.I), 10 * len(content) - 1, False))

    # shorter endings: "PolicyStartDate" -> "start date"; "FullName" -> "name".
    # A one-word ending only for two-word names, and never a generic word ("Date", "ID").
    for k in range(len(content) - 1, 0, -1):
        tail = content[-k:]
        if k == 1 and (len(content) > 2 or (tail[0] in WEAK and tail[0] != "name")):
            continue
        labels.append((phrase_rx(tail), 10 * k - 5, k == 1))

    # identifier last word: "MobileNumber" -> "Mobile", "EmailID" -> "Email"
    if len(content) == 2 and content[1] in ID_WORDS and content[0] not in WEAK:
        labels.append((phrase_rx(content[:1]), 4, True))
    return labels


def norm_name(name):
    """'DateOfBirth' / 'date_of_birth' / 'date-of-birth' -> 'dateofbirth'"""
    return re.sub(r"[^a-z0-9]", "", name.lower())


def concept_key(name):
    """Fields sharing a name (FullName of proposer, member, nominee) are one concept;
    numbered parts (AddressLine1/2/3) and the parts of an address too."""
    key = re.sub(r"\d+$", "", norm_name(name))
    return "address" if key in ADDRESS_PARTS else key


def vocabulary_rx(pattern):
    """A vocabulary entry (regex). Case-sensitive only if it spells capitals: [A-Z]."""
    rx = re.compile(pattern, 0 if "[A-Z]" in pattern else re.I)
    single = re.fullmatch(r"(?:\\b)?([a-z]+)(?:\\b)?", pattern)
    return rx, 50, bool(single and single.group(1) in WEAK)


def load_vocabulary(path=VOCABULARY_FILE):
    if not Path(path).is_file():
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {norm_name(k): ([v] if isinstance(v, str) else list(v))
            for k, v in data.items() if not k.startswith("_")}


def build_concepts(schema, aliases=None, vocabulary=None):
    """concept -> {"paths": [...], "kind": date|number|email|any, "labels": [...]}

    Labels: the field's own name (always), its entry in the vocabulary file (if any) and
    user aliases (if any). Containers (objects/lists) count only with vocabulary or aliases."""
    aliases = aliases or {}
    vocabulary = load_vocabulary() if vocabulary is None else vocabulary
    concepts, seen = {}, {}
    for f in schema_fields(schema):
        words = split_words(f["name"])
        if not words or set(words) & META_WORDS:
            continue
        kind = "any" if f.get("container") else value_kind(words, f["type"], f["format"])
        if kind is None:
            continue
        extra = f["aliases"] + aliases.get(f["path"], []) + aliases.get(f["name"], [])
        vocab = vocabulary.get(norm_name(f["name"]), [])
        if f.get("container"):
            if not (extra or vocab):
                continue
            labels = [(alias_rx(a), 100, False) for a in extra]
        else:
            labels = field_labels(words, extra)
        labels += [vocabulary_rx(p) for p in vocab]
        key = concept_key(f["name"])
        entry = concepts.setdefault(key, {"paths": [], "kind": kind, "labels": []})
        entry["paths"].append(f["path"])
        if kind != entry["kind"]:          # address group: city (any) + pincode (number)
            entry["kind"] = "any"
        for rx, spec, weak in labels:
            if rx.pattern not in seen.setdefault(key, set()):
                seen[key].add(rx.pattern)
                entry["labels"].append((rx, spec, weak))
    return concepts


# --------------------------------------------------------------------------- #
# Pages
# --------------------------------------------------------------------------- #

def strip_repeated_lines(texts, ratio=0.4):
    """Remove header/footer lines that appear on more than `ratio` of the pages."""
    # compare letters/digits only: "Name: X | ID" and "Name: X, ID" are the same footer
    norm = lambda line: re.sub(r"[^a-z0-9]+", "", line.lower())
    counts = Counter()
    for t in texts:
        counts.update({norm(l) for l in t.splitlines() if norm(l)})
    limit = max(2, ratio * len(texts))
    repeated = {l for l, c in counts.items() if c >= limit}
    return ["\n".join(l for l in t.splitlines() if norm(l) not in repeated) for t in texts]


def score_page(text, concepts):
    """Return {concept: label text} for the fields evidenced on this page.

    A label counts only with a value of the field's kind right after it, not separated
    from it by running prose ("the Sum Insured opted under this policy is 5,00,000" is
    policy wording; "Sum Insured: 5,00,000" or a table cell is data). One piece of text
    can evidence one field only: overlapping matches go to the most specific label."""
    found = []
    for concept, entry in concepts.items():
        check = VALUE_CHECK[entry["kind"]]
        for rx, spec, weak in entry["labels"]:
            window = WEAK_WINDOW if weak else STRONG_WINDOW
            for m in rx.finditer(text):
                if m.end() == m.start():
                    continue
                # "...covered up to the sum insured" - a lower-case label inside a sentence
                if not any(c.isupper() for c in m.group()):
                    before = re.search(r"([A-Za-z]+)[ \t]*$", text[max(0, m.start() - 40): m.start()])
                    if before and before.group(1).islower():
                        continue
                value = check.search(text[m.end(): m.end() + window])
                if not value:
                    continue
                gap = text[m.end(): m.end() + value.start()]
                if len(LOWER_WORD.findall(gap)) > MAX_PROSE_WORDS:
                    continue
                found.append((spec, m.end() - m.start(), m.start(), m.end(), concept, m.group()))
    found.sort(key=lambda h: (-h[0], -h[1], h[2]))
    taken, hits = {}, {}   # (start, end) -> specificity of the label that took it
    for spec, _, start, end, concept, label in found:
        overlaps = [(s, e) for s, e in taken if start < e and s < end]
        # an exact tie (same text, equally specific labels) evidences both fields
        exact_tie = overlaps == [(start, end)] and taken[(start, end)] == spec
        if overlaps and not exact_tie:
            continue
        taken[(start, end)] = spec
        hits.setdefault(concept, " ".join(label.split()))
    return hits


# --------------------------------------------------------------------------- #
# Tree
# --------------------------------------------------------------------------- #

def iter_nodes(nodes, depth=0, parent=None):
    for node in nodes:
        yield node, depth, parent
        yield from iter_nodes(node.get("nodes", []), depth + 1, node)


def heading(text, lines=3, max_len=60):
    """The short lines among a page's first few non-empty lines (headings, not body text);
    header/footer lines are already removed."""
    first = [l.strip() for l in text.splitlines() if l.strip()][:lines]
    return " ".join(l for l in first if len(l) <= max_len)


def is_boilerplate_page(text):
    return bool(BOILERPLATE_TITLES.search(heading(text)))


def title_names_field(title, concepts):
    """True when a section title mentions a schema field ("2.1 Applicant Details")."""
    return any(rx.search(title) for entry in concepts.values()
               for rx, _, weak in entry["labels"] if not weak)


def boilerplate_pages(pdf_path, n_pages, concepts):
    """Pages inside sections that hold generic wording, not record data:
      - titles that are boilerplate in any document (definitions, terms, contents...)
      - clauses numbered at two or more levels ("4.9", "5.1.2"): contract / policy /
        T&C wording - unless the title names a schema field.
    Returns (pages, titles). Any tree failure -> no pages skipped."""
    try:
        from pageindex import page_index_flash
        tree = page_index_flash(str(pdf_path), summary=False, optimize="merge")["structure"]
    except Exception as e:  # the tree only narrows the search: never fail the run on it
        print(f"      (tree skipped: {e})")
        return set(), []
    skip, titles, dropped = set(), [], set()
    for node, _, parent in iter_nodes(tree):
        title = node.get("title", "")
        inherited = parent is not None and parent.get("node_id") in dropped
        clause = CLAUSE_NUMBER.match(title) and not title_names_field(title, concepts)
        if inherited or clause or BOILERPLATE_TITLES.search(title) or CONTENTS_TITLE.match(title):
            dropped.add(node.get("node_id"))
            if not inherited:
                titles.append(title.strip())
            skip |= set(range(node["start_index"], min(node["end_index"], n_pages) + 1))
    return skip, titles


# --------------------------------------------------------------------------- #

def write_pdf(src, page_numbers, out_path):
    new = pdfium.PdfDocument.new()
    try:
        new.import_pages(src, [p - 1 for p in page_numbers])
        new.save(str(out_path))
    finally:
        new.close()  # free the native document (otherwise held until garbage collection)


def run(pdf_path, schema_path, out_path=None, min_fields=3, aliases_path=None, use_tree=True,
        vocabulary_path=VOCABULARY_FILE):
    pdf_path, schema_path = Path(pdf_path), Path(schema_path)
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    aliases = json.loads(Path(aliases_path).read_text(encoding="utf-8")) if aliases_path else {}
    aliases = {k: [v] if isinstance(v, str) else list(v) for k, v in aliases.items()}

    vocabulary = load_vocabulary(vocabulary_path) if vocabulary_path else {}
    concepts = build_concepts(schema, aliases, vocabulary)
    if not concepts:
        sys.exit("The schema has no fields to look for.")

    src = pdfium.PdfDocument(str(pdf_path))
    try:  # always release the file (Windows keeps open files locked)
        n_pages = len(src)
        texts = strip_repeated_lines([src[i].get_textpage().get_text_range() for i in range(n_pages)])

        print(f"[1/4] Schema: {len(concepts)} field concepts")
        skip, skipped_titles = set(), []
        if use_tree:
            print(f"[2/4] Building PageIndex tree for {pdf_path.name} ({n_pages} pages)...")
            skip, skipped_titles = boilerplate_pages(pdf_path, n_pages, concepts)
        else:
            print("[2/4] Tree skipped (--no-tree)")
        # a page that opens with a boilerplate heading ("Grievances", "Terms and Conditions")
        # even when the tree did not make that heading a section
        for p in range(1, n_pages + 1):
            if p not in skip and is_boilerplate_page(texts[p - 1]):
                skip.add(p)
                skipped_titles.append(f"p{p}: {heading(texts[p - 1])}")
        if skipped_titles:
            print(f"      boilerplate skipped: {skipped_titles}")
        cands = [p for p in range(1, n_pages + 1) if p not in skip] or list(range(1, n_pages + 1))

        print(f"[3/4] Scoring {len(cands)} pages (keep if >= {min_fields} fields)...")
        page_report, selected, covered = [], [], set()
        for p in cands:
            hits = score_page(texts[p - 1], concepts)
            keep = len(hits) >= min_fields
            page_report.append({"page": p, "kept": keep, "fields_found": sorted(hits), "labels": hits})
            if hits:
                print(f"      p{p:<3} {'KEEP' if keep else 'drop'}  {len(hits):>2}  "
                      f"{', '.join(sorted(hits))}")
            if keep:
                selected.append(p)
                covered.update(hits)

        if not selected:
            best = max(page_report, key=lambda r: len(r["fields_found"]), default=None)
            if not best or not best["fields_found"]:
                # no page has even one schema field: the schema does not fit this document
                raise NoRelevantPages(n_pages)
            # some evidence, but below the threshold: return the best page rather than nothing
            selected = [best["page"]]
            covered.update(best["fields_found"])

        out_path = Path(out_path) if out_path else pdf_path.with_name(f"{pdf_path.stem}_relevant.pdf")
        print(f"[4/4] Writing {out_path.name} with pages {selected}...")
        write_pdf(src, selected, out_path)

        not_found = sorted(set(concepts) - covered)
        report = {
            "source_pdf": pdf_path.name,
            "schema": schema_path.name,
            "total_pages": n_pages,
            "selected_pages": selected,
            "skipped_sections": skipped_titles,
            "concepts_found": {c: concepts[c]["paths"] for c in sorted(covered)},
            "concepts_not_found": {c: concepts[c]["paths"] for c in not_found},
            "pages": page_report,
        }
        report_path = out_path.with_name(f"{out_path.stem}_report.json")
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

        print(f"\nDone: {n_pages} pages -> {len(selected)} pages")
        print(f"PDF    : {out_path}")
        print(f"Report : {report_path}")
        print(f"Fields not found on selected pages ({len(not_found)}): {', '.join(not_found) or '-'}")
        return out_path, report
    finally:
        src.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", nargs="?", help="input PDF")
    ap.add_argument("schema", nargs="?", help="extraction schema JSON (template or JSON Schema)")
    ap.add_argument("--out", help="output PDF path (default: <pdf>_relevant.pdf)")
    ap.add_argument("--min-fields", type=int, default=3,
                    help="keep a page when at least this many schema fields are on it (default 3)")
    ap.add_argument("--aliases", help='JSON of extra labels per field, e.g. {"PlanID": ["UIN"]}')
    ap.add_argument("--vocabulary", default=str(VOCABULARY_FILE),
                    help="vocabulary file of extra labels by field name (default: field_vocabulary.json)")
    ap.add_argument("--no-vocabulary", action="store_true",
                    help="use only labels derived from the schema's field names")
    ap.add_argument("--no-tree", action="store_true",
                    help="skip the PageIndex tree (faster; boilerplate sections are scored too)")
    args = ap.parse_args()

    pdf = args.pdf or input("PDF path: ").strip().strip('"')
    schema = args.schema or input("Schema JSON path: ").strip().strip('"')
    vocabulary = None if args.no_vocabulary else args.vocabulary
    for path in filter(None, (pdf, schema, args.aliases)):
        if not Path(path).is_file():
            sys.exit(f"File not found: {path}")

    try:
        run(pdf, schema, args.out, args.min_fields, args.aliases, not args.no_tree, vocabulary)
    except NoRelevantPages as e:
        sys.exit(f"\n{e} Check that the schema matches this document.")


if __name__ == "__main__":
    main()

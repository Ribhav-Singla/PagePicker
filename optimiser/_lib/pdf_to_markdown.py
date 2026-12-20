"""PDF -> Markdown (pdfplumber, MIT). Used for the trimmed PDF the pipeline produces.

Per page: tables become Markdown tables; other text keeps its reading order; lines in a
clearly larger font become headings, short all-bold lines become bold. Header/footer
lines repeated on most pages are dropped. Each page starts with "## Page N", N being the
page number in the ORIGINAL document when `page_numbers` is given.

Usage:  python pdf_to_markdown.py file.pdf [out.md]
"""
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

import pdfplumber


def _clean_cell(value):
    return re.sub(r"\s+", " ", str(value or "")).replace("|", "\\|").strip()


def table_to_markdown(rows):
    rows = [[_clean_cell(c) for c in row] for row in rows if row and any(c for c in row)]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    keep = [i for i in range(width) if any(r[i] for r in rows)]  # drop empty columns
    rows = [[r[i] for i in keep] for r in rows]
    if not keep:
        return ""
    if len(rows) == 1:  # a one-row "table" is just a line of text
        return " ".join(c for c in rows[0] if c)
    header, body = rows[0], rows[1:]
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(r) + " |" for r in body]
    return "\n".join(out)


def _inside(obj, bbox):
    x = (obj["x0"] + obj["x1"]) / 2
    y = (obj["top"] + obj["bottom"]) / 2
    return bbox[0] <= x <= bbox[2] and bbox[1] <= y <= bbox[3]


def page_blocks(page):
    """[(top, markdown)] for one page: text lines and tables in reading order."""
    tables = page.find_tables()
    boxes = [t.bbox for t in tables]
    blocks = [(t.bbox[1], table_to_markdown(t.extract())) for t in tables]

    text_page = page.filter(lambda o: o.get("object_type") != "char"
                            or not any(_inside(o, b) for b in boxes))
    lines = text_page.extract_text_lines(return_chars=True, strip=True, x_tolerance=1.5)
    sizes = [round(c["size"], 1) for ln in lines for c in ln["chars"] if c["text"].strip()]
    body = statistics.median(sizes) if sizes else 10
    for ln in lines:
        text = ln["text"].strip()
        if not text:
            continue
        chars = [c for c in ln["chars"] if c["text"].strip()]
        size = statistics.median(c["size"] for c in chars) if chars else body
        bold = chars and all("bold" in c.get("fontname", "").lower() for c in chars)
        if size >= body * 1.25 and len(text) <= 90:
            text = f"### {text}"
        elif bold and len(text) <= 90:
            text = f"**{text}**"
        blocks.append((ln["top"], text))
    blocks.sort(key=lambda b: b[0])
    return [md for _, md in blocks if md]


def pdf_to_markdown(pdf_path, page_numbers=None, title=None):
    with pdfplumber.open(str(pdf_path)) as pdf:
        pages = [page_blocks(p) for p in pdf.pages]

    # header/footer lines: the same text on most pages (letters/digits compared)
    norm = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())
    if len(pages) >= 3:
        counts = Counter(k for blocks in pages for k in {norm(b) for b in blocks if "\n" not in b})
        repeated = {k for k, c in counts.items() if k and c >= 0.6 * len(pages)}
        pages = [[b for b in blocks if norm(b) not in repeated] for blocks in pages]

    out = [f"# {title}", ""] if title else []
    for i, blocks in enumerate(pages):
        number = page_numbers[i] if page_numbers and i < len(page_numbers) else i + 1
        out += [f"## Page {number}", ""]
        for block in blocks:
            out += [block, ""]
    return "\n".join(out).rstrip() + "\n"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    md = pdf_to_markdown(sys.argv[1], title=Path(sys.argv[1]).stem)
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(md, encoding="utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(md)

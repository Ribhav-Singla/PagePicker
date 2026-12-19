"""Check, for every field of the extraction schema, which PDF pages carry its label,
and whether filter_tree.py keeps those pages.

No LLM: label patterns (regex) searched in each page's text.

Usage:
    python check_fields.py "Niva PC_pageindex_tree.json"
"""
import json
import re
import sys
from pathlib import Path

import pypdfium2 as pdfium

from filter_tree import classify, iter_nodes

# Schema field -> label patterns that usually sit next to its value in an Indian
# health-policy schedule/certificate. Case-insensitive.
FIELD_LABELS = {
    # PolicyDetails
    "PolicyDetails.PolicyNumber":        [r"policy\s*(no\.?|number)"],
    "PolicyDetails.PlanName":            [r"product\s*name", r"plan\s*name", r"name of insurance product"],
    "PolicyDetails.PlanID":              [r"plan\s*id", r"product\s*uin"],
    "PolicyDetails.PolicyStartDate":     [r"commencement\s*date", r"policy\s*start", r"period\s*from"],
    "PolicyDetails.PolicyEndDate":       [r"expiry\s*date", r"policy\s*end", r"\bto\s+\d{2}/\d{2}/\d{4}"],
    "PolicyDetails.PolicyTermInYears":   [r"policy\s*(period|term|tenure)"],
    "PolicyDetails.Premium":             [r"gross\s*premium", r"total\s*premium", r"premium\s*\(rs"],
    "PolicyDetails.SumInsured":          [r"(base\s*)?sum\s*insured\s*(inr|rs|\d)"],
    "PolicyDetails.NoClaimBonus":        [r"no\s*claim\s*bonus", r"\bncb\b", r"cumulative\s*bonus", r"booster\+?\s*sum\s*insured"],
    "PolicyDetails.SupplierName":        [r"insurance\s*company\s*(ltd|limited)"],
    "PolicyDetails.SupplierID":          [r"supplier\s*id"],
    "PolicyDetails.NomineeDetails":      [r"nominee"],
    # ProposerDetail
    "ProposerDetail.FullName":           [r"policy\s*holder\s*name", r"policyholder\s*name", r"proposer\s*name"],
    "ProposerDetail.Address":            [r"policyholder\s*address", r"\b\d{6}\b"],
    "ProposerDetail.DateOfBirth":        [r"date\s*of\s*birth", r"\bdob\b"],
    "ProposerDetail.Gender":             [r"\bgender\b", r"\bsex\b"],
    "ProposerDetail.MobileNumber":       [r"mobile"],
    "ProposerDetail.EmailID":            [r"e-?mail\s*(id)?\s*:", r"[\w.]+@[\w.]+\.\w+"],
    "ProposerDetail.PanNo":              [r"\bpan\b", r"\b[A-Z]{5}\d{4}[A-Z]\b"],
    # CoveredMembers
    "CoveredMembers.FullName":           [r"name\s*of\s*the\s*insured", r"insured\s*person"],
    "CoveredMembers.DateOfBirth":        [r"date\s*of\s*birth", r"\bdob\b"],
    "CoveredMembers.Gender":             [r"\bgender\b"],
    "CoveredMembers.RelationWithProposer": [r"relationship", r"relation\s*with"],
    "CoveredMembers.SumInsured":         [r"name\s*of\s*the\s*insured.*sum", r"base\s*sum\s*insured"],
    "CoveredMembers.DateOfEnrollment":   [r"(date\s*of\s*)?(enrol|first\s*policy|insured\s*since|member\s*since)",
                                          r"insured\s*with\s*.{0,20}\(since\)"],
    "CoveredMembers.HeightInInch":       [r"\bheight\b"],
    "CoveredMembers.WeightInKgs":        [r"\bweight\b(?!\s*control)"],
    "CoveredMembers.PreExistingDiseases": [r"pre[-\s]?existing\s*(disease|illness)s?\s*(declared|details|:)",
                                          r"pre[-\s]?existing\s*condition"],
    "CoveredMembers.PortalityDetails":   [r"previous\s*(insurer|policy)", r"ported\s*from"],
}


def page_texts(pdf_path):
    doc = pdfium.PdfDocument(str(pdf_path))
    return [doc[i].get_textpage().get_text_range() for i in range(len(doc))]


def kept_pages(tree):
    decisions, pages = {}, set()
    for node, _, parent in iter_nodes(tree):
        decision, _ = classify(node, decisions.get(parent["node_id"]) if parent else None)
        decisions[node["node_id"]] = decision
        if decision == "KEEP":
            pages.update(range(node["start_index"], node["end_index"] + 1))
    return pages


def fmt(pages, limit=12):
    pages = sorted(pages)
    shown = ",".join(map(str, pages[:limit]))
    return shown + (f",...(+{len(pages) - limit})" if len(pages) > limit else "")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    json_path = Path(sys.argv[1])
    data = json.loads(json_path.read_text(encoding="utf-8"))
    texts = page_texts(json_path.with_name(data["source_pdf"]))
    keep = kept_pages(data["tree"])

    print(f"Kept pages: {fmt(keep, 50)}\n")
    print(f"{'FIELD':<38} {'STATUS':<9} {'IN KEPT PAGES':<16} ELSEWHERE")
    print("-" * 100)

    missing_from_kept = []
    for field, patterns in FIELD_LABELS.items():
        found = {i + 1 for i, t in enumerate(texts)
                 if any(re.search(p, t, re.I | re.S if "\\b[A-Z]" not in p else re.S)
                        for p in patterns)}
        inside, outside = found & keep, found - keep
        if inside:
            status = "OK"
        elif outside:
            status = "LOST"          # label only exists on dropped pages
            missing_from_kept.append(field)
        else:
            status = "ABSENT"        # label nowhere in the PDF
        print(f"{field:<38} {status:<9} {fmt(inside) or '-':<16} {fmt(outside) or '-'}")

    print("\nOK     = label found on a kept page")
    print("LOST   = label only on dropped pages: check those pages, maybe widen the filter")
    print("ABSENT = label not in the PDF: leave the field empty / null")
    if missing_from_kept:
        print("\nFields to review:", ", ".join(missing_from_kept))


if __name__ == "__main__":
    main()

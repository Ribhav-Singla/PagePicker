"""Decide, from the PageIndex tree alone, which sections can hold the extraction fields.

No LLM: rules on titles, numbering and position.

Usage:
    python filter_tree.py "Niva PC_pageindex_tree.json"
"""
import json
import re
import sys
from pathlib import Path

# Titles that announce the policy-holder's own data (schedule, certificate, receipt...).
KEEP_WORDS = [
    "certificate", "schedule", "receipt", "premium", "proposal", "proposer",
    "policyholder", "policy holder", "insured person", "member", "nominee",
    "portability details", "previous policy", "pre-existing disease declaration",
    "medical history", "personal details", "kyc", "preface",
]

# Titles that announce generic policy wording: same text for every customer.
DROP_WORDS = [
    "exclusion", "definition", "preamble", "terms", "clause", "condition",
    "waiting period", "grievance", "ombudsman", "claim", "cancellation",
    "free look", "fraud", "moratorium", "migration", "portability", "disclosure",
    "jurisdiction", "dispute", "assignment", "obligation", "blacklisted",
    "hospital", "coverage", "benefit", "sum insured(s)", "customer information sheet",
    "know your policy", "turn around", "enjoy",
]

# Policy wording is numbered ("5.1.2. ...", "6.2.9 ...", "13 Your Obligations").
NUMBERED = re.compile(r"^\d+(\.\d+)*\.?\s")

# A title in ALL CAPS of 1-3 words, often joined by ";": a city in a branch-address list.
CITY_LIST = re.compile(r"^[A-Z]{3,}( [A-Z]{3,})?(; ?[A-Z]{3,}( [A-Z]{3,})?)*$")


def iter_nodes(nodes, depth=0, parent=None):
    for node in nodes:
        yield node, depth, parent
        yield from iter_nodes(node.get("nodes", []), depth + 1, node)


def classify(node, parent_decision):
    title = node["title"].strip()
    low = title.lower()

    # Rule 1: a parent judged generic wording makes all its children generic.
    if parent_decision == "DROP":
        return "DROP", "inside a dropped section"

    # Rule 2: explicit data-document words win.
    for word in KEEP_WORDS:
        if word in low:
            return "KEEP", f"title mentions '{word}'"

    # Rule 3: numbered clause headings are policy wording.
    if NUMBERED.match(title):
        return "DROP", "numbered clause (policy wording)"

    # Rule 4: generic wording words.
    for word in DROP_WORDS:
        if word in low:
            return "DROP", f"title mentions '{word}'"

    # Rule 5: lists of city names = branch address directory.
    if CITY_LIST.match(title):
        return "DROP", "city list (branch addresses)"

    # Rule 6: placeholder titles ("p.25") take their parent's decision.
    if re.fullmatch(r"p\.\d+", low):
        return parent_decision or "REVIEW", "page placeholder, follows parent"

    return "REVIEW", "no rule matched"


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))

    decisions = {}
    keep_pages = set()
    for node, depth, parent in iter_nodes(data["tree"]):
        parent_decision = decisions.get(parent["node_id"]) if parent else None
        decision, reason = classify(node, parent_decision)
        decisions[node["node_id"]] = decision

        if decision == "KEEP":
            keep_pages.update(range(node["start_index"], node["end_index"] + 1))

        pages = f"p{node['start_index']}-{node['end_index']}"
        print(f"{decision:<6} {'    ' * depth}[{node['node_id']}] "
              f"{node['title'][:70]}  ({pages})  <- {reason}")

    print("\nPages to send to extraction:", sorted(keep_pages))
    review = [n for n, d in decisions.items() if d == "REVIEW"]
    if review:
        print("Sections to check by hand:", review)


if __name__ == "__main__":
    main()

"""Print a PageIndex tree JSON as a clean outline, optionally with a node's page text.

Usage:
    python print_tree.py "Niva PC_pageindex_tree.json"            # outline only
    python print_tree.py "Niva PC_pageindex_tree.json" 0000 0001  # outline + text of those nodes
"""
import json
import sys
from pathlib import Path


def iter_nodes(nodes, depth=0):
    for node in nodes:
        yield node, depth
        yield from iter_nodes(node.get("nodes", []), depth + 1)


def print_outline(tree):
    for node, depth in iter_nodes(tree):
        indent = "    " * depth
        pages = (f"p{node['start_index']}" if node["start_index"] == node["end_index"]
                 else f"p{node['start_index']}-{node['end_index']}")
        print(f"{indent}[{node['node_id']}] {node['title']}  ({pages})")
        for item in node.get("key_items", []):
            print(f"{indent}      - {item}")


def print_node_text(pdf_path, node):
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf_path))
    print("\n" + "=" * 80)
    print(f"[{node['node_id']}] {node['title']}  "
          f"(pages {node['start_index']}-{node['end_index']})")
    print("=" * 80)
    for page_no in range(node["start_index"], node["end_index"] + 1):
        text = doc[page_no - 1].get_textpage().get_text_range()
        print(f"\n--- page {page_no} ---\n{text.strip()}")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    json_path = Path(sys.argv[1])
    data = json.loads(json_path.read_text(encoding="utf-8"))

    print(f"Source PDF : {data.get('source_pdf')}")
    print(f"TOC source : {data.get('toc_source')}\n")
    print_outline(data["tree"])

    wanted = sys.argv[2:]
    if wanted:
        by_id = {n["node_id"]: n for n, _ in iter_nodes(data["tree"])}
        pdf_path = json_path.with_name(data["source_pdf"])
        for node_id in wanted:
            if node_id not in by_id:
                print(f"\nNo node with id {node_id}")
                continue
            print_node_text(pdf_path, by_id[node_id])


if __name__ == "__main__":
    main()

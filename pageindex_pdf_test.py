
import json
import sys
from pathlib import Path

try:
    from pageindex import page_index_flash
except ImportError:
    print("PageIndex is not installed.")
    print("Run: pip install -U pageindex")
    sys.exit(1)


def choose_pdf(folder: Path) -> Path:
    pdf_files = sorted(folder.glob("*.pdf"))

    if not pdf_files:
        raise FileNotFoundError(f"No PDF files found in: {folder}")

    if len(pdf_files) == 1:
        return pdf_files[0]

    print("\nPDF files found:")
    for i, pdf in enumerate(pdf_files, start=1):
        print(f"{i}. {pdf.name}")

    while True:
        choice = input("\nEnter PDF number: ").strip()

        if choice.isdigit() and 1 <= int(choice) <= len(pdf_files):
            return pdf_files[int(choice) - 1]

        print("Invalid selection. Try again.")


def main():
    folder_input = input(
        "Enter folder path containing your PDF: "
    ).strip().strip('"')

    folder = Path(folder_input).expanduser()

    if not folder.exists() or not folder.is_dir():
        print(f"Invalid folder: {folder}")
        sys.exit(1)

    pdf_path = choose_pdf(folder)

    output_path = pdf_path.with_name(
        f"{pdf_path.stem}_pageindex_tree.json"
    )

    print(f"\nSelected PDF: {pdf_path}")
    print("Generating PageIndex tree using Flash mode (no LLM)...")

    # Fully LLM-free: layout-based tree extraction only.
    # summary=False -> no LLM node summaries
    # optimize="merge" -> deterministic merge only, no LLM expand pass
    # No API key or model is needed.
    result = page_index_flash(
        str(pdf_path),
        summary=False,
        optimize="merge",
    )

    output = {
        "source_pdf": pdf_path.name,
        "doc_title": result.get("doc_title"),
        "toc_source": result.get("toc_source"),
        "tree": result["structure"]
    }

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(
            output,
            file,
            ensure_ascii=False,
            indent=2
        )

    print("\nPageIndex tree generated successfully!")
    print(f"Saved at: {output_path}")


if __name__ == "__main__":
    main()
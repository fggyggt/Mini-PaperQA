from pathlib import Path

from ingestion import chunk_page, read_pages


def main() -> None:
    papers = Path(__file__).resolve().parent / "papers"
    for path in sorted(papers.iterdir()):
        if not path.is_file() or path.suffix.lower() not in {".pdf", ".md", ".txt"}:
            continue
        pages = list(read_pages(path))
        chunks = [chunk for page in pages for chunk in chunk_page(page)]
        print(f"{path.name} | pages={len(pages)} chunks={len(chunks)}")
        for chunk in chunks:
            preview = " ".join(chunk.text.split())[:48]
            print(f"  {chunk.chunk_id}  {preview}")


if __name__ == "__main__":
    main()

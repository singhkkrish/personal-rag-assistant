"""Text extraction and chunking."""
import io
import re
from pathlib import Path

from docx import Document
from pypdf import PdfReader

TEXT_TYPES = {".txt", ".md", ".csv", ".json", ".py", ".js", ".ts", ".java", ".c", ".cpp", ".sql", ".html", ".css"}
ALLOWED = TEXT_TYPES | {".pdf", ".docx"}

Pages = list[tuple[int | None, str]]  # (page number or None, text)


def extract_text(filename: str, data: bytes) -> Pages:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED:
        raise ValueError(f"Unsupported file type: {ext or 'no extension'}")
    if ext == ".pdf":
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError("This PDF is password protected.")
        pages = [(i, page.extract_text() or "") for i, page in enumerate(reader.pages, 1)]
    elif ext == ".docx":
        doc = Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            parts += [" | ".join(cell.text for cell in row.cells) for row in table.rows]
        pages = [(None, "\n".join(parts))]
    else:
        pages = [(None, data.decode("utf-8-sig", errors="replace"))]

    pages = [(n, t.replace("\x00", "")) for n, t in pages]
    if not any(t.strip() for _, t in pages):
        raise ValueError("No readable text found. Scanned/image-only PDFs are not supported.")
    return pages


def split_text(text: str, size: int = 1200, overlap: int = 200) -> list[str]:
    """Split into overlapping chunks, preferring paragraph, line, then sentence breaks."""
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    out, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            window = text[start:end]
            for separator in ("\n\n", "\n", ". ", " "):
                cut = window.rfind(separator)
                if cut > size // 2:
                    end = start + cut + len(separator)
                    break
        piece = text[start:end].strip()
        if piece:
            out.append(piece)
        if end >= len(text):
            break
        start = end - overlap
        # begin the next chunk on a word boundary
        space = text.find(" ", start, end)
        if space != -1:
            start = space + 1
    return out


def chunk_pages(pages: Pages) -> list[tuple[int | None, str]]:
    return [(page, piece) for page, text in pages for piece in split_text(text)]

"""PDF text extraction for datasheets using PyMuPDF (fitz)."""

from pathlib import Path
from typing import Optional

import fitz


def extract_text_from_pdf(pdf_path: str | Path) -> str:
    """Extract all text from a PDF file using PyMuPDF.

    Args:
        pdf_path: Path to the PDF file.

    Returns:
        Extracted text, with page markers.
    """
    doc = fitz.open(str(pdf_path))
    pages = []
    for i, page in enumerate(doc, 1):
        text = page.get_text()
        if text.strip():
            pages.append(f"--- Page {i} ---\n{text}")
    doc.close()
    return "\n\n".join(pages)


def extract_text_pages(pdf_path: str | Path) -> list[tuple[int, str]]:
    """Extract text per page from a PDF.

    Returns list of (page_number, text) tuples.
    """
    doc = fitz.open(str(pdf_path))
    pages = []
    for i, page in enumerate(doc, 1):
        text = page.get_text()
        pages.append((i, text))
    doc.close()
    return pages

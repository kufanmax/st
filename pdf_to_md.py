#!/usr/bin/env python3
"""
Convert PDF documents to Markdown.

The script uses [PyMuPDF](https://pymupdf.readthedocs.io/) for high quality
text extraction. If a page contains no extractable text (e.g. scanned pages), it
falls back to OCR via `pdf2image` and `pytesseract` when these packages are
available.

Usage:
    python pdf_to_md.py input.pdf [-o output.md]

Dependencies:
    pip install pymupdf
    # Optional for OCR
    pip install pdf2image pytesseract
    # OCR requires the Tesseract command-line utility to be installed separately.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional

import fitz  # PyMuPDF

try:  # Optional OCR dependencies
    from pdf2image import convert_from_path
    import pytesseract
except Exception:  # pragma: no cover - optional dependencies
    convert_from_path = None  # type: ignore
    pytesseract = None  # type: ignore


def extract_text(path: Path) -> str:
    """Extract text from *path* and return Markdown string."""
    doc = fitz.open(path)
    parts = []
    for page in doc:  # iterate through PDF pages
        md = page.get_text("markdown")
        if md.strip():
            parts.append(md)
            continue
        # fallback to OCR if available
        if convert_from_path and pytesseract:
            images = convert_from_path(
                path, first_page=page.number + 1, last_page=page.number + 1
            )
            ocr_text = "\n".join(pytesseract.image_to_string(img) for img in images)
            parts.append(ocr_text)
    doc.close()
    return "\n\n".join(parts)


def pdf_to_md(pdf_path: Path, md_path: Optional[Path] = None) -> Path:
    """Convert *pdf_path* to Markdown and write to *md_path*.

    Returns the output path.
    """
    md_text = extract_text(pdf_path)
    out_path = md_path or pdf_path.with_suffix(".md")
    out_path.write_text(md_text, encoding="utf-8")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert PDF to Markdown")
    parser.add_argument("pdf", type=Path, help="Path to the input PDF file")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output Markdown file path (default: same as input)",
    )
    args = parser.parse_args()
    pdf_to_md(args.pdf, args.output)


if __name__ == "__main__":
    main()

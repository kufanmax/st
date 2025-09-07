# PDF to Markdown

This repository provides a small utility `pdf_to_md.py` that converts PDF
files to Markdown.

```bash
python pdf_to_md.py input.pdf -o output.md
```

The script relies on [PyMuPDF](https://pymupdf.readthedocs.io/) for high-quality
text extraction. For scanned PDFs, it can fall back to OCR if `pdf2image` and
`pytesseract` are installed.

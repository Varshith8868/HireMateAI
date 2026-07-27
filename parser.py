"""PDF text extraction utilities using PyMuPDF."""

from __future__ import annotations

import fitz


class PDFParserError(ValueError):
    """Base exception for PDFs that cannot supply usable text."""


class EncryptedPDFError(PDFParserError):
    """Raised when a PDF requires a password."""


class EmptyPDFError(PDFParserError):
    """Raised when a PDF has no extractable text."""


class InvalidPDFError(PDFParserError):
    """Raised for corrupt or non-PDF input."""


def extract_pdf_text(pdf_data: bytes) -> str:
    """Extract normalized text from every page of a valid, unencrypted PDF."""
    if not pdf_data:
        raise InvalidPDFError("The uploaded file is empty or invalid.")

    try:
        document = fitz.open(stream=pdf_data, filetype="pdf")
    except (fitz.FileDataError, RuntimeError, ValueError) as exc:
        raise InvalidPDFError("The uploaded file is not a valid PDF.") from exc

    try:
        if document.needs_pass:
            raise EncryptedPDFError("Password-protected PDFs are not supported.")

        pages = [page.get_text("text").strip() for page in document]
        text = "\n\n".join(page for page in pages if page).strip()
        if not text:
            raise EmptyPDFError("No readable text was found in this PDF.")
        return text
    except fitz.FileDataError as exc:
        raise InvalidPDFError("The uploaded PDF could not be read.") from exc
    finally:
        document.close()

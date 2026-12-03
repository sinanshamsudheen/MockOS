"""PDF text extraction with PyMuPDF. CPU-bound, so it runs in a worker thread."""

from __future__ import annotations

import asyncio

import pymupdf


def _extract(data: bytes) -> str:
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        return "\n".join(page.get_text() for page in doc)


class PyMuPdfTextExtractor:
    async def extract_text(self, data: bytes) -> str:
        return await asyncio.to_thread(_extract, data)

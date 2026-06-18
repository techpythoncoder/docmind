"""
CONCEPT — Document Loaders
─────────────────────────────────────────────────────────────────────────────
Every document type needs a specialized loader because their internal structures
differ:
  PDF  → pages with text blocks (may have scanned content)
  DOCX → paragraphs with formatting
  URL  → HTML with scripts/ads/nav that need stripping

Each loader returns a LoadedDocument with:
  - content:  cleaned plain text
  - metadata: source path, file type, page count, etc.
  (metadata is stored alongside each chunk in the vector DB for filtering later)
"""
from dataclasses import dataclass
from pathlib import Path

import httpx
from bs4 import BeautifulSoup
from docx import Document
from loguru import logger
from pypdf import PdfReader


@dataclass
class LoadedDocument:
    content: str
    metadata: dict


class DocumentLoader:

    # ── PDF ───────────────────────────────────────────────────────────────────
    def load_pdf(self, file_path: str) -> LoadedDocument:
        """
        FLOW: Open PDF → iterate pages → extract text per page
              → label each page [Page N] so citations are traceable
        """
        reader = PdfReader(file_path)
        pages_text = []

        for i, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            if text.strip():
                pages_text.append(f"[Page {i + 1}]\n{text.strip()}")

        content = "\n\n".join(pages_text)
        logger.info(f"PDF loaded: {file_path} | {len(reader.pages)} pages | {len(content)} chars")

        return LoadedDocument(
            content=content,
            metadata={
                "source": file_path,
                "doc_type": "pdf",
                "filename": Path(file_path).name,
                "page_count": len(reader.pages),
            },
        )

    # ── DOCX ──────────────────────────────────────────────────────────────────
    def load_docx(self, file_path: str) -> LoadedDocument:
        """
        FLOW: Open DOCX → extract paragraphs → filter empty ones → join
        python-docx gives us paragraph objects; we only want the text content.
        """
        doc = Document(file_path)
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        content = "\n\n".join(paragraphs)

        logger.info(f"DOCX loaded: {file_path} | {len(paragraphs)} paragraphs")

        return LoadedDocument(
            content=content,
            metadata={
                "source": file_path,
                "doc_type": "docx",
                "filename": Path(file_path).name,
            },
        )

    # ── URL ───────────────────────────────────────────────────────────────────
    async def load_url(self, url: str) -> LoadedDocument:
        """
        FLOW: Fetch HTML → parse with BeautifulSoup → remove noise tags
              → extract visible text
        We remove script/style/nav/footer because they contain code or boilerplate,
        not the actual content we want to index.
        """
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        # Strip non-content elements
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()

        content = soup.get_text(separator="\n", strip=True)
        title = soup.title.string.strip() if soup.title else url

        logger.info(f"URL loaded: {url} | title='{title}' | {len(content)} chars")

        return LoadedDocument(
            content=content,
            metadata={
                "source": url,
                "doc_type": "url",
                "title": title,
            },
        )

    # ── Plain text ────────────────────────────────────────────────────────────
    def load_text(self, content: str, source: str = "raw_text") -> LoadedDocument:
        return LoadedDocument(content=content, metadata={"source": source, "doc_type": "text"})

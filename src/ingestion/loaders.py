"""Step 1: load PDFs, DOCX SOPs and FHIR/JSON into header-tagged sections."""
from __future__ import annotations

import json
import re
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader

from .models import Document, Section

_HEADER = re.compile(r"^\d+\.\s+\S")


def _group(lines: list[str]) -> list[Section]:
    sections, header, buf = [], "Preamble", []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if _HEADER.match(line) and len(line) < 80 and not line.endswith("."):
            if buf:
                sections.append(Section(header, "\n".join(buf)))
            header, buf = line, []
        else:
            buf.append(line)
    if buf:
        sections.append(Section(header, "\n".join(buf)))
    return sections


def load_pdf(path: Path) -> list[Section]:
    lines = []
    for page in PdfReader(str(path)).pages:
        lines += (page.extract_text() or "").splitlines()
    return _group(lines)


def load_docx(path: Path) -> list[Section]:
    lines = []
    for p in DocxDocument(str(path)).paragraphs:
        lines.append(p.text)
    return _group(lines)


def load_fhir(path: Path) -> list[Section]:
    bundle = json.loads(path.read_text())
    lines = []
    for e in bundle.get("entry", []):
        r = e["resource"]
        coding = r["code"]["coding"][0]
        brand = (r.get("synonym") or [""])[0]
        lines.append(f"{coding['display']} (brand {brand}, RxNorm {coding['code']}) is a registered formulary agent.")
    return [Section("1. FHIR Formulary", "\n".join(lines))]


LOADERS = {".pdf": load_pdf, ".docx": load_docx, ".json": load_fhir}


def load_tenant_documents(tenant_dir: Path, tenant: str) -> list[Document]:
    docs = []
    for p in sorted(tenant_dir.iterdir()):
        loader = LOADERS.get(p.suffix)
        if loader:
            docs.append(Document(doc_id=p.stem, tenant=tenant, sections=loader(p)))
    return docs

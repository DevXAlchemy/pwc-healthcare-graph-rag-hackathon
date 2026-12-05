"""Step 2: entity-aware semantic chunking (500 tokens / 50 overlap, headers preserved)."""
from __future__ import annotations

from ..config import get_settings
from .models import Chunk, Document
from .normalizer import count_tokens, decode, encode


def chunk_document(doc: Document, size: int | None = None, overlap: int | None = None) -> list[Chunk]:
    s = get_settings()
    size, overlap = size or s.chunk_size, s.chunk_overlap if overlap is None else overlap
    chunks: list[Chunk] = []
    for sec in doc.sections:
        prefix = sec.header + "\n"
        budget = max(size - count_tokens(prefix), 50)
        buf: list[str] = []
        used = 0

        def flush():
            if buf:
                text = prefix + "\n".join(buf)
                chunks.append(Chunk(f"{doc.doc_id}#c{len(chunks)}", doc.doc_id, doc.tenant, sec.header, text, count_tokens(text)))

        for para in sec.text.split("\n"):  # paragraphs/table rows stay atomic
            n = count_tokens(para)
            if n > budget:  # oversized single block: hard split with overlap
                flush(); buf, used = [], 0
                toks = encode(para)
                step = max(budget - overlap, 1)
                for i in range(0, len(toks), step):
                    text = prefix + decode(toks[i:i + budget])
                    chunks.append(Chunk(f"{doc.doc_id}#c{len(chunks)}", doc.doc_id, doc.tenant, sec.header, text, count_tokens(text)))
                continue
            if used + n > budget:
                tail = buf[-1:] if overlap and count_tokens(buf[-1]) <= overlap else []
                flush()
                buf, used = list(tail), sum(count_tokens(t) for t in tail)
            buf.append(para); used += n
        flush()
    return chunks

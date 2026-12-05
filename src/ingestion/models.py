from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Section:
    header: str
    text: str


@dataclass
class Document:
    doc_id: str
    tenant: str
    sections: list[Section]


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    tenant: str
    header: str
    text: str
    tokens: int
    entity_ids: list[str] = field(default_factory=list)  # chunk -> entities


@dataclass
class Triple:
    head: str
    relation: str
    tail: str
    provenance: str  # chunk_id
    weight: float = 1.0

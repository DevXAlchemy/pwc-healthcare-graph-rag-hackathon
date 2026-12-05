"""Step 1: extract {head, relation, tail, provenance} triples (rules + optional LLM)."""
from __future__ import annotations

import re

from ..config import get_settings
from ..llm import extract_json, get_llm, MockChatModel
from .models import Chunk, Triple
from .normalizer import EntityResolver

RELATIONS = {
    "inhibits": "INHIBITS",
    "is metabolized by": "METABOLIZED_BY",
    "requires dose adjustment in": "REQUIRES_DOSE_ADJUSTMENT_IN",
    "treats": "TREATS",
    "is contraindicated with": "CONTRAINDICATED_WITH",
    "requires prior authorization under": "REQUIRES_PRIOR_AUTH",
    "is billed under": "BILLED_UNDER",
}
_PATTERN = re.compile(r"^(.+?) (" + "|".join(map(re.escape, RELATIONS)) + r") (.+?)\.?$")

PROMPT = (
    "Extract medical knowledge triples from the text. Return ONLY a JSON array of "
    '{{"head": str, "relation": one of {rels}, "tail": str}}. Use only facts stated in the text.\n\nTEXT:\n{text}'
)


def rule_triples(chunk: Chunk) -> list[tuple[str, str, str]]:
    out = []
    for line in chunk.text.split("\n"):
        m = _PATTERN.match(line.strip())
        if m:
            out.append((m.group(1), RELATIONS[m.group(2)], m.group(3)))
    return out


def llm_triples(chunk: Chunk) -> list[tuple[str, str, str]]:
    llm = get_llm(get_settings().extraction_temperature)
    if isinstance(llm, MockChatModel):
        return []
    try:
        reply = llm.invoke(PROMPT.format(rels=sorted(set(RELATIONS.values())), text=chunk.text))
        valid = set(RELATIONS.values())
        return [(t["head"], t["relation"], t["tail"]) for t in extract_json(reply.content) if t.get("relation") in valid]
    except Exception:
        return []


def extract(chunks: list[Chunk], resolver: EntityResolver, use_llm: bool = True) -> list[Triple]:
    for c in chunks:
        resolver.learn(c.text)
    seen: set[tuple[str, str, str, str]] = set()
    triples: list[Triple] = []
    for c in chunks:
        raw = rule_triples(c) + (llm_triples(c) if use_llm else [])
        for h, r, t in raw:
            hid, tid = resolver.resolve(h), resolver.resolve(t)
            key = (hid, r, tid, c.chunk_id)
            if key in seen:
                continue
            seen.add(key)
            triples.append(Triple(hid, r, tid, c.chunk_id))
            for eid in (hid, tid):
                if eid not in c.entity_ids:
                    c.entity_ids.append(eid)
    return triples

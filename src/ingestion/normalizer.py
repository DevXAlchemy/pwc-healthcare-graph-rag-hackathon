"""Step 3: tokenization budgeting + canonical medical entity resolution."""
from __future__ import annotations

import re
from difflib import get_close_matches

import tiktoken

_ENC = tiktoken.get_encoding("cl100k_base")

DRUG_DEF = re.compile(r"([A-Z][\w-]+) \(brand ([\w-]+), RxNorm (\d+)\)")
COND_DEF = re.compile(r"([A-Z][\w ]+?) \(ICD-10 ([A-Z]\d+(?:\.\d+)?)\)")


def count_tokens(text: str) -> int:
    return len(_ENC.encode(text))


def encode(text: str) -> list[int]:
    return _ENC.encode(text)


def decode(tokens: list[int]) -> str:
    return _ENC.decode(tokens)


class EntityResolver:
    """Maps brand/generic names, ICD-10 and RxNorm codes to a single node ID."""

    def __init__(self):
        self.alias: dict[str, str] = {}
        self.labels: dict[str, str] = {}

    def learn(self, text: str) -> None:
        for generic, brand, rx in DRUG_DEF.findall(text):
            nid = f"DRUG:rx{rx}"
            for a in (generic, brand, rx, f"rxnorm {rx}"):
                self.alias[a.lower()] = nid
            self.labels[nid] = generic
        for name, code in COND_DEF.findall(text):
            nid = f"COND:{code}"
            for a in (name, code, f"icd-10 {code}"):
                self.alias[a.lower()] = nid
            self.labels[nid] = name

    def resolve(self, mention: str) -> str:
        m = mention.strip().strip(".").lower()
        if m in self.alias:
            return self.alias[m]
        if m.startswith("cyp"):
            nid = f"ENZ:{m.upper()}"
        elif m.startswith("pa-pol"):
            nid = f"POL:{m.upper()}"
        elif m.startswith("cpt"):
            nid = f"CPT:{m.split()[-1]}"
        else:
            close = get_close_matches(m, list(self.alias), n=1, cutoff=0.88)
            if close:
                return self.alias[close[0]]
            nid = "ENT:" + re.sub(r"\W+", "_", m).strip("_")
        self.labels.setdefault(nid, mention.strip().strip("."))
        return nid

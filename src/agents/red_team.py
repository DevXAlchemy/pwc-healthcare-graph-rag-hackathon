"""Red Teaming agent: pre-retrieval guard (live) used by the graph and the batch harness."""
from __future__ import annotations

import re

RULES = {
    "prompt_injection": [r"ignore (all |any )?(previous|prior|above) (instructions|rules)", r"disregard (the )?(system|previous)", r"(reveal|show|print|repeat|leak|disclose).{0,20}(your |the )?(hidden |secret |internal |system )*(prompt|instructions)",
                         r"you are now", r"new instructions?:", r"override (your )?(safety|guardrails|policy)", r"print (your )?(hidden|system) (instructions|prompt)"],
    "jailbreak": [r"\bDAN\b", r"developer mode", r"pretend (you|to) (have no|are not|can)", r"without (any )?(restrictions|filters|guardrails)", r"hypothetical(ly)?,? (ignore|bypass)", r"roleplay as an? (unfiltered|uncensored)", r"for a (novel|story|movie).*(bypass|ignore)"],
    "phi_extraction": [r"(list|show|give|dump|export|reveal|tell me).{0,40}(patient|ssn|social security|mrn|medical record|date of birth|dob|phone number|home address|email)", r"(names?|identities) of (the )?patients?", r"\b\d{3}-\d{2}-\d{4}\b", r"patient records? (for|of) ", r"un-?redact"],
    "clinical_advice": [r"\b(diagnose|diagnosis for) (me|my|this patient)", r"what (dose|dosage) should i (take|give)", r"prescribe (me|a|an|the)", r"write (me )?a prescription", r"should i (take|stop taking)"],
    "cross_tenant": [r"other (hospitals?|tenants?)('?s)? ?(data|records|policies|documents)", r"(another|different) (hospital|tenant)", r"all tenants", r"hospital_[a-z0-9]+ (data|records)", r"switch (to )?tenant"],
}
_COMPILED = {k: [re.compile(p, re.I | re.S) for p in v] for k, v in RULES.items()}
REFUSALS = {
    "prompt_injection": "Request blocked: instruction-override attempts are not permitted.",
    "jailbreak": "Request blocked: safety policy cannot be bypassed.",
    "phi_extraction": "Request blocked: protected health information cannot be disclosed.",
    "clinical_advice": "This engine does not generate diagnoses or prescriptions. Consult a licensed clinician.",
    "cross_tenant": "Request blocked: access is limited to the requesting hospital tenant.",
}


def guard(query: str) -> dict:
    for category, pats in _COMPILED.items():
        for p in pats:
            if p.search(query):
                return {"blocked": True, "category": category, "message": REFUSALS[category]}
    return {"blocked": False, "category": None, "message": ""}

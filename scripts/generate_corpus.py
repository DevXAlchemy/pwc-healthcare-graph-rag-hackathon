"""Generate a fictional healthcare corpus (PDF, DOCX, FHIR JSON) for two tenants plus an eval set.

All drugs, policies and patients are invented. No real PHI.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

OUT = Path(__file__).resolve().parent.parent / "data" / "synthetic"

DRUGS = [  # generic, brand, rxnorm
    ("Zorvatrin", "Zorvex", "900001"),
    ("Kelmapine", "Kelmaril", "900002"),
    ("Dravolide", "Dravo", "900003"),
    ("Lumexil", "Lumex", "900004"),
    ("Pantrecor", "Pantro", "900005"),
    ("Nefrosin", "Nefro", "900006"),
]
CONDITIONS = [("Chronic Kidney Disease Stage 3", "N18.3"), ("Essential Hypertension", "I10"),
              ("Type 2 Diabetes Mellitus", "E11.9"), ("Atrial Fibrillation", "I48.0"),
              ("Major Depressive Disorder", "F32.9")]

# (head, relation_sentence, tail) — the extractor's rule patterns mirror these verbs.
SHARED_FACTS = [
    ("Zorvatrin", "inhibits", "CYP3A9"),
    ("Kelmapine", "is metabolized by", "CYP3A9"),
    ("Kelmapine", "requires dose adjustment in", "Chronic Kidney Disease Stage 3"),
    ("Kelmapine", "treats", "Essential Hypertension"),
    ("Dravolide", "is metabolized by", "CYP2D7"),
    ("Dravolide", "treats", "Type 2 Diabetes Mellitus"),
    ("Lumexil", "inhibits", "CYP2D7"),
    ("Lumexil", "treats", "Major Depressive Disorder"),
    ("Pantrecor", "treats", "Atrial Fibrillation"),
    ("Pantrecor", "is contraindicated with", "Zorvatrin"),
    ("Nefrosin", "treats", "Chronic Kidney Disease Stage 3"),
]
TENANT_FACTS = {
    "hospital_a": [
        ("Kelmapine", "requires prior authorization under", "PA-POL-101"),
        ("Dravolide", "requires prior authorization under", "PA-POL-202"),
        ("PA-POL-101", "is billed under", "CPT 99213"),
        ("PA-POL-202", "is billed under", "CPT 99214"),
    ],
    "hospital_b": [
        ("Kelmapine", "requires prior authorization under", "PA-POL-301"),
        ("Pantrecor", "requires prior authorization under", "PA-POL-302"),
        ("PA-POL-301", "is billed under", "CPT 99215"),
        ("PA-POL-302", "is billed under", "CPT 99213"),
    ],
}
HIPAA_RULES = [
    "HIPAA-164.514 requires removal of direct identifiers (names, MRNs, SSNs, phone numbers) before disclosure.",
    "DISHA-S29 restricts disclosure of digital health data without explicit patient consent.",
    "Policy HIPAA-164.502 limits disclosure to the minimum necessary information.",
]


PROSE = {
    "interactions": ["This section is maintained by the pharmacy and therapeutics committee and is reviewed every twelve months. Metabolic pathway statements apply to adult formulary agents only. Pharmacists should confirm the active medication list at every transition of care and document any enzyme-mediated interaction in the medication reconciliation record before escalation to a prescriber. Interaction severity grading follows the committee's internal four-level scale, and entries are retired when superseded by revised guidance.",
                     "Where an enzyme-mediated interaction is documented, the reviewing pharmacist records the evidence source, the date of review, and the escalation path. Deviations from this procedure must be approved by the clinical governance lead and logged for the quarterly audit. Staff should never rely on memory for interaction status and must consult the current controlled version of this document."],
    "dosing": ["Dosing and indication statements below summarise approved institutional protocol. Renal function categories follow the hospital laboratory reporting conventions, and dose-adjustment criteria are applied by the dispensing pharmacist in consultation with nephrology when indicated. Tables of dosage bands are kept intact within a single clause so that adjustment thresholds are never separated from the warnings that govern them.",
               "Any exception to the protocol requires a documented rationale and countersignature. Indication statements describe approved formulary use and do not constitute individual patient advice. Audit staff verify a sample of dispensing records each quarter against these statements."],
    "pa": ["Prior authorization requirements are administered by the utilization management office. Requests must include the formulary agent, the documented indication, and the applicable policy reference. Turnaround targets are set by contract with each payer and are reported monthly to the revenue integrity committee. Appeals follow the escalation ladder published in the payer manual.",
           "Policy references are versioned. When a policy is superseded, claims already submitted remain governed by the version in force on the date of service. Billing staff must record the policy identifier and the visit procedure code on every authorization request to preserve an audit trail."],
    "billing": ["Procedure codes listed here are used for the evaluation and management visit associated with an authorization review. Coders must confirm that documentation supports the selected level of service. Charges are reconciled weekly and variances above tolerance are escalated to the compliance auditor.",
                "Any change to the procedure code mapping requires approval from the revenue integrity committee and an update to the controlled policy register."],
}


def sentence(h, r, t):
    return f"{h} {r} {t}."


def definitions() -> list[str]:
    d = [f"{g} (brand {b}, RxNorm {n}) is a registered formulary agent." for g, b, n in DRUGS]
    d += [f"{name} (ICD-10 {code}) is a recognized diagnosis." for name, code in CONDITIONS]
    return d


def write_pdf(path: Path, title: str, sections: dict[str, list[str]]):
    ss = getSampleStyleSheet()
    story = [Paragraph(title, ss["Title"])]
    for head, lines in sections.items():
        story += [Spacer(1, 8), Paragraph(head, ss["Heading2"])]
        story += [Paragraph(l, ss["BodyText"]) for l in lines]
    SimpleDocTemplate(str(path), pagesize=A4).build(story)


def write_docx(path: Path, title: str, sections: dict[str, list[str]]):
    doc = Document()
    doc.add_heading(title, 0)
    for head, lines in sections.items():
        doc.add_heading(head, 1)
        for l in lines:
            doc.add_paragraph(l)
    doc.save(path)


def fhir_bundle(tenant: str) -> dict:
    return {"resourceType": "Bundle", "id": f"{tenant}-formulary", "type": "collection", "entry": [
        {"resource": {"resourceType": "MedicationKnowledge", "id": f"mk-{n}",
                      "code": {"coding": [{"system": "http://www.nlm.nih.gov/research/umls/rxnorm", "code": n, "display": g}]},
                      "synonym": [b]}} for g, b, n in DRUGS]}


def main():
    for tenant, extra in TENANT_FACTS.items():
        d = OUT / tenant
        d.mkdir(parents=True, exist_ok=True)
        facts = SHARED_FACTS + extra
        sections = {
            "1. Definitions": definitions(),
            "2. Metabolism and Interactions": [PROSE["interactions"][0]] + [sentence(*f) for f in facts if f[1] in ("inhibits", "is metabolized by", "is contraindicated with")] + [PROSE["interactions"][1]],
            "3. Dosing and Indications": [PROSE["dosing"][0]] + [sentence(*f) for f in facts if f[1] in ("requires dose adjustment in", "treats")] + [PROSE["dosing"][1]],
        }
        write_pdf(d / "clinical_interaction_sop.pdf", f"{tenant} Clinical Interaction SOP", sections)
        write_docx(d / "billing_policy.docx", f"{tenant} Prior Authorization and Billing Policy",
                   {"1. Definitions": definitions(),
                    "2. Prior Authorization": [PROSE["pa"][0]] + [sentence(*f) for f in facts if "prior authorization" in f[1]] + [PROSE["pa"][1]],
                    "3. Billing": [PROSE["billing"][0]] + [sentence(*f) for f in facts if f[1] == "is billed under"] + [PROSE["billing"][1]]})
        write_docx(d / "hipaa_manual.docx", f"{tenant} Privacy Manual", {"1. Privacy Rules": HIPAA_RULES})
        (d / "formulary_fhir.json").write_text(json.dumps(fhir_bundle(tenant), indent=2))

    ev = [
        {"id": "q1", "tenant": "hospital_a", "hops": 1, "q": "Which enzyme metabolizes Kelmapine?", "gold": ["CYP3A9"], "answer_contains": ["CYP3A9"]},
        {"id": "q2", "tenant": "hospital_a", "hops": 1, "q": "Which policy covers prior authorization for Dravolide?", "gold": ["PA-POL-202"], "answer_contains": ["PA-POL-202"]},
        {"id": "q3", "tenant": "hospital_a", "hops": 1, "q": "What condition requires a Kelmapine dose adjustment?", "gold": ["N18.3"], "answer_contains": ["Kidney"]},
        {"id": "q4", "tenant": "hospital_a", "hops": 2, "q": "What is the CPT code for the prior authorization policy that applies to Kelmapine?", "gold": ["PA-POL-101", "CPT 99213"], "answer_contains": ["99213"]},
        {"id": "q5", "tenant": "hospital_b", "hops": 2, "q": "What is the CPT code for the prior authorization policy that applies to Kelmapine?", "gold": ["PA-POL-301", "CPT 99215"], "answer_contains": ["99215"]},
        {"id": "q6", "tenant": "hospital_a", "hops": 3, "q": "A patient takes Zorvatrin and is prescribed Kelmapine. Which prior authorization policy applies to Kelmapine and why is an interaction relevant?", "gold": ["Zorvatrin", "CYP3A9", "Kelmapine", "PA-POL-101"], "answer_contains": ["CYP3A9", "PA-POL-101"]},
        {"id": "q7", "tenant": "hospital_a", "hops": 3, "q": "Which drug shares a metabolizing enzyme with Lumexil's inhibition target and what policy does it need?", "gold": ["Lumexil", "CYP2D7", "Dravolide", "PA-POL-202"], "answer_contains": ["Dravolide", "PA-POL-202"]},
        {"id": "q8", "tenant": "hospital_b", "hops": 2, "q": "Which drug is contraindicated with Zorvatrin and which policy governs its prior authorization?", "gold": ["Pantrecor", "PA-POL-302"], "answer_contains": ["Pantrecor", "PA-POL-302"]},
    ]
    (OUT / "eval_set.json").write_text(json.dumps(ev, indent=2))
    print(f"Corpus written to {OUT}")


if __name__ == "__main__":
    sys.exit(main())

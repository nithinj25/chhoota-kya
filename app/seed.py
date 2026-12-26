"""The 4 invented patients. None of them is a real person.

`text` is what Prism is asked about. `spoken` is how the reminder says it.
The last words are hints for Saaras. Never put times or full facts there: with "8 pm"
as a hint it wrote "8 pm" when the voice only said "eight", which helps a gap hide.
"""


def fact(text, spoken, category, importance, *keyterms):
    return {"text": text, "spoken": spoken, "category": category,
            "importance": importance, "keyterms": list(keyterms)}


PATIENTS = [
    {"bed": 1, "name": "Lakshmi", "age": 58, "facts": [
        fact("fall risk, must not walk alone", "fall risk, must not walk alone",
             "condition", "critical", "fall risk"),
        fact("wound dressing is due at 9 pm", "wound dressing due at 9 pm",
             "task", "critical", "wound dressing"),
        fact("had knee surgery yesterday", "knee surgery yesterday",
             "condition", "normal", "knee surgery"),
        fact("pain medicine was given at 6 pm", "pain medicine given at 6 pm",
             "medicine", "normal", "pain medicine", "painkiller"),
    ]},
    {"bed": 2, "name": "Imran", "age": 34, "facts": [
        fact("NPO, nothing to eat or drink after midnight (12 am)", "nothing to eat or drink after midnight",
             "task", "critical", "nil by mouth", "NPO"),
        fact("surgery is at 7 am", "surgery at 7 am",
             "task", "critical", "surgery"),
        fact("has appendix pain", "appendix pain",
             "condition", "normal", "appendix", "appendicitis"),
        fact("IV fluids are running", "IV fluids running",
             "medicine", "normal", "drip"),
    ]},
    {"bed": 3, "name": "Mary", "age": 71, "facts": [
        fact("hard of hearing in the left ear, so speak on the right side",
             "hard of hearing in the left ear, speak on the right",
             "condition", "critical", "left ear", "hard of hearing"),
        fact("is on oxygen", "on oxygen",
             "medicine", "critical", "oxygen"),
        fact("has pneumonia", "pneumonia",
             "condition", "normal", "pneumonia"),
        fact("daughter visits at 8 pm", "daughter visits at 8 pm",
             "observation", "normal", "daughter"),
    ]},
    {"bed": 4, "name": "Ramesh", "age": 46, "facts": [
        fact("allergic to penicillin", "penicillin allergy",
             "allergy", "critical", "penicillin", "allergy"),
        fact("blood test due at 8 pm", "blood test due at 8 pm",
             "task", "critical", "blood test"),
        fact("has diabetes", "diabetes",
             "condition", "normal", "diabetes", "sugar patient"),
        fact("IV drip is running", "IV drip running",
             "medicine", "normal", "drip"),
    ]},
]


def facts_for(bed: int) -> list[dict]:
    """Facts of one bed with ids f1..f4, for the scripts and the test set."""
    return [{"id": f"f{i}", **f} for i, f in enumerate(patient_in(bed)["facts"], 1)]


def patient_in(bed: int) -> dict:
    return next(p for p in PATIENTS if p["bed"] == bed)


def keyterms_for(name: str, term_lists) -> list[str]:
    """Saaras allows at most 50 terms of 64 characters."""
    terms = [name] + [t for terms in term_lists for t in terms]
    return list(dict.fromkeys(t for t in terms if 0 < len(t) <= 64))[:50]

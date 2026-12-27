"""The 4 invented patients. None of them is a real person.

`text` is what Prism is asked about. `spoken` is how the reminder says it.
"""


def fact(text, spoken, category, importance):
    return {"text": text, "spoken": spoken, "category": category,
            "importance": importance}


PATIENTS = [
    {"bed": 1, "name": "Lakshmi", "age": 58, "facts": [
        fact("fall risk, must not walk alone", "fall risk, must not walk alone",
             "condition", "critical"),
        fact("wound dressing is due at 9 pm", "wound dressing due at 9 pm",
             "task", "critical"),
        fact("had knee surgery yesterday", "knee surgery yesterday",
             "condition", "normal"),
        fact("pain medicine was given at 6 pm", "pain medicine given at 6 pm",
             "medicine", "normal"),
    ]},
    {"bed": 2, "name": "Imran", "age": 34, "facts": [
        fact("NPO, nothing to eat or drink after midnight (12 am)", "nothing to eat or drink after midnight",
             "task", "critical"),
        fact("surgery is at 7 am", "surgery at 7 am",
             "task", "critical"),
        fact("has appendix pain", "appendix pain",
             "condition", "normal"),
        fact("IV fluids are running", "IV fluids running",
             "medicine", "normal"),
    ]},
    {"bed": 3, "name": "Mary", "age": 71, "facts": [
        fact("hard of hearing in the left ear, so speak on the right side",
             "hard of hearing in the left ear, speak on the right",
             "condition", "critical"),
        fact("is on oxygen", "on oxygen",
             "medicine", "critical"),
        fact("has pneumonia", "pneumonia",
             "condition", "normal"),
        fact("daughter visits at 8 pm", "daughter visits at 8 pm",
             "observation", "normal"),
    ]},
    {"bed": 4, "name": "Ramesh", "age": 46, "facts": [
        fact("allergic to penicillin", "penicillin allergy",
             "allergy", "critical"),
        fact("blood test due at 8 pm", "blood test due at 8 pm",
             "task", "critical"),
        fact("has diabetes", "diabetes",
             "condition", "normal"),
        fact("IV drip is running", "IV drip running",
             "medicine", "normal"),
    ]},
]


def facts_for(bed: int) -> list[dict]:
    """Facts of one bed with ids f1..f4, for the scripts and the test set."""
    return [{"id": f"f{i}", **f} for i, f in enumerate(patient_in(bed)["facts"], 1)]


def patient_in(bed: int) -> dict:
    return next(p for p in PATIENTS if p["bed"] == bed)

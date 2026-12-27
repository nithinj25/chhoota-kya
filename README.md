# Chhoota Kya? ("What got missed?")

A voice app for nurse shift handovers. One nurse briefs the next out loud, in mixed Kannada, Hindi and English. The app then says **what was not mentioned**.

> Most voice apps write down what you say. This one notices what you left out.

![Bed 4 is red: the penicillin allergy and the 8 pm blood test were not mentioned](docs/screenshot.png)

**Prototype. All patients are invented. Not for clinical use. It reminds; the nurse decides.**

Built for the Sarvam Year-End Hackathon 2026, Open Initiative track.

## How it works

1. The nurse taps a bed and talks for up to 28 seconds, or types.
2. **Saaras v4** turns the mixed-language speech into text.
3. **Prism** answers two questions for every fact on the patient's record: was it mentioned, and was it contradicted?
4. Plain code, not a language model, decides: said, missed, wrong, or not sure.
5. **Bulbul v4 Flash** reads out the critical gaps. Smaller gaps stay on screen, because nobody listens to an app that nags.
6. The nurse adds what was missed, and the card turns green.
7. **Sarvam 105B** picks out anything new, such as "fever this evening". Prism double-checks it, the nurse confirms, and it is checked at the next handover.

If a check fails, the card says so. It never shows a fact as said when nobody checked.

## Try it in a minute

Open bed 4 and say or type:

| Say | What happens |
|---|---|
| "Ramesh, sugar patient, drip nadeetide" | Red. It speaks up about the penicillin allergy and the 8 pm blood test. |
| "Penicillin allergy ide, eight o'clock blood test pending" | Green. |
| "Sorry, no allergies" | Red again: that does not match the record. |

## How well it works

Typed handovers, measured on 26 December 2026. Full numbers and every mistake are in [eval/results.md](eval/results.md).

| | 20 kept-aside texts | 73 hard cases |
|---|---|---|
| Left-out facts caught | 13 of 13 | 67 of 74 |
| Left-out facts wrongly marked "said" | 0 | 0 |
| Wrong facts caught | 4 of 4 | 24 of 24 |
| False alarms | 0 of 63 | 3 of 181 |

How far to trust these:

- We wrote the texts ourselves. They are not real handovers.
- The hard cases were used to choose the question wording. The 20 texts were run three times as the wording changed.
- Real voice recordings are still to be measured.

## What we learned about the models

- **Prism needs to know whose handover it is.** When a nurse said "Bed 5 Suresh has the penicillin allergy", the allergy was first credited to Ramesh. Naming the patient in the question fixed it.
- **Wording changed Prism's results a lot.** Asking whether the nurse "said something that conflicts" caught 9 of 18 wrong facts. Asking whether it "contradicts the record" caught 18 of 18.
- **Hint words can hide a gap.** With medical terms as `keyterms`, Saaras wrote "NPO" when nobody had said it. We now send only the patient's name.
- **105B alone was not safe for changing the record.** It sometimes called a condition "finished" because it was mentioned. So it only picks out statements, and Prism decides what they mean.

## Run it

Needs Python 3.12 and a Sarvam API key.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
uvicorn app.main:app
```

Put your key in `.env`, then open http://localhost:8000. The tests need no key: `python -m pytest`.

FastAPI, SQLite and plain HTML, CSS and JavaScript, with no build step. The design, rules and API details are in [docs/SPEC.md](docs/SPEC.md).

## Privacy

Audio goes to Sarvam to be turned into text and is not stored by this app. The text is kept for about two days. Every visitor gets a separate ward. Please do not enter real patient details.

## Limits

- Kannada typed in English letters is weaker than Kannada script, which is how Saaras writes speech.
- New-fact suggestions sometimes miss something.
- It only knows the facts on its record. It gives no medical advice.
- We have no evidence yet on how often handovers miss things in Indian hospitals.

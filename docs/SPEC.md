# Build plan and design notes

This is the working spec for Chhoota Kya. For a short introduction, see the [README](../README.md).

A voice app for nurse shift handovers. It listens while one nurse briefs the next, then says **what was not mentioned**.

> Most voice apps write down what you say. This one notices what you left out.

Built for the Sarvam Year-End Hackathon 2026 (25 to 29 December). Track: Open Initiative.

**Prototype only. All patients are invented. It is not for clinical use. It reminds; the nurse decides.**

---

## 0. Notes for Claude Code

Read this whole file before writing code.

- **Status (26 December):** the code for Steps 1 to 6 is written and tested with a fake Sarvam. All four Sarvam APIs work with real calls, and the typed test set has been run (`eval/results.md`). The voice recordings are still to come. Step 7 has not started.
- Work one step at a time. After each step, run it, show the result, and wait for a go-ahead.
- Explain things in simple language with small examples.
- Keep it small. Do not add anything listed under "Not building" in section 3.
- Sarvam field names in section 8 came from the docs on 26 December 2026. Items marked **CHECK** are not confirmed. Look at the linked docs page before using them, and never guess a field name.
- The API key lives only in `.env`, on the server. Never print it, commit it, or send it to the browser.
- Never show a fact as "said" if the check failed or did not run.
- Commit at the end of every step, and at least once a day.

---

## 1. The problem

Hospital nurses work in shifts. At shift change, the nurse going home tells the next nurse about every patient, out loud, often tired and in a hurry. In Bengaluru this can mix Kannada, Malayalam, Hindi and English in one sentence.

If something is not said, the next nurse may not know it.

**Example.** Asha is finishing a 12-hour shift. She tells Divya that Ramesh has diabetes and his drip is running. She forgets that he is allergic to penicillin and has a blood test due at 8 pm.

**Still to do:** we do not yet have evidence on how often this happens in Indian hospitals. Ask at least one nurse or nursing student: "What gets forgotten at shift change?" Do not put any statistic in the README, video or posts without a source.

## 2. The idea

Compare what **should** be said with what **was** said, and speak up about the gap.

| What the app knows about Ramesh | Did Asha say it? |
|---|---|
| Has diabetes | Yes |
| Drip is running | Yes |
| Allergic to penicillin | **No** |
| Blood test due at 8 pm | **No** |

The app says: *"Bed 4. Not mentioned: penicillin allergy, and blood test due at 8 pm."*

**Why voice:** the handover is already spoken, so typing would only slow it down.

**Why Sarvam:** the speech mixes Indian languages mid-sentence, and Prism gives a probability for each yes/no question instead of free text.

## 3. Scope

**Building**
- 4 invented patients, one bed at a time
- Recording up to 30 seconds per clip, with a typed option as backup
- Hindi, Kannada and English, mixed (Malayalam only if there is time)
- Cards that change colour, and a spoken reminder for critical gaps
- Saving new facts for the next handover, after the nurse confirms
- A test set that measures how well it works

**Not building**
- Logins, real hospital systems or real patient data
- Non-stop listening to a whole ward round
- Medical advice, diagnosis or dose checks
- Native mobile apps

## 4. The full flow

```
SETUP      4 invented patients, each with known facts
               |
1 RECORD   Nurse taps a bed, talks (max 30 s), taps Done
               |
2 HEAR     Saaras: speech -> text
               |
3 CHECK    Prism: for each fact, was it mentioned? was it contradicted?
               |
4 DECIDE   Our code: SAID / MISSED / UNSURE / WRONG
               |
5 SPEAK    Bulbul reads out critical gaps only
               |
6 FIX      Nurse adds what was missed -> repeat 2 to 4 for that new clip
               |
7 LEARN    105B suggests new facts -> nurse confirms -> saved
               |
           Next bed. Saved facts are used at the next handover.
```

### Worked example: Bed 4

**Known facts**

| id | Fact | Importance |
|---|---|---|
| f1 | Allergic to penicillin | critical |
| f2 | Blood test due at 8 pm | critical |
| f3 | Has diabetes | normal |
| f4 | IV drip running | normal |

**1. Record.** "Ramesh, sugar patient, drip nadeetide, fever banthu evening."
(sugar patient = diabetic; drip nadeetide = the drip is running; fever banthu = fever came)

**2. Hear.** Saaras returns the text. We send only the patient's name as a `keyterm`. With medical words as hints too, Saaras wrote "NPO" and "8 pm" when the voice had not said them, and the transcripts were no more readable.

**3 and 4. Check and decide.** These scores are made up for illustration:

| Fact | mentioned | contradicted | Result |
|---|---|---|---|
| Penicillin allergy | 0.03 | 0.02 | MISSED |
| Blood test 8 pm | 0.05 | 0.01 | MISSED |
| Diabetes | 0.96 | 0.01 | SAID |
| Drip running | 0.91 | 0.02 | SAID |

**5. Speak.** Both missed facts are critical, so the card turns red and they are read aloud.

**6. Fix.** The nurse says, "Penicillin allergy ide, eight o'clock blood test pending." Both become SAID and the card turns green.

**7. Learn.** "Fever this evening" is new. 105B suggests it, the nurse taps to confirm, and it is saved.

## 5. Decision rules

Plain code makes the decision, never the language model. For each fact, `m` is the "mentioned" probability and `c` is the "contradicted" probability. Check in this order:

```
if c >= 0.7:                 WRONG
elif m >= 0.7 and c < 0.2:   SAID
elif m <= 0.2 and c < 0.2:   MISSED
else:                        UNSURE
```

If the Prism call fails or a score is missing: **NOT_CHECKED**.

We started with 0.8 and 0.2. On the 40 tuning handovers, 0.7 and 0.2 gave fewer needless questions and no extra mistakes, so those are the limits now. The dangerous mistake is marking a missed fact as SAID, so when in doubt choose UNSURE.

**What each result does**

| Result | Critical fact | Normal fact |
|---|---|---|
| SAID | green tick | green tick |
| MISSED | red, read aloud | yellow, screen only |
| WRONG | red, read aloud as a mismatch | yellow, screen only |
| UNSURE | question on screen: "Did you mention X?" | same |
| NOT_CHECKED | grey, with a retry button | grey, with a retry button |

Normal gaps stay silent because nurses would soon ignore an app that nags.

**Card colour.** Use the first that applies:
1. Any critical fact MISSED or WRONG: **red**
2. Any NOT_CHECKED: **grey**
3. Any UNSURE: **blue**
4. Any normal fact MISSED or WRONG: **yellow**
5. All SAID: **green**

Always show a word or icon with the colour, so it works for colour-blind users.

## 6. Rules for the fix step

Check only the **new clip**, not the old and new text joined together. If the nurse first says "no allergies" and then corrects it, joined text would keep looking contradictory.

- A fact already SAID stays SAID, unless the new clip contradicts it (`c >= 0.7`), which makes it WRONG.
- Any other fact is updated only if the new clip makes it SAID or WRONG. Otherwise it keeps its old result.
- The nurse can also tap "Yes, I said it" or "Noted" to clear a fact. Save that as `confirmed_by_tap`, separate from SAID, and count it as cleared for the card colour.
- Checking a clip again (after a failure or a correction) removes the taps for that handover, because the new scores may show a contradiction the nurse has not seen.
- While any clip is still unchecked, the card is grey unless it is red. It can never be green.

## 7. Rules for the learn step

105B compares the transcript with the known facts and suggests changes:

- `add`: a new fact ("Fever this evening")
- `update`: a changed fact ("Drip now stopped")
- `resolve`: a finished task ("8 pm blood test done")

On its own, 105B was not reliable at this: it sometimes called a fact "finished" just because it was mentioned. So 105B only picks out the statements and their exact words. Prism then decides which record entry each one is about, and whether it is new, changed or done. Anything Prism is unsure about is dropped.

Nothing is saved until the nurse confirms. Every suggestion must include the exact words it came from. If those words are not in the transcript, code throws the suggestion away. New facts start as `normal`, and the nurse can mark them critical. An updated fact stays critical if the old one was. A bed holds at most 20 facts.

## 8. Sarvam APIs

Base URL: `https://api.sarvam.ai`. Header: `api-subscription-key: <key>`.
Docs index: https://docs.sarvam.ai/llms.txt

### Saaras v4: speech to text
`POST /speech-to-text`, multipart form. [Docs](https://docs.sarvam.ai/api-reference/speech-to-text/transcribe)

| Field | Value |
|---|---|
| `file` | the audio; WebM, Opus, MP4/M4A and WAV are accepted |
| `model` | `saaras:v4` |
| `mode` | `codemix` |
| `language_code` | `unknown` to auto-detect, or `kn-IN`, `hi-IN`, `en-IN`, `ml-IN` |
| `keyterms` | JSON array in one field, max 50 terms of 64 characters |

- Max 30 seconds per clip. Stop recording at 28 seconds.
- Response: `transcript`, `language_code`, `language_probability`.
- `codemix` writes English words in Latin letters and Indian words in their own script.

### Prism: yes/no decisions
`POST /v2/systemone`, JSON. [Docs](https://docs.sarvam.ai/api/token-factory/decisions-api), [reference](https://docs.sarvam.ai/api-reference/decisions/systemone)

```json
{
  "model": "sarvam-prism",
  "state": "This is the nurse's handover for Ramesh in bed 4. The nurse said: Ramesh, sugar patient, drip nadeetide...",
  "questions": {
    "f1_mentioned": {
      "type": "noul",
      "instructions": "The record of Ramesh (bed 4) says: allergic to penicillin. Did the nurse mention this about Ramesh in the handover?"
    },
    "f1_contradicted": {
      "type": "noul",
      "instructions": "The record of Ramesh (bed 4) says: allergic to penicillin. Does what the nurse says about Ramesh contradict the record?"
    }
  }
}
```

Response shape (made-up scores):

```json
{ "answers": { "f1_mentioned": { "type": "noul", "noul": 0.03 },
               "f1_contradicted": { "type": "noul", "noul": 0.02 } } }
```

- **Wording matters, and it was chosen by testing (26 December):**
  - Asking whether the nurse "said something that conflicts with this fact" caught 9 of 18 wrong facts. Asking whether it "contradicts the record" caught 18 of 18.
  - "Did the nurse say this?" scored 0.18 for "Blood test eight o'clock". "The record says... did the nurse mention this?" fixed it.
  - Without the patient's name, a fact said about another patient ("Bed 5 Suresh has the penicillin allergy") was credited to this one. In 12 texts written to provoke this, 9 of 14 left-out facts came back as SAID. Naming the patient in the state and in the question brought that to 0.
- We send no `criteria`. In our tests, changing their text did not change the scores of these yes/no questions.
- `"noul"` is the correct spelling. It is a yes probability from 0 to 1.
- Send all of a patient's questions in one request. An unknown key returns 422.
- Pay-as-you-go limit: 120 requests a minute (rate limits page, 26 December).

### Sarvam 105B: suggesting new facts
`POST /v1/chat/completions`, OpenAI style. [Docs](https://docs.sarvam.ai/api-reference/chat/chat-completions-v1)

- Model: `sarvam-105b-conversations`. It runs without reasoning, so it is faster.
- Use `response_format` with `type: "json_schema"` so it returns fixed fields: `action`, `fact_id`, `text`, `quote`.
- `json_schema` works with this model (tried 26 December).

### Bulbul v4 Flash: text to speech
`POST /text-to-speech`, JSON. [Overview](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/overview), [voices](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/voices)

- `model`: `bulbul:v4-flash`. Always set it, because the default is v3.
- `text`, `speaker`, `output_audio_codec` (`mp3` or `wav`).
- `speaker` example: `simran_en_customer` (Indian English).
- Response: `audios`, a list of base64 strings.
- The language field is `language_code` (API reference, 26 December).
- **CHECK** the voices page for Hindi and Kannada speaker IDs.

The spoken sentence comes from a fixed template in our code, not from 105B. Start with English. Get a native speaker to check any Hindi or Kannada template.

## 9. Architecture

```
Browser (one page: cards, mic, typed input)
      |  audio or text
FastAPI server  ----->  Sarvam: Saaras, Prism, 105B, Bulbul
      |
SQLite (sessions, patients, facts, clips, results)
```

**Stack:** Python with FastAPI, `httpx` for API calls, SQLite, and plain HTML, CSS and JavaScript with no build step.

### Folders

```
chhoota-kya/
  README.md
  docs/SPEC.md          this file
  .env.example          SARVAM_API_KEY=
  .gitignore            includes .env and *.db
  requirements.txt
  app/
    main.py             routes
    sarvam.py           all Sarvam calls, timeouts, one retry
    decide.py           sections 5 and 6; no network calls
    learn.py            section 7
    speech.py           spoken templates
    db.py               tables and queries
    seed.py             the 4 invented patients
  web/
    index.html  app.js  style.css
  tests/
    test_decide.py      every rule and limit
    test_app.py         the whole flow with a fake Sarvam
  scripts/
    step1_prism.py      does Prism separate said from left out?
    step2_speech.py     does the patient's name help Saaras?
  recordings/           your voice clips (not committed) and what to say
  eval/
    handovers.jsonl     60 typed handovers
    messy.jsonl         73 hard cases: other patients, corrections, slang
    voice.csv           answers for the voice clips
    run_eval.py
    results.md          written by run_eval.py
```

### Tables

| Table | Columns |
|---|---|
| `sessions` | id, created_at, checks_used |
| `patients` | id, session_id, bed, name, age |
| `facts` | id, patient_id, text, category, importance, status (`active` or `resolved`) |
| `clips` | id, patient_id, transcript, language, source (`voice` or `typed`), created_at |
| `results` | id, clip_id, fact_id, mentioned, contradicted, result, confirmed_by_tap |

`category`: allergy, condition, medicine, task or observation.

Each patient also has a `handover` number, each clip records which handover it belongs to, and each fact has a first and last handover. That is how a fact learned today is checked next time without changing today's card. A `daily_usage` table holds the site-wide limit.

### Routes

| Route | Does |
|---|---|
| `POST /api/session` | Creates a private ward with the 4 patients |
| `GET /api/ward` | Returns patients, facts and card colours |
| `POST /api/beds/{id}/clip` | Takes audio or text; returns transcript, results and colour |
| `POST /api/beds/{id}/confirm` | Clears a fact by tap |
| `GET /api/beds/{id}/speech` | Returns audio for the critical gaps |
| `POST /api/beds/{id}/suggest` | Returns suggested new facts |
| `POST /api/beds/{id}/facts` | Saves the suggestions the nurse confirmed |
| `POST /api/beds/{id}/clips/{clip_id}/recheck` | Retries a failed check, or checks corrected text |
| `POST /api/beds/{id}/next` | Starts the next handover for this bed |
| `POST /api/reset` | Restores the original ward |

### Important details
- **Every visitor gets their own ward**, so two judges do not change each other's cards.
- **Protect the credits:** limit each session to 40 checks and the whole site to 1,000 calls to Sarvam a day, retries included (`DAILY_CALLS`).
- **Do not store audio.** Send it to Sarvam, keep the text, drop the audio.
- The microphone needs HTTPS, except on localhost.
- Show the result cards as soon as they are ready. Do not wait for the voice.

### When something fails

| Problem | What to do |
|---|---|
| No microphone permission | Show the typed input |
| Empty or strange transcript | Show it, and offer retry or edit |
| Prism fails or times out | Mark facts NOT_CHECKED (grey), offer retry |
| Bulbul fails | Show the sentence as text |
| 105B fails | Skip suggestions; the check still works |

### The 4 invented patients

| Bed | Patient | Critical facts | Normal facts |
|---|---|---|---|
| 1 | Lakshmi, 58 | Fall risk, must not walk alone; wound dressing due at 9 pm | Knee surgery yesterday; pain medicine given at 6 pm |
| 2 | Imran, 34 | Nothing to eat or drink after midnight; surgery at 7 am | Appendix pain; IV fluids running |
| 3 | Mary, 71 | Hard of hearing in the left ear, speak on the right; on oxygen | Has pneumonia; daughter visits at 8 pm |
| 4 | Ramesh, 46 | Allergic to penicillin; blood test due at 8 pm | Has diabetes; IV drip running |

If possible, ask a nurse whether these look realistic.

## 10. Testing

### Hard cases: `eval/messy.jsonl`
73 texts written to break the check. They were used to choose the question wording, so their score is not independent proof. The voice recordings are.

### Unit tests: `decide.py`
No network. Cover every branch, the exact limits (0.7 and 0.2), missing scores, the fix rules and every card colour.

### Test handovers: `eval/`
Write 60 text handovers in Hindi, Kannada, English and mixed:
- 40 with one fact left out
- 10 complete, with nothing left out (to catch false alarms)
- 10 with one fact said wrongly

Each line of `handovers.jsonl` holds the bed, the text, the languages, and the correct result for every fact.

Tune the limits on 40 of them (27 left-out, 7 complete, 6 wrong). Keep the other 20 untouched and report the final numbers from those.

| Measure | Meaning |
|---|---|
| Gaps caught | Of the facts left out, how many were MISSED |
| Dangerous misses | Of the facts left out, how many were called SAID |
| False alarms | Of the facts that were said, how many were called MISSED or WRONG |
| Unsure rate | How often it had to ask |
| Time | From tapping Done to seeing the cards |

Also record at least 10 handovers with a real voice and report them separately, because speech mistakes only show up there. Publish the real numbers, including the bad ones.

## 11. Build order

### Step 1: prove the core works (26 December)
Write a small script. Send Bed 4's facts and 5 typed handovers (English, Hinglish and Kannada-English) to Prism. Print the scores and the time taken.
**Done when:** left-out facts score clearly lower than said facts. If they do not, fix the question wording before building anything else.

### Step 2: speech (26 December)
Record 5 clips and send them to Saaras, with and without `keyterms`.
**Done when:** names, medicines and times are readable in most clips.

### Step 3: Bed 4 from start to finish (26 to 27 December)
`decide.py` with tests, the server, and one card with the mic and typed input.
**Done when:** leaving out the allergy turns the card red, and saying it turns the card green.

### Step 4: whole ward (27 December)
4 beds, spoken gaps, private sessions, failure states and credit limits.
**Done when:** a friend can use it on their phone without help.

### Step 5: learn step (27 to 28 December)
Suggestions from 105B, nurse confirms, facts used at the next handover.
**Done when:** a new fact, left out next time, is caught.

### Step 6: testing (28 December)
Build the test set, tune the limits, write `results.md`.

### Step 7: ship (29 December)
Deploy, record the video, finish the README, submit by evening.

**If time runs out,** cut in this order: Malayalam, the learn step, Hindi and Kannada voices. Never cut the test numbers or the typed backup.

## 12. Run it

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
uvicorn app.main:app --reload
```

Add your Sarvam key to `.env`, then open http://localhost:8000.

```bash
python -m pytest                 # no network, no credits
python -m scripts.step1_prism    # 5 typed handovers
python -m scripts.step2_speech   # your clips, with and without the patient's name
python -m eval.run_eval tune     # 40 texts, to choose the limits
python -m eval.run_eval test     # 20 kept aside, writes eval/results.md
python -m eval.run_eval messy    # 73 hard cases, writes eval/results.md
python -m eval.run_eval voice    # your clips, writes eval/results.md
```

## 13. Budget

Balance on 26 December: 1,100 credits. One credit looks like about ₹1, but **check** this on the Usage page after the first few calls.

Prices before tax: Saaras ₹0.49 a minute, Bulbul v4 Flash ₹2 per 1,000 characters, Prism ₹4 per million input tokens, 105B ₹10 in and ₹25 out per million tokens.

One full patient check should cost about ₹0.60, mostly speech. The text tests use only Prism, so they cost very little.

## 14. Demo video (about 90 seconds)

1. **0 to 10 s:** "This nurse just finished a 12-hour shift. She is about to forget something."
2. **10 to 35 s:** She describes Bed 4 in mixed Kannada and English, and leaves out the allergy.
3. **35 to 50 s:** The card turns red and the app speaks. She adds it, and the card turns green.
4. **50 to 65 s:** She says "no allergies" for another try, and the app catches the mismatch.
5. **65 to 80 s:** The real test numbers, on screen.
6. **80 to 90 s:** "Most voice apps write what you say. This one hears what you didn't."

Say clearly that the patients are invented.

## 15. Hackathon checklist

- [ ] Public GitHub repo, with commits every day
- [ ] Final submission before **12 AM IST on 30 December** (29 December is the last full day)
- [ ] Watch Discord for the final submission form
- [ ] Working live link
- [ ] Demo video
- [ ] README with setup steps and test results
- [ ] Posts tag @SarvamAI and @SarvamForDevs with #SarvamYearEndHackathon
- [ ] Product feedback form filled in
- [ ] At least one nurse or nursing student has seen it

Judges' review is 90% of the score and the leaderboard is 10%. The judging criteria are not published.

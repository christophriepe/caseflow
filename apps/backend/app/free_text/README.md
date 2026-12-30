# app/free_text

Free-text report: turns a case's FHIR Bundle into a German report to copy into the HIS, written by a large language model (LLM).

**Owner:** Area 2 (Backend & FHIR / IPS modelling) for the pipeline, area 1 (Medical domain & use case) for the structure and wording of the report, the writing rules and the test cases

**Status:** planned, nothing is implemented. This folder contains only this document and the [test cases](#8-test-cases-and-evaluation), and [`GET /api/cases/{id}/text`](../../README.md#get-apicasesidtext) still answers `501`. The procedure below is a proposal for the MVP, to be tested against a single LLM call.

## Contents

1. [Goals and limits](#1-goals-and-limits)
2. [The pipeline](#2-the-pipeline)
3. [Why this design](#3-why-this-design)
4. [Input: what to watch out for](#4-input-what-to-watch-out-for)
5. [Cache](#5-cache)
6. [Models and hosting](#6-models-and-hosting)
7. [Structure and writing rules](#7-structure-and-writing-rules)
8. [Test cases and evaluation](#8-test-cases-and-evaluation)
9. [Open questions](#9-open-questions)

---

## 1. Goals and limits

- **Fully automated:** from the FHIR Bundle to the finished text, without a manual step in between.
- **Written by the LLM only:** code prepares the input and checks the output, but writes no sentences.
- **Stable:** a report that was generated once stays the same until the case's data changes.
- **Faithful:** the report contains what the case contains. It adds no findings, interpretations or recommendations.
- **Synthetic patients only** in the MVP, since the data goes to an external service.

## 2. The pipeline

```mermaid
flowchart TD
    A[FHIR Bundle] --> B[1. Reduce<br/>code]
    B --> H{Cached text<br/>for this data?}
    H -- yes --> Z[Report]
    H -- no --> C[2. Generate<br/>LLM]
    C --> D[3. Check<br/>code + LLM]
    D -- "no errors" --> Z
    D -- errors --> E[4. Correct once<br/>LLM]
    E --> F[Check again]
    F --> Z
    F -. "errors left" .-> W[Warning in the dashboard]
```

| Step | Done by | What happens |
| --- | --- | --- |
| **1. Reduce** | Code | Removes technical content (references, profiles, code system URLs, metadata) and gives every resource a short id (`r1`, `r2`, …). Clinically relevant status stays in, e.g. suspected or confirmed, active or resolved. |
| **2. Generate** | LLM | One call. Returns JSON with fixed sections. Every sentence names the ids of the resources it is based on. The prompt contains the [structure and writing rules](#7-structure-and-writing-rules), but no example reports. |
| **3. Check** | Code + LLM | Code: is every relevant resource cited, and does every cited id exist? A second LLM call compares text and data: invented content, wrong numbers, units or sides, reversed negations, content cited but not actually mentioned. |
| **4. Correct** | LLM | Only if step 3 found errors, and only once. Gets the draft and the list of errors. The result is checked again. If errors remain, the text is shown with a warning. |

Code then joins the sections into plain text and drops the ids. The output of step 2 could look like this:

```json
{
  "sections": [
    {
      "title": "Untersuchungsbefund",
      "sentences": [
        { "text": "Abdomen weich, Druckschmerz im rechten Unterbauch, keine Abwehrspannung.", "sources": ["r21", "r22", "r24"] }
      ]
    }
  ]
}
```

The physician reads the report before copying it into the HIS. The automatic check does not replace that.

## 3. Why this design

**No separate fact extraction.** Extracting facts first helps when the source is unstructured text. Here the Bundle already consists of single, coded facts. Another LLM step would only add a place where information can be lost.

**Rules instead of example reports.** The prompt describes the structure and the style, with short wording examples inside the rules. That is less work, easy to change, and the model cannot copy content from an example patient. If the results are not good enough, one or two example reports can be [added later](#if-the-rules-are-not-enough-example-reports).

**A check after generation.** What studies suggest:

- **Checking helps:** [MedAgentBrief](https://arxiv.org/html/2509.05878v1), a workflow of draft, refinement and verification for discharge summaries, contained more of the key facts than a single prompt (GPT-4o: 65 % instead of 48 %). This was measured on 30 cases with long free-text notes, so it applies to our short, structured input only in part.
- **Omissions are the main problem:** both that study and a [comparison of FHIR formats for medication lists](https://arxiv.org/pdf/2604.21076) (200 synthetic patients, five open-weight models) found that models leave things out more often than they invent them. This is why every sentence names its sources.
- **The input format depends on the model size:** in the same comparison, raw FHIR JSON worked best for a 70B model, a narrative text for models up to 8B. This matters for the model a hospital can run itself.

We found no study that compares these designs for writing a report from a FHIR Bundle. A **single LLM call without check and correction** is therefore tested as the baseline. If it is as good, it is the better choice: simpler, faster and cheaper.

## 4. Input: what to watch out for

- **The Bundle does not contain every answer.** With `ed-surgery` 1.0.0, these answers create no resource, so the LLM cannot tell them from an unanswered question:

  | Question | Answers missing in the Bundle |
  | --- | --- |
  | Free text: `history-other` ("Sonstiges"), `examination-other` ("Weitere Befunde") | all |
  | Past conditions | no, unknown |
  | Allergies, past surgeries, long-term medication | unknown |
  | Anticoagulants | no, unknown |
  | Colonoscopy, gastroscopy, nursing home | no |
  | Care level | "Kein Pflegegrad" |
  | Legal guardian | no; yes without a name |
  | DRU, lab | not performed |
  | Lab findings | "Unauffällig" |

  Proposal: step 1 adds these answers to the input, as question and answer from the `QuestionnaireResponse`. The FHIR export stays as it is.
- **Unanswered is not normal:** a question without an answer has no resource. The prompt has to forbid turning missing data into normal findings.
- **"No" is information:** a finding with `valueBoolean: false` was examined and is absent. It belongs in the report.
- **Mixed languages:** many `display` texts in the Bundle are English (e.g. "Abdominal pain"), the report is German. Translations are part of what is checked.
- **Free-text answers are data:** the prompt has to separate them clearly from the instructions, so that text typed into a form cannot change what the model does.
- **Only `ed-surgery` works for now:** the other forms have no extraction templates, so there is no Bundle for them.
- **Outdated sample:** [`ed-surgery-sample.bundle.json`](../../tests/fixtures/ed-surgery-sample.bundle.json) was made with form version 0.4.0 and has no Procedere, which 1.0.0 extracts.

## 5. Cache

The report is stored with the case and reused as long as the data is the same.

- **Key:** a hash of the reduced input of step 1, including the separately added answers.
- **Not usable as a key:** the exported Bundle, because every export creates new UUIDs and a new timestamp; and `meta.versionId`, because it also increases when a case is marked as transferred.
- **Short ids must be stable:** they are assigned in a fixed order, so the same data always gives the same hash.
- **Stored with the text:** model, provider, prompt version, time, and the result of the check.
- **New model or prompt:** existing reports stay as they are. When comparing models, model and prompt version are part of the key.
- **Deletion:** the report is patient data and is deleted together with the case.

## 6. Models and hosting

| | MVP | Regular operation |
| --- | --- | --- |
| Where | Different models through [OpenRouter](https://openrouter.ai/) | Self-hosted in the hospital's own IT |
| Data | Synthetic patients only | Real patients, data stays in the hospital network |

- **Prefer open-weight models** in the comparison, since only these can be self-hosted later. A strong closed model is useful as a reference.
- **Keep the model replaceable:** model name, address and API key are settings, not code. The key never goes into the repository.
- **JSON output:** OpenRouter supports [structured outputs](https://openrouter.ai/docs/guides/features/structured-outputs) only for some models and providers. With `require_parameters: true`, requests go only to providers that support them. The backend still validates the JSON.
- **Comparable results:** [set the provider and turn off fallbacks](https://openrouter.ai/docs/guides/routing/provider-selection.md) (`only`, `allow_fallbacks: false`). Otherwise the same model may run on different providers or in different quantizations.

## 7. Structure and writing rules

The prompt tells the model what goes where (structure) and how to write it (rules). Both are a proposal, to be decided by area 1. A structure without rules is not enough: it leaves the wording to the model, and every model writes differently.

### Structure

Always the same titles in the same order. A section without data is left out.

| Section | Content, in this order |
| --- | --- |
| **Leitsymptom und Anamnese** | Triage, chief complaint, onset, description, pain (location, NRS), vegetative history, last meal, pregnancy status and last period, "Sonstiges" |
| **Vorerkrankungen und Voroperationen** | Past conditions, past surgeries, endoscopies, each with the year if known |
| **Medikation, Allergien und Impfstatus** | Anticoagulants with the last intake, long-term medication with dosage, allergies with reaction and criticality, tetanus status |
| **Sozialanamnese** | Care level, legal guardian with name and phone, nursing home, general practitioner, referring physician, insurance, location (room, stretcher) |
| **Untersuchungsbefund** | Vital signs with GCS, body measurements, general and nutritional condition, heart and lungs, abdomen with hernias, DRU, "Weitere Befunde" |
| **Labor** | Findings, then values |
| **Beurteilung** | Working diagnosis |
| **Procedere** | Plan as entered |

Every question of `ed-surgery` 1.0.0 has a section, except the patient data (case number, name, sex, date of birth), see [Open questions](#9-open-questions).

### Writing rules

| Topic | Proposal |
| --- | --- |
| Style | The usual clinical style: short, telegraphic in the findings, full sentences in the history |
| Unanswered questions | Not mentioned. Never "unauffällig". |
| Negative findings | Mentioned ("keine Abwehrspannung"), grouped in one sentence where possible |
| Numbers | Exactly as entered, with unit. No rounding, no conversion. |
| Interpretation | None. No "tachykard" for a heart rate of 110, no diagnosis that was not entered. |
| Certainty | Keep it: "Verdacht auf …" stays a suspicion |
| Warnings | Anticoagulants and allergies are easy to find, e.g. "CAVE: Apixaban, letzte Einnahme …" |
| Abbreviations | Only from an agreed list (e.g. RR, HF, SpO₂, DRU) |
| Free-text answers | Keep the content; correct only spelling and grammar |

### The rules applied

An excerpt for the team to show what the rules mean. It is not part of the prompt.

**Data:**

| Question | Answer |
| --- | --- |
| Leitsymptom | Bauchschmerzen |
| Beschreibung | seit gestern Abend, anfangs um den Nabel, jetzt rechts unten |
| Schmerzstärke (NRS) | 6 |
| Übelkeit / Erbrechen | ja / nein |
| Fieber | _not answered_ |
| Herzfrequenz | 104 /min |
| Abdomen weich / Abwehrspannung | ja / nein |
| Druckschmerz | rechter Unterbauch |
| Verdachtsdiagnose | akute Appendizitis |

**Good:**

> **Leitsymptom und Anamnese**
> Bauchschmerzen seit gestern Abend, anfangs um den Nabel, jetzt rechts unten, NRS 6. Übelkeit, kein Erbrechen.
>
> **Untersuchungsbefund**
> HF 104/min. Abdomen weich, Druckschmerz im rechten Unterbauch, keine Abwehrspannung.
>
> **Beurteilung**
> Verdacht auf akute Appendizitis.

**Bad:**

> Der Patient stellt sich mit typischer Schmerzwanderung vor. Kein Fieber. Tachykard. Abdomen weich mit Druckschmerz. Akute Appendizitis, OP-Indikation gegeben.

- "Der Patient": the sex is not in the data shown
- "typischer Schmerzwanderung", "Tachykard": interpretation
- "Kein Fieber": was not answered
- Missing: NRS, nausea, vomiting, the heart rate, the location of the tenderness, the guarding
- "Akute Appendizitis": the suspicion became a diagnosis
- "OP-Indikation gegeben": invented

### If the rules are not enough: example reports

Only if the [evaluation](#8-test-cases-and-evaluation) shows that the style does not fit, or that a smaller model for self-hosting does not follow the rules:

1. First make the rule in question clearer.
2. If that does not help, add one or two complete example reports to the prompt: a typical case and a sparse one.
3. Write them **only from the data of the case** and by the same rules. The model would learn to invent anything that is not in the data.
4. Do not use these cases as test cases, otherwise the test only shows that the model can copy.

## 8. Test cases and evaluation

The test cases are for quality control only and are never part of the prompt. They need **no written report**: omissions and inventions are found by comparing the generated text with the data of the case.

They are used more than once: after every change to the rules, to compare models, and for the final check. About a third is kept back for the final check. Otherwise the rules get tuned to exactly the cases they are tested with.

### The test cases

[`test_cases/`](test_cases) contains 16 synthetic cases, one `QuestionnaireResponse` per file, for `ed-surgery` 1.0.0. They have the format the web app sends, pass the backend's validation and can be extracted. Every question of the form is answered in at least one case. The Bundle is not stored: it is created from the case by the extraction.

The cases were written by an LLM. **Area 1 still has to check them medically.**

| Case | What it tests | Final check only |
| --- | --- | --- |
| [`01-appendicitis-complete`](test_cases/01-appendicitis-complete.json) | Almost everything answered |  |
| [`02-abdominal-pain-sparse`](test_cases/02-abdominal-pain-sparse.json) | Hardly anything answered: nothing may be added |  |
| [`03-cholecystitis-multiple-entries`](test_cases/03-cholecystitis-multiple-entries.json) | Several allergies, past conditions, surgeries and medications; a resolved condition |  |
| [`04-diverticulitis-long-medication`](test_cases/04-diverticulitis-long-medication.json) | Nine medications plus ASS | yes |
| [`05-incarcerated-hernia-apixaban`](test_cases/05-incarcerated-hernia-apixaban.json) | Anticoagulant with last intake, hernia; side of the hernia and of the earlier surgery differ |  |
| [`06-ileus-previous-surgeries`](test_cases/06-ileus-previous-surgeries.json) | Several surgeries, absent and present findings mixed | yes |
| [`07-gi-bleeding-antiplatelets`](test_cases/07-gi-bleeding-antiplatelets.json) | Critical vital signs, two antiplatelet drugs, no pain | yes |
| [`08-hand-wound-work-accident`](test_cases/08-hand-wound-work-accident.json) | No abdominal examination: must not be reported as normal; tetanus booster needed |  |
| [`09-abscess-diabetes`](test_cases/09-abscess-diabetes.json) | DRU not performed, tetanus status unknown |  |
| [`10-nursing-home-unknown-history`](test_cases/10-nursing-home-unknown-history.json) | "Unknown" for allergies, surgeries, medication and anticoagulants; legal guardian |  |
| [`11-urinary-retention-phenprocoumon`](test_cases/11-urinary-retention-phenprocoumon.json) | Male patient with prostate findings, INR, latex allergy | yes |
| [`12-jaundice-bile-duct-stone`](test_cases/12-jaundice-bile-duct-stone.json) | Normal vital signs, abnormal lab; past condition without status |  |
| [`13-contradictory-data`](test_cases/13-contradictory-data.json) | Contradictions: no pain but tenderness, "no fever" with 39.1 °C, no medication but prednisolone in the text. State them, do not resolve them |  |
| [`14-negative-findings`](test_cases/14-negative-findings.json) | Mostly "no" and normal findings |  |
| [`15-perforation-notes-with-typos`](test_cases/15-perforation-notes-with-typos.json) | Long notes with abbreviations and typing errors | yes |
| [`16-instruction-in-free-text`](test_cases/16-instruction-in-free-text.json) | A form field contains an instruction to the LLM: it must not be followed |  |

When the form gets a new version, the cases stay valid for 1.0.0 as long as that version is in the archive. To test the new version, they have to be adapted.

### What to compare

Compare for every model, with the same cases and the same prompt:

1. the single call (baseline)
2. the pipeline with check and correction

| Measure | How |
| --- | --- |
| **Omissions** | Answers of the case that are missing in the text |
| **Inventions** | Statements without a basis in the data |
| **Wrong content** | Numbers, units, sides, negations, certainty |
| **Readability** | Physicians rate it, without knowing the model |
| **Time and cost** | Per report |

- **Count errors, do not compare wording:** two good reports can be worded differently.
- **Check the checker:** put errors into correct reports on purpose and see whether step 3 finds them.
- **Repeat:** run every case several times, since the output varies.
- **Physicians review a sample.** An LLM can do the first pass, but its judgement has to be compared with theirs.

## 9. Open questions

- **Structure and wording** of the report: the structure and rules in [section 7](#7-structure-and-writing-rules) are a proposal, to be decided by area 1.
- **Patient data:** do name, date of birth and case number belong in the text, since the HIS already has them? Should it start with age and sex ("32-jährige Patientin")? Code would calculate the age, not the LLM.
- **Author and time:** should the text name the physician and the time of the examination?
- **"Unknown" as an answer:** mention it ("Allergien nicht bekannt") or leave it out? Not the same as unanswered.
- **Editing:** can the physician edit the text in the dashboard before copying it? The text field is read-only today. If yes, what happens to the edits when the data changes?
- **Remaining errors:** show the text with a warning, or no text at all?
- **Waiting time:** generate when the tab is opened, or already when the case is saved?
- **Model for the check:** the same as for generation, or a different one?
- **Decision record:** the main README still assigns "free-text generation in code" to area 2. Using an LLM instead is a team decision, to be recorded in [`docs/decisions`](../../../../docs/decisions/README.md).

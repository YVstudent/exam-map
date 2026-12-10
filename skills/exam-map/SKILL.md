---
name: exam-map
description: Turn lecture slides, learning objectives and exam details into a ranked revision map. Reads PPTX, PDF, Word and notes files, measures how well the slides cover each learning objective (with slide numbers), weights topics by staff signals and past papers, tiers them, fits them into the days left, and builds an offline revision page with a tickable plan that re-ranks as practice scores are logged. Use for any exam revision plan, or when someone asks what to revise first.
---

# Exam map

Builds a revision map for one exam from the student's own material. It answers three questions: what is examinable, how well do my materials cover it, and what do I revise first given the time left.

The work is done by scripts in the `scripts/` folder next to this file. They run locally, need only `python-pptx` and `pypdfium2`, and never send the student's slides anywhere. The scripts measure; you check, explain and fill gaps.

## 1. Gather inputs

Ask only for what is missing, in one message:
- **Exam:** name, date and time, format (SBA, VSAQ, OSCE, essay), number of questions, length.
- **Scope:** learning objectives, module outcomes or a blueprint. This is the spine of the map.
- **Materials:** lecture slides, notes, handouts (PPTX, PDF, DOCX, Markdown or text). A folder is fine.
- **Signals:** anything from staff on what is in or out (forum posts, emails, revision lectures), past or practice papers, question bank tags.
- **Time:** when they can study each day until the exam, and days off.

If there are no learning objectives, the scripts derive them from slide titles. Say the map is weaker for it.

## 2. Write the three input files

Put them in a working folder (not inside the plugin).

**objectives.md**: one `##` heading per topic, one bullet per objective, worded as the course words it. A session code at the start is kept and helps matching:

```
## Blood gases
- 3.4: Interpret an arterial blood gas using a stepwise method
- 3.4: Distinguish type 1 and type 2 respiratory failure
```

If the objectives come as a PDF or Word file, read it and transcribe them; do not reword them. A CSV with `topic`, `code`, `objective` columns also works.

**exam.json**:

```json
{
  "name": "Cardiovascular block exam", "date": "2027-01-15", "time": "09:30",
  "format": "Single best answer", "questions": 60, "minutes": 90,
  "start": "2027-01-08",
  "default_day": {"start": "18:00", "hours": 1.5},
  "days": {"Sat": {"start": "10:00", "hours": 3}, "Sun": {"off": true}, "2027-01-12": {"hours": 0.5}},
  "max_sitting_minutes": 90, "exam_day_minutes": 0
}
```

Times are 24-hour in the file; everything the student reads is shown in 12-hour time.

**signals.json**: only evidence the student gave you or you read in their material. Never invent weightings or counts.

```json
{
  "out": [{"match": "lipid", "source": "Module lead email, 4 Jan"}],
  "emphasis": [{"match": ["heart failure"], "level": "high", "source": "Revision lecture"}],
  "past_papers": [{"match": "ECG", "count": 4, "source": "2025 practice paper"}],
  "difficulty": [{"match": "ECG", "level": "hard", "source": "student"}],
  "practice": [{"topic": "Heart failure", "correct": 6, "total": 10, "date": "2027-01-09"}]
}
```

`match` is a word or list of words found in a topic name or objective. If there is no signal, leave the list empty: the map will say which weights are guesses.

Optional **synonyms.txt**: one `short = long` per line for course abbreviations (`af = atrial fibrillation`). Common medical ones are built in.

## 3. Run it

```bash
pip install -r scripts/requirements.txt
python scripts/exam_map.py run --materials SLIDES_FOLDER --objectives objectives.md \
  --exam exam.json --signals signals.json [--synonyms synonyms.txt] --out exam-map-out
```

Use the path of this skill's folder for `scripts/` (in Claude Code: `${CLAUDE_PLUGIN_ROOT}/skills/exam-map/scripts`). Add `--today YYYY-MM-DD` to plan from a date other than today. It prints a summary and writes to the output folder:
- `revision.html`: the student's revision page, one offline file.
- `map.md`: the skimmable map.
- `index.json`, `coverage.json`, `plan.json`: the working data.

Single steps (`ingest`, `score`, `plan`, `page`, `report`) are available too; run `exam_map.py -h`.

## 4. Check before you hand it over

The scores are measured by word matching, so read them with care:
1. Read the ingest summary. Files with many slides "without text" are pictures of text: say so, and suggest installing Tesseract (`--ocr on`) or checking those slides by eye.
2. For each Thin or Missing objective, read `missing` and `caution` in `coverage.json`. When a word is "not in any of your files at all", it is either not taught in these slides or taught under another name (spirometry vs FEV1/FVC). If it is a naming difference, add a synonym and run again. Do not mark it covered without seeing the slide.
3. Open two or three of the top slides the map cites for tier 1 topics and confirm they really teach the objective.
4. If something ruled out by staff still appears, fix the `out` match words.

## 5. Fill the gaps

For each Thin or Missing objective that still stands, find where to fill it (a textbook chapter, a guideline). Only cite a source you have opened, with a link that supports the exact claim. Write them to `fill.json` and run `page` and `report` again with `--fill fill.json`:

```json
{"L12": {"label": "NICE CKS: hyperkalaemia", "url": "https://...", "note": "ECG changes section"}}
```

The objective ids (`L12`) are in `coverage.json`.

## 6. Output

Give the student:
1. The exam in one line and days left.
2. Start here: the first three things to revise today, with the slides to use.
3. The tiered topics, with measured coverage and the weak objectives.
4. Gaps and where to fill them.
5. The revision page file. It works offline on a phone: tick blocks as they go, and log practice scores under Topics. A low score moves a topic up and gives it more time; a strong score (85% or more) moves a tier 1 topic to tier 2. Progress stays in their browser only.
6. What was ruled out, and which weights are guesses.

Keep wording plain. Explain jargon the first time it appears.

## Rules

- Facts in the map come from the student's slides or a cited source. If a slide disagrees with a current guideline, flag it; do not silently correct it.
- Never claim to know what is on the exam. Weight comes from evidence, and the map says which evidence.
- Do not upload or share the student's lecture material anywhere. The scripts run locally; keep it that way.
- When the student reports practice scores or new staff signals, add them to `signals.json` and run again: re-tier, do not start over. The page also re-tiers by itself when they log scores there.

## How the scoring works (for questions)

Each slide or page is a document. Okapi BM25 ranks slides for each objective; abbreviations are matched both ways and a shared session code between objective and deck gives a small boost. Coverage is then measured inside the best stretch of neighbouring slides in one deck (so words scattered across unrelated lectures do not count):
- **recall**: share of the objective's content words found there, weighted so rare words count more,
- **support**: how many slides substantially cover it,
- **depth**: whether those slides have numbers, mechanisms and clinical links.

Labels: Missing (under 30% recall), Thin (under 60%, or a key word in none of the files, or one short slide), Full (75% or more with at least two slides and depth), otherwise Partial. The 0 to 100 score always sits inside its label's band.

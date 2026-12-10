# Exam map

A Claude plugin that turns your own lecture slides, learning objectives and exam details into a revision plan you can trust:

- **Reads your slides.** PPTX (text, tables, grouped shapes, speaker notes), PDF (including the letter-spaced text some lecture exports produce), Word, Markdown and plain text. Image-only slides are flagged, and OCR'd if Tesseract is installed.
- **Measures coverage.** Every learning objective is matched to the slides that teach it, with deck names and slide numbers, and scored Full, Partial, Thin or Missing. Thin is measured, not guessed, and the map lists the exact words your slides never mention.
- **Ranks by evidence.** Staff signals, past papers, number of objectives and lecture time set the weight. Topics staff ruled out are dropped and listed. If a weight has no evidence behind it, the map says it is a guess.
- **Plans your time.** Tiers are fitted into the hours you have each day, tier 1 first, with the last day kept for mixed practice and your weakest tier 1 topics. If it does not fit, it says what was cut.
- **Gives you a live revision page.** One offline HTML file that works on a phone: tick blocks as you go, log practice scores, and the plan re-ranks itself. Nothing leaves your device.

![Revision page on a phone](docs/phone-plan.png)

## Install

**Claude Code**

```
/plugin marketplace add snipeandsneakyy-hash/exam-map
/plugin install exam-map@exam-map
```

Then ask Claude for a revision plan, or run `/exam-map:exam-map`.

**Claude apps (claude.ai, desktop)**: zip the `skills/exam-map` folder and upload it under Settings, Capabilities, Skills.

The scripts need Python 3.10 or later and two packages:

```
pip install -r skills/exam-map/scripts/requirements.txt
```

## Use it

Ask Claude something like "make me a revision plan for my exam on 15 January, slides are in ./lectures". Claude will ask for anything missing (objectives, exam details, staff hints, the time you have), write three small input files and run the scripts.

You can also run it yourself. Try the made-up example course:

```
cd examples/cardio-demo
python make_demo.py
python ../../skills/exam-map/scripts/exam_map.py run \
  --materials slides --objectives objectives.md --synonyms synonyms.txt \
  --exam exam.json --signals signals.json --today 2027-01-08 --out out
```

Open `out/revision.html` in a browser and read `out/map.md`.

### Input files

| File | What it holds |
|---|---|
| `objectives.md` | `##` heading per topic, one bullet per learning objective, optional session code (`- 1.2: Describe ...`). CSV also works. |
| `exam.json` | Exam name, date, time, format, and when you can study each day (`default_day`, weekdays, specific dates, days off). |
| `signals.json` | Topics ruled out, staff emphasis, past paper counts, topics you find hard, practice scores. Only real evidence. |
| `synonyms.txt` | Optional course abbreviations, `af = atrial fibrillation`. Common medical ones are built in. |

See `skills/exam-map/SKILL.md` for the full format.

### What you get

- `revision.html`: the revision page. Plan, Topics (coverage per objective, with slides and missing words), Gaps, and Notes (what was ruled out, which weights are guesses, how it was built). Export and import your progress as a file.
- `map.md`: the same map as a short document: start here, tiers, gaps, day by day, ruled out.
- `index.json`, `coverage.json`, `plan.json`: the data behind it.

## How coverage is measured

No embeddings and no network: it runs offline, gives the same answer every time, and can show why.

1. Each slide or page is a document. Titles count double; speaker notes count.
2. BM25 ranks slides for each objective. Abbreviations match their expansions both ways, and a session code shared by an objective and a deck name adds a small boost.
3. Coverage is read inside the best stretch of neighbouring slides in one deck, so words scattered across unrelated lectures do not count:
   - **recall**: how many of the objective's words are there, with rare words weighted more,
   - **support**: how many slides really cover it,
   - **depth**: whether they include numbers, mechanisms and clinical links.
4. Thin when recall is under 60%, when a key word is in none of your files, or when only one short slide covers it. Image-only slides next to the best matches are named, so you can check them by eye.

Word matching has a known weak spot: an objective worded differently from the slides ("spirometry" when the slides say "FEV1/FVC") can come out Thin. The map says when a word is missing from every file, and a line in `synonyms.txt` fixes it.

### How well it works

Tested on nine lecture decks (252 slides and pages, mixed PPTX and PDF, one letter-spaced PDF and one image-only slide) against 78 learning objectives, with an answer key of the 10 objectives whose content had been taken out of the decks. The map flagged 8 of those 10. It also flagged 13 objectives the key called covered: 2 were real gaps the key had missed, 7 use a word that is in none of the files (the map says so and asks you to check the naming), 2 sit next to an image-only slide (named, to check by eye), and 2 were plain misses.

## Privacy

Your slides never leave your computer. The scripts read files locally, and the revision page keeps ticks and scores in your browser's local storage.

## Development

```
python -m unittest discover -s tests
```

The tests build their own small PPTX, PDF and Word files, and check that the revision page's JavaScript planner gives exactly the same plan as the Python one (needs Node).

## Licence

MIT. See `LICENSE`.

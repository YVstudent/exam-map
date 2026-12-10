# Exam map

A Claude plugin that turns your own lecture slides, learning objectives and exam details into a revision plan you can trust:

- **Reads your slides.** PPTX (text, tables, grouped shapes, speaker notes), PDF (including the letter-spaced text some lecture exports produce), Word, Markdown and plain text. Image-only slides are flagged, and OCR'd if Tesseract is installed.
- **Measures coverage.** Every learning objective is matched to the slides that teach it, with deck names and slide numbers, and scored Full, Partial, Thin or Missing. Thin is measured, not guessed, and the map lists the exact words your slides never mention.
- **Ranks by evidence.** Staff signals, past papers, number of objectives and lecture time set the weight. Topics staff ruled out are dropped and listed. If a weight has no evidence behind it, the map says it is a guess.
- **Plans your time.** Tiers are fitted into the hours you have each day, tier 1 first, with the last day kept for mixed practice and your weakest tier 1 topics. If it does not fit, it says what was cut.
- **Writes practice questions from your slides, and checks them.** Single best answer, very short answer and picture questions for every tier 1 and thin topic, each citing the deck and slide it comes from. A second, independent reviewer and a set of hard checks reject anything the slides do not state. Can run on a local model so your slides never leave your machine.
- **Gives you a live revision page.** One offline HTML file that works on a phone: tick blocks as you go, answer the questions, and the plan re-ranks itself from your scores. Nothing leaves your device.

<p>
<img src="docs/phone-plan.png" alt="The plan on a phone" width="260">
<img src="docs/phone-practice.png" alt="A practice question with its verdict" width="260">
<img src="docs/phone-picture.png" alt="A picture question on an ECG strip" width="260">
</p>

## Install

**Claude Code**

```
/plugin marketplace add YVstudent/exam-map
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
  --exam exam.json --signals signals.json --today 2027-01-08 --images out/images --out out
python ../../skills/exam-map/scripts/exam_map.py questions-check --questions questions/written.json \
  --index out/index.json --plan out/plan.json --images out/images --require-review -o out/checked.json
python ../../skills/exam-map/scripts/exam_map.py page --plan out/plan.json --questions out/checked.json -o out/revision.html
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

- `revision.html`: the revision page. Plan, Practice (when you add questions), Topics (coverage per objective, with slides and missing words), Gaps, and Notes (what was ruled out, which weights are guesses, how it was built). Export and import your progress as a file, and feed it back with `plan --progress`.
- `map.md`: the same map as a short document: start here, tiers, gaps, day by day, ruled out.
- `index.json`, `coverage.json`, `plan.json`: the data behind it.

## The question loop

Slides, then a plan, then questions, then a plan that knows what you got wrong.

1. `questions-brief` picks the objectives worth practising (every tier 1 topic, and thin ones that still have a slide) and bundles each with its slides and figures.
2. A writer turns the brief into questions, following `skills/exam-map/references/writer.md`: the answer must be stated on the cited slide, with an exact supporting quote. In Claude, Claude writes them. With `questions-local`, a model on your machine does.
3. A separate reviewer that sees only the slides and the question checks each one (`references/checker.md`).
4. `questions-check` applies hard rules no model can talk round: the cited slide exists, the quote is on it, the keyed answer's words are on it, the format is sound, no "all of the above", no duplicates, the review passed. Everything else is rejected with its reasons.
5. The kept questions go on the revision page's Practice tab. Once you have answered three in a topic, your score moves it up or down the tiers.

In the example course, 8 of 10 questions were kept: one planted question with an answer that is not on the slides was caught by both the reviewer and the hard checks, and one calculation ("what rate is 4 large squares?") was rejected because the number 75 is not on the slide, which is the rule working as intended.

### Keep your slides on your machine

```
python skills/exam-map/scripts/exam_map.py questions-local --brief out/question-brief.json \
  --model gemma3:12b --endpoint http://localhost:11434/v1 -o out/questions.json
```

Any OpenAI-compatible local server works: Ollama, llama.cpp's `llama-server`, LM Studio. It refuses a server that is not on your machine or local network unless you pass `--allow-remote`.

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

The tests build their own small PPTX, PDF and Word files, check the question rules and the local mode against a stub server, and check that the revision page's JavaScript planner gives exactly the same plan as the Python one (needs Node).

Fonts: Piazzolla and Bricolage Grotesque, embedded in the page, both under the SIL Open Font License (`skills/exam-map/scripts/exammap/fonts/`).

## Licence

MIT. See `LICENSE`.

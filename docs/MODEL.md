# Model report

## The model

| | |
|---|---|
| Package | `gemma-4-e2b-it-qat` 0.1.0-dev |
| Base model | google/gemma-4-E2B-it, licence Apache-2.0 |
| File | `gemma-4-E2B-it-qat-UD-Q4_K_XL.gguf`, 2.62 GB, from unsloth/gemma-4-E2B-it-qat-GGUF |
| SHA-256 | `e531007218dfab990486a5de7676a6932d6ea8dea233d1f698d7c21cf8a16889`, checked before the model is started |
| Changes to the model | None. It is not fine-tuned. The prompt, examples and output rules adapt it. |
| Runs with | llama.cpp `llama-server` build 13721, on the CPU, on this computer only |
| Settings | `--host 127.0.0.1 --offline --no-webui --log-disable --ctx-size 4096 --parallel 1 --cache-ram 256 --reasoning off --sleep-idle-seconds 300` |

## What it does

It reads a question and picks one of 17 fixed searches. Its output is limited to a short line by a pattern, so it cannot
write free text there. Phone numbers, accounts, names and dates are replaced by tags such as `P1` before it sees the
question. Ordinary code runs the search, does the arithmetic and fills in every value.

It can also join facts into sentences for summaries, next steps and documents. It sees slots, not values. If the text
contains a number, an unknown word or a left-out fact, it is thrown away and standard wording is used.

**Languages:** Tamil, English, and Tamil typed in English letters ("Tanglish").
**Intended use:** finding records in one case for an investigating officer, who checks each answer against its source.
**Not for:** deciding guilt, legal advice, or acting on an answer without opening the source.

The prompts are in `app/ai/route.py` and `app/ai/answer.py`.

## How it was chosen

60 practice questions, 20 for each language, on one laptop (Core Ultra 9 285H, 32 GB, CPU only).

| Model | Right search: English / Tamil / Tanglish | Peak memory | Wrong values |
|---|---|---|---|
| **Gemma 4 E2B** | 95% / 95% / 70% | 2.97 GB | 0 |
| Qwen3.5 2B | 90% / 80% / 60% | 2.21 GB | 0 |
| Qwen3.5 0.8B | 95% / 85% / 55% | 1.22 GB | 0 |

Gemma was chosen for its Tamil. Qwen3.5 0.8B is the fallback for a computer with little memory. It correctly refused
only 80% of the Tanglish questions it should have refused; the other two refused all of them.
More examples were then added to the prompt, which raised Gemma's practice score to 100% / 100% / 85%.

## Results

27 December 2026. **The new questions are the fairer test.** They were written before the last round of changes, and which of them
the model got wrong was not looked at. The older questions have been scored nine times and their mistakes were used to improve the app.

| Measure | Target | New: Tamil | New: Tanglish | Older: English | Older: Tamil | Older: Tanglish |
|---|---|---|---|---|---|---|
| Questions | | 40 | 120 | 51 | 51 | 51 |
| Right search and items | 90% | 97.5% | **87.5%, missed** | 100% | 100% | 98% |
| Correct refusals | 95% | 100% | 100% | 100% | 100% | 100% |
| Expected facts in the answer | | 100% | not written down | 100% | 97.2% | 100% |
| Wrong values | 0 | 0 | 0 | 0 | 0 | 0 |
| Law shown without being asked | 0 | 0 | 0 | 0 | 0 | 0 |
| Slowest 5% of standard answers take longer than | 5 s | 0.97 s | 1.54 s | 1.4 s | 1.53 s | 1.84 s |

Peak memory was 2.97 GB, against a target of 3.5 GB. **The model does not meet every target: Tanglish misses.**

### Tanglish

Tanglish has no fixed spelling, and the model misread many words. `app/ai/tanglish.py` now compares words by sound and puts an English
meaning for each one beside the question. When those English words can only mean one search, that search is used whatever the model picks.
English and Tamil questions are not affected.

| Unseen Tanglish questions | Before | After |
|---|---|---|
| First 60 (`blind`) | 70% | 88.3% |
| Second 60 (`unseen`), chattier, with more English mixed in | 78.3% | 86.7% |
| Together | 74.2% | **87.5%** |

The first set was written before the changes, the second after they were frozen. Both were scored before their misses were read. The word list
and the questions have the same author, so officers' own wording may do worse. The misses were then used to improve
the word list, so both sets now score 98% or more. **That later figure is not evidence**: a fair new test needs new questions, best written by officers.
Before the first set was scored for the table, four questions with a bare 15-digit number were corrected to say what the number was.
One "wrong value" in the second set was the app's own hint for writing a time; the scoring script now knows that hint.

### Read these numbers with care

- An earlier set of 40 Tanglish questions (`fresh`) had scored 82.5%. Its misses were read before the word list was written, so its
  97.5% now is not a fair figure.
- There are no new English questions. The 40 Tamil ones have been scored several times. Few of them have
  expected facts written down, so that row mostly checks that the answer is about the right item.
- Checking the new questions without the model showed that an account number typed before the Tamil word for account was not read.
  That was fixed, so one or more of them were helped by it.
- The 40 Tamil and the older questions were scored again after short follow-up questions, quick in-and-out payments and the longer case summary were added.
  Every accuracy figure stayed the same; only the speeds changed.
- One older Tamil example in the prompt resembles held-out question `ta-final-38`.
- The questions were written by the project, not by officers, and run on made-up records. Real use will differ.
- The speeds in this table are from the fast laptop above. See the next section for four cores.

Full results for every question are in `eval/results/`.

### On four cores

The same laptop, with the app and model allowed to use only its slowest cores. Six practice questions each, choosing the search only:

| Cores | Model ready | Reading the instructions | First question | Later questions, middle | Slowest later question |
|---|---|---|---|---|---|
| 4 | 7.7 s | 9.0 s | 2.8 s | 2.7 s | 3.0 s |
| 2 | 7.8 s | 8.2 s | 3.0 s | 2.2 s | 2.3 s |

The model starts and reads its instructions when an officer signs in, so a first question asked in the first 20 seconds waits longer.
Four and two cores differ by less than this small test can show. An older processor will be slower than these cores.

### With an older summary in the case

Half of the practice questions (35) were asked again with a summary of older questions added: 34 got the right search, against 35 without it.

## Known limits

- Tanglish is the weakest language. A wrong search is possible, so each answer says what it covers and shows its sources.
- Text the model writes is often rejected and replaced by standard wording. In the last run on the older questions this was
  every time in English, 60% in Tamil and 60% in Tanglish.
- One short question at a time, at most 500 characters.
- The Tamil wording has not been checked by a fluent speaker.

## Replacing the model

1. Put the `.gguf` file and a `manifest.json` with its name, version, licence and SHA-256 in one folder.
2. Sign in as administrator, open **Assistant model**, and install from that folder. The file is checked first.
3. Choose **Use this**. Earlier models stay installed, so you can switch back.

Score it before use: `python -m eval.run --model models/manifest.json --split final`.

## Speech

The microphone button in the chat turns speech into text on this computer, with the same model and one more file, `mmproj-F16.gguf` (986 MB).
A recording is at most 30 seconds, is never saved, and only fills the question box. The officer reads the text and presses Ask.

Measured on 27 December 2026 with 10 English questions read by two synthetic Indian English voices:

- Of the 14 recordings without a long number or date, 12 came back word for word. One name and one verb were misheard ("Morgan" for Murugan).
- "12 November" became "12th November", which means the same.
- **All 4 recordings with a long number came back with wrong digits**, so the app selects the number and asks the officer to check it.
- 1 to 3 seconds each. The first use after a start took 13 seconds, because the speech part is loaded only then. It adds about 1.2 GB of memory.

Tamil, measured the same day with 22 recordings of people reading general sentences (Google FLEURS, CC BY 4.0, test part):
**43% of the words and 17% of the letters were wrong**, about 4 seconds each. Many of the wrong words differ in one ending or in where a space
goes, but names are often wrong. The sentences are longer and harder than a question to the app, so this is a warning and not a measure of real use.

So the microphone is shown only in the English view.

Not measured: Tamil questions about a case, mixed Tamil and English, real voices, noisy rooms, and a computer with 8 GB of memory.

## Scanned papers (OCR)

Scans and photos of papers are read by RapidOCR 1.4.4 (PP-OCRv4 models, Apache 2.0, 16 MB), not by the language model, so no text is made up to
fit. It runs on this computer, only when the officer presses "Read the text". `app/ocr.py` lays the words out as rows again. Text below a set
percentage (95 at first, an administrator can change it) and numbers cut over two lines are marked, and the file cannot be imported until the
officer has checked those pages. The original file is never changed, and the text is kept apart as "processed extract (OCR)".

Measured on 27 December 2026 with a made-up bank statement of 22 payments (132 filled cells):

| | Clean scan | Phone-like photo (tilted, shadow, blur, noise) |
|---|---|---|
| Cells read right, spaces not counted | 131 | 129 |
| Cells read right, with spaces | 128 | 128 |
| The Windows reader, for comparison (spaces not counted) | 111 | 74 |

- Dates, account numbers and phone numbers were all right. One amount had a dot for a comma and was marked for the officer.
- **One lost letter in each picture was not marked** ("UP" for UPI, "RAV" for RAVI), so the officer must look over the whole page.
- 5 to 20 seconds a page. Pages lying on their side or upside down are turned, which takes longer.

It reads printed English letters and digits. It does not read Tamil or handwriting. Not measured: real papers, stamps over text, carbon copies.

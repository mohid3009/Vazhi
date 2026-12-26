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

It reads a question and picks one of 16 fixed searches. Its output is limited to a short line by a pattern, so it cannot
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

## Results on the held-out questions

150 questions kept apart from the practice set, 50 for each language. Second run, 27 December 2026.

| Measure | Target | English | Tamil | Tanglish |
|---|---|---|---|---|
| Right search and items | 90% | 94% | 96% | **74%, missed** |
| Correct refusals | 95% | **93.3%, missed** | 100% | **80%, missed** |
| Expected facts in the answer | | 97.1% | 94.3% | 77.1% |
| Wrong values | 0 | 0 | 0 | 0 |
| Law shown without being asked | 0 | 0 | 0 | 0 |
| Slowest 5% of standard answers take longer than | 5 s | 2.26 s | 1.89 s | 2.3 s |

Peak memory was 2.95 GB, against a target of 3.5 GB.

**The model does not meet every target.** Refusals are scored on 15 questions a language, so one question is 6.7%.

### Read these numbers with care

- The same 150 questions were scored twice. The first run gave 92% / 94% / 76% for the right search, 93.3% / 100% /
  93.3% for refusals, and 5.72 s for English, over the time target. Between the runs, prompt examples were added from the
  practice questions, and the reading of amounts was changed. No change was made from a held-out mistake, but a strict
  test would have used new questions.
- The added examples helped in practice but did not help held-out Tanglish, which fell from 76% to 74%, and its
  refusals fell from 93.3% to 80%.
- One older Tamil example in the prompt resembles held-out question `ta-final-38`.
- The questions were written by the project, not by officers, and run on made-up records. Real use will differ.
- Both runs were made before the Tamil wording of answers was changed to remove English words. That does not change
  which search is picked. The questions have not been scored again since.
- Speed was measured only on the fast laptop above, not on an ordinary office computer.

Full results for every question are in `eval/results/`.

## Known limits

- Tanglish is the weakest language. A wrong search is possible, so each answer says what it covers and shows its sources.
- Text the model writes is often rejected and replaced by standard wording. In the last run this was every time in
  English, 60% in Tamil and 57% in Tanglish.
- One short question at a time, at most 500 characters.
- The Tamil wording has not been checked by a fluent speaker.

## Replacing the model

1. Put the `.gguf` file and a `manifest.json` with its name, version, licence and SHA-256 in one folder.
2. Sign in as administrator, open **Assistant model**, and install from that folder. The file is checked first.
3. Choose **Use this**. Earlier models stay installed, so you can switch back.

Score it before use: `python -m eval.run --model models/manifest.json --split final`.

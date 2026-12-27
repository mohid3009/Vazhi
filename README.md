<div align="center">

# Vazhi

**An offline desktop assistant for cybercrime investigators.**

Call records · IP records · Subscriber forms · Bank statements, in one case folder on one computer.
Ask in Tamil, English or Tanglish. Every answer shows the file and row it came from.

![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4)
![Offline](https://img.shields.io/badge/Network-not%20needed-2ea44f)
![Model](https://img.shields.io/badge/Model-Gemma%204%20E2B%20on%20CPU-4285F4)

`Tauri 2` · `FastAPI` · `PostgreSQL 16` · `llama.cpp` · `Vite`

<img src="landing/src/shots/trail-en.webp" alt="Money trail screen: a payment followed from account to account" width="850">

All data in this repository is synthetic.

</div>

---

## Watch the guide

<div align="center">

<a href="https://github.com/mohid3009/Vazhi/releases/download/v0.1.0/Vazhi-showcase.mp4"><img src="landing/src/shots/showcase.webp" alt="Moving preview of the Vazhi guide video: the logo, the money trail, a question and its answer, and the case graph" width="850"></a>

**[Watch the full guide](https://github.com/mohid3009/Vazhi/releases/download/v0.1.0/Vazhi-showcase.mp4)** (downloads an 86 MB video, 4½ minutes, captions in English)

</div>

## What problem does it solve?

A fraud case arrives as spreadsheets and PDFs from several banks and operators. Following the money and linking the phones
by hand is slow, and case records cannot be pasted into an online assistant. Vazhi reads the folder and answers from it,
and nothing leaves the computer.

```mermaid
flowchart LR
    A[Case folder] --> B[Read and import] --> C[Private database]
    C --> D[Ask a question]
    C --> E[Money trail]
    C --> F[Case graph]
    D & E & F --> G[Open the source row]
    D --> H[Letters and reports]
```

## Screens

| Ask a question | Case graph |
|---|---|
| <img src="landing/src/shots/ask-en.webp" alt="Question and answer with source rows" width="420"> | <img src="landing/src/shots/graph-en.webp" alt="Graph linking phones, handsets, accounts and cases" width="420"> |

The screens are also available in Tamil.

## Features

| | |
|---|---|
| 💬 **Questions** | Tamil, English or Tamil typed in English letters. Short follow-ups work. |
| 🔎 **Sources** | Each answer lists its rows. Click one to open the document there. |
| 💸 **Money trail** | Solid lines are in the records, dashed lines need checking. Lists the accounts to act on first and the statements still missing. |
| 🕸️ **Case graph** | Links phones, handsets, accounts and other cases. |
| 📝 **Letters and reports** | Ask in the chat ("generate notice to Airtel"). English and Tamil templates. |
| 🖨️ **Scanned papers** | Printed English, read offline. The officer checks doubtful text before import. |
| 🎙️ **Voice** | Speak a question in English. The recording is never saved. |
| 👥 **Accounts** | An administrator adds officers; officers open cases. |
| 🔐 **Sharing a case** | One password-protected `.casefile`, encrypted with AES-256-GCM. |

## Design principles

- **The model does not supply values.** It turns a question into one of 17 fixed searches. Ordinary code runs the search, does the arithmetic and fills in every number, name and date. A wrong choice can give the wrong search, but not an invented value.
- **Checked wording.** The model can join sentences in summaries. The text is thrown away if it contains a number, an unknown word or a left-out fact.
- **Offline.** No network is needed after setup.
- **No judgement of guilt.** A dashed step means "check this", not "this happened".
- **Its own database.** The app does not touch any other PostgreSQL database.

## Architecture

```
Tauri window ──► FastAPI (this computer only) ──► private PostgreSQL
                        │
                        ├─► llama.cpp + Gemma 4 E2B   picks the search, joins sentences, writes down speech
                        └─► RapidOCR                  reads scanned papers
```

| Part | Where |
|---|---|
| Reading files | `app/parse.py`, `app/intake.py`, scanned papers: `app/ocr.py` |
| Database | `app/db.py`, `app/db.sql` |
| Money trail, case graph, searches | `app/trail.py`, `app/graph.py`, `app/analysis.py` |
| Question handling and the model | `app/ai/` |
| Letters and reports | `app/docs.py` |
| Web routes and start-up | `app/main.py`, `app/desktop.py` |
| Desktop window | `desktop/` |
| Screens | `ui/src/` |
| Website | `landing/` |

## Accuracy

Measured on 27 December 2026 with 40 Tamil and 120 Tanglish questions the app had not been adjusted to, written by the project and run on made-up records.

| Measure | Target | Tamil | Tanglish |
|---|---|---|---|
| Right search and items | 90% | 97.5% | **87.5%, missed** |
| Correct refusals | 95% | 100% | 100% |
| Wrong values | 0 | 0 | 0 |

There are no new English questions; on the 51 older ones English scored 100%, though their mistakes had been used to improve the app.
Method, full results and caveats: **[docs/MODEL.md](docs/MODEL.md)**.

## Quick start

Needs Windows, Python 3.12, Node 22 or later, Rust with the Visual Studio C++ build tools, and PostgreSQL 16 in `C:\Program Files\PostgreSQL\16`.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
cd ui; npm install; npm run build; cd ..
cd desktop; cargo build --release; cd ..
```

Put the llama.cpp Windows CPU build in `runtime/`, and the two files named in [`models/manifest.json`](models/manifest.json) (the model and its speech part) in `models/`. After that, no internet connection is needed.

```powershell
.\desktop\target\release\vazhi.exe
```

The window starts the Python app and stops it on closing. It must stay inside this folder; make a shortcut to it if you want one on the desktop.
The first person to open it creates the administrator account.

### Demo

```powershell
.\desktop\target\release\vazhi.exe --demo
```

Or choose **Try the demo** on the sign-in page. It opens a second window with three sample cases.
Sign in as the officer (`officer1`, password `officer123`) or the administrator (`admin1`, password `admin123`).
Case STUDY 1/2024 follows a Rs 4.67 crore fraud reported in Chennai in September 2024. Its method and totals come from the
news reports listed in its `READ FIRST.txt`; its names, numbers, accounts and exact dates are made up.
The demo keeps its data in `data-demo/` (delete that folder to start afresh) and refuses to open a folder that has real accounts.

## Another computer

**With the installer:** download [Vazhi-Setup.exe](https://github.com/mohid3009/Vazhi/releases/latest/download/Vazhi-Setup.exe) (135 MB). It needs no
administrator, downloads the model once (3.6 GB) and checks it. Without internet, put `Vazhi-Setup.exe` and the three `.bin` files of the
[release](https://github.com/mohid3009/Vazhi/releases/latest) in one folder and open it there. The installer is not signed, so Windows may warn about it.
Uninstalling keeps the `data` folder. To build it, install Inno Setup 6, run the command below, then `.venv\Scripts\python desktop\installer.py`.

**As a folder:**

```powershell
.venv\Scripts\python desktop\package.py
```

This makes `dist/Vazhi` (about 4.1 GB) with its own Python, PostgreSQL and model. Copy the folder and open `vazhi.exe`:
nothing else is installed. `SHA256.txt` in it lists every file.

**Minimum:** 64-bit Windows 10 or 11, 4 processor cores, 8 GB of memory (an estimate, not yet tried), 8 GB free on an SSD plus room
for case files. Windows 10 also needs the Microsoft Edge WebView2 Runtime.

**Moving a case:** open it, choose **Share this case** and set a password of at least 10 characters. On the other computer choose
**Open a shared case**. The audit log stays behind; both sides record the file's SHA-256. A forgotten password cannot be recovered.

## Handy commands

| Task | Command |
|---|---|
| Python tests | `.venv\Scripts\python -m pytest` |
| Screen tests | `cd ui; npm test` |
| Screens in a browser | `.venv\Scripts\python -m app.desktop`, then open the address it prints |
| Make two sample cases | `.venv\Scripts\python -m sample.generate C:\SampleCases` |
| Score a model | `.venv\Scripts\python -m eval.run --model models/manifest.json --split dev` |

## Before real use

- **A fluent Tamil speaker must check** `ui/src/strings.js`, `app/ai/wording.json` and the Tamil templates in `app/docs.py`.
- **A legal expert must check** `app/ai/legal.json`. Law is suggested only when asked, tied to a fact in the case, and marked as advisory and not yet checked.
- **Turn on BitLocker.** The app does not encrypt its database or documents itself.
- Try it on the slowest computer it will run on, and with real layouts from each bank and operator.

## Known limits

- Tanglish is the weakest language, so check what each answer says it covers.
- Scanned papers: printed English only. No Tamil and no handwriting.
- "Which accounts received money and sent it out quickly?" searches every statement in the case. The limits (80% within 60 minutes) are settings, and the result is an indicator to verify.
- A short follow-up repeats the last search with the new number or dates.
- The case summary counts what it leaves out for length.
- Payee names are compared between the officer's own cases and always marked for checking.
- If Windows ends the Python part by force, its database keeps running until the app is next opened and closed.

## Docs

[Model report](docs/MODEL.md) · [Design: money trail and case graph](docs/superpowers/specs/2026-12-26-money-trail-and-case-graph-design.md) · [Website design](landing/DESIGN.md)

The graph drawing and visual theme are adapted from the author's earlier project, Abyss.

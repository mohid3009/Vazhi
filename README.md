# Vazhi

An offline desktop app for cybercrime investigators. It reads call records, IP records, subscriber forms and bank
statements from one case folder, then answers questions about them in Tamil, English or Tamil typed in English letters.
Every answer shows the file and row it came from. Nothing leaves the computer.

Two screens go beyond question and answer:

- **Money trail** follows a payment from account to account. Solid lines are in the records, dashed lines need checking. Click an account or a payment to open the bank statement at that row.
  It lists the accounts to act on first, by last known balance, and the accounts whose statements are still missing.
- **Case graph** links phones, handsets, accounts and other cases. Click an item to open the document it is in, or a link to see the rows behind it.

All data in this repository is synthetic.

## How it works

The language model does one job: it turns a question into one of 17 fixed searches. Ordinary code runs the search, does
the arithmetic, and fills in every number, name and date. The model can also order and join sentences in summaries, and
that text is checked before it is shown. The same model writes down spoken questions.
Scanned papers are read by a separate small reader, and the officer checks doubtful text before it is used. So a wrong model choice can give the wrong search, but not an invented value.

| Part | Where |
|---|---|
| Reading files | `app/parse.py`, `app/intake.py`, scanned papers: `app/ocr.py` |
| Private PostgreSQL database | `app/db.py`, `app/db.sql` |
| Money trail, case graph, searches | `app/trail.py`, `app/graph.py`, `app/analysis.py` |
| Question handling and the model | `app/ai/` ([how the model was chosen](docs/MODEL.md)) |
| Letters and reports | `app/docs.py` |
| Web routes and start-up | `app/main.py`, `app/desktop.py` |
| Desktop window (Tauri) | `desktop/` |
| Screens | `ui/src/` |

## Set up (Windows)

Needs Python 3.12, Node 22 or later, Rust with the Visual Studio C++ build tools, and PostgreSQL 16 in `C:\Program Files\PostgreSQL\16`. The app makes its own
private database in `data/` and does not touch any other PostgreSQL database.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
cd ui; npm install; npm run build; cd ..
cd desktop; cargo build --release; cd ..
```

Put the llama.cpp Windows CPU build in `runtime/` and the two files named in `models/manifest.json` (the model and its speech part) in `models/`.
After that, no internet connection is needed.

## Run

```powershell
.\desktop\target\release\vazhi.exe
```

The window starts the Python app and stops it on closing. It must stay inside this folder; make a shortcut to it if you
want one on the desktop. To work on the screens in a browser, run `.venv\Scripts\python -m app.desktop` and open the
address it prints.

The first person to open it creates the administrator account. The administrator adds officers. Officers open cases.

To try it without real records, make two sample cases and choose one as a case folder:

```powershell
.venv\Scripts\python -m sample.generate C:\SampleCases
```

### Demo

```powershell
.\desktop\target\release\vazhi.exe --demo
```

Or choose **Try the demo** on the sign-in page. It opens a second window with three sample cases and no passwords.
Case STUDY 1/2024 follows a Rs 4.67 crore fraud reported in Chennai in September 2024. Its method and totals come from the
news reports listed in its `READ FIRST.txt`; its names, numbers, accounts and exact dates are made up. The demo
keeps its data in `data-demo/`; delete that folder to start it afresh. It refuses to open a folder that has real accounts.

## Put it on another computer

```powershell
.venv\Scripts\python desktop\package.py
```

This makes `dist/Vazhi` (about 4.1 GB) with its own Python, PostgreSQL and model. Copy the folder and open `vazhi.exe`:
nothing else is installed and no internet is needed. `SHA256.txt` in it lists every file.

**Minimum computer:** 64-bit Windows 10 or 11, 4 processor cores, 8 GB of memory, 8 GB of free disk space on an SSD, plus room
for the case files. Windows 10 also needs the Microsoft Edge WebView2 Runtime. The [measurements](docs/MODEL.md#on-four-cores)
behind this limited a fast laptop to four slower cores. The 8 GB figure is an estimate and has not been tried on such a computer.

## Test

```powershell
.venv\Scripts\python -m pytest
cd ui; npm test
```

`python -m eval.run --model models/manifest.json --split dev` scores a model on the question list.

## Before real use

- **A fluent Tamil speaker must check** `ui/src/strings.js`, `app/ai/wording.json` and the Tamil templates in `app/docs.py`.
- **A legal expert must check** `app/ai/legal.json`. The app suggests law only when asked, ties each section to a fact in the case, and marks
  every suggestion as advisory and not yet checked.
- **Turn on BitLocker.** The app does not encrypt its database or documents itself.
- Try it on the slowest computer it will run on, and with real layouts from each bank and operator.

## Limits

- "Which accounts received money and sent it out quickly?" searches every statement in the case, not only the trail being followed. The limits (80% within 60 minutes) are settings, and the result is an indicator to verify.
- A short follow-up ("and the same number last month?") repeats the last search with the new number or dates.
- The case summary covers calls, subscribers, internet use, money, other cases and indicators. What is left out for length is counted.
- Payee names are compared between the officer's own cases, and are always marked for checking, because two people can share a name.
- Letters, reports and emails can be asked for in the chat ("generate notice to Airtel"). The letters, emails and case report have English and Tamil templates.
- Scanned papers: printed English only. No Tamil and no handwriting ([measurements](docs/MODEL.md#scanned-papers-ocr)).
- The trail assumes nothing about guilt. A dashed step means "check this", not "this happened".
- If Windows ends the Python part by force, its database keeps running until the app is next opened and closed.

The graph drawing and visual theme are adapted from the author's earlier project, Abyss.

## Moving a case to another computer

Open the case, choose **Share this case** and set a password of at least 10 characters. The app saves one `.casefile`
holding the records, original files, chat and documents, encrypted with AES-256-GCM (key from the password by scrypt).
On the other computer, on the Cases screen, choose **Open a shared case**. It is added as a new case owned by whoever
opens it. The audit log stays behind; both sides record the file's SHA-256, so the two entries can be matched.
A forgotten password cannot be recovered.

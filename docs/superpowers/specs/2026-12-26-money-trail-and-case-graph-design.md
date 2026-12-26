# Money trail and case graph: design

**Date:** 2026-12-26
**Status:** Draft, waiting for approval
**Requirements:** "AI Investigation Chat & CoWork System, Functional Requirements" (FR numbers below refer to it)

Items marked **[my call]** were not discussed. They are proposals to accept or change.

## 1. What we are building and why

An offline desktop app for Tamil Nadu police investigating officers (IOs). This document covers its two standout screens and the groundwork they need:

- **Money trail:** where did the money go, and which account should the officer act on first?
- **Case graph:** how are the phones, handsets, accounts and cases connected?

Most hackathon teams will probably show chat over files. We want judges to remember that ours follows the money and proves every line.

### Goals

1. From one transaction, show the onward path of the money with amounts, times and proof.
2. From one phone, handset or account, explore everything connected to it, including the officer's other cases.
3. Open the source row (case, file, row or page) behind anything on screen in one click.
4. Show clearly where the data stops, so the gap becomes the next step.

### Not covered here

These are still mandatory in the specification unless marked optional, and need their own design:

- Tamil and English chat, "what next?", legal guidance and chat memory (FR-7, 9, 10, 11)
- Reports, letters and email drafts (FR-4.3, 4.4, 12)
- Full number profile, call rankings, call-to-payment matching, call forwarding, night activity and spikes (FR-8.1 to 8.4)
- Model choice, evaluation, documentation and anonymised export (FR-15)
- Installer, encryption at rest and resumable jobs (FR-14, section 16)
- OCR (FR-6, optional)

The functions behind both screens are plain Python functions, so the chat can call them later without a rewrite.

### What would make this a failure

- A link on screen that no record supports.
- A guess presented as a fact.
- Wording that suggests guilt.
- A tangle of dots that no officer can read.
- Anything that needs the internet.

## 2. Approaches considered

| Decision | Options | Choice and reason |
|---|---|---|
| Screens | One graph for everything, or two screens | **Two.** Money needs order and direction. Connections need free exploration. |
| Reusing abyss | Build inside abyss, share a package, or copy files | **Copy files.** Abyss is tied to Anna storage and notes. A shared package is extra work for one use. |
| Graph library | Cytoscape.js, or force-graph from abyss | **force-graph.** Already styled and working, MIT licensed, and it supports fixed positions, arrows, dashed links and link clicks. One library serves both screens. |
| Who draws links | AI model, or program code | **Code.** Every link comes from a record. The AI may explain the graph but never adds to it. |

## 3. Technology

- **Backend:** Python 3.12 and FastAPI, bound to `127.0.0.1` only.
- **Window:** Tauri (Rust) in `desktop/`, with the Python app behind it, so it runs as a desktop app rather than a browser tab. **[my call]**
- **Frontend:** plain JavaScript and Vite, the same as abyss, so its files copy across directly.
- **Database:** PostgreSQL, which the specification requires. Docker during development, bundled with the app for delivery.
- **Reading files:** Python's `csv`, `python-calamine` (XLS and XLSX), and `pdfplumber` for PDFs in stage 4. **[my call]**

The app lives in `C:\Users\Mohid\Desktop\projects\tn police`. Nothing in abyss is modified.

```
app/
  main.py        routes, sessions, role checks
  db.sql         tables, view, permissions
  intake.py      scan, hash, detect record type
  parse.py       CDR and bank parsers, clean-up of numbers
  trail.py       money trail
  graph.py       case graph
ui/src/
  graph.js  graphdata.js  icons.js  style.css    copied from abyss, then adapted
  casegraph.js  trail.js  main.js  strings.js
sample/generate.py                               synthetic case with known answers
tests/
```

## 4. Groundwork

### 4.1 Access

- Two roles, IO and Administrator, checked in the backend on every route (FR-1.3). In this document's scope an Administrator can manage users and view or export the audit log, and is refused everything else.
- An IO sees only their own cases. The other-case links in section 6 also stay within that officer's cases (FR-2.4).
- Passwords are hashed with bcrypt. The app locks after 30 minutes without activity, configurable (FR-1.4).
- Session cookie is `HttpOnly` and `SameSite=Strict`. Requests with an unexpected `Host` header are refused, so a web page open in a browser cannot reach the app.
- No case data goes to log files. Web server access logs are switched off, and errors record a code, not row contents.

### 4.2 Intake

1. The officer creates a case and picks one folder.
2. The app lists files. For each one it **computes SHA-256 first**, then reads the header to detect the type.
3. It shows the inventory and waits. Nothing is parsed until the officer confirms, and they can choose files or correct a type (FR-3.3, 3.4).
4. Parsing runs file by file. One bad file does not stop the rest.
5. An import summary shows rows read, rows rejected with reasons, and warnings (FR-5.6).

Files are only ever opened for reading. If a file's hash has changed since it was first read, the app shows a warning on that file and on any proof that comes from it.

### 4.3 Tables

| Table | Holds |
|---|---|
| `users`, `cases` | Accounts, and the case details in FR-2.1 |
| `source_files` | Name, size, SHA-256, first-read time, record type, status, reason |
| `calls` | Subject number, other number, direction, time, duration, call type, IMEI, IMSI, cell ID, tower |
| `accounts` | Account number, bank, holder name, registered phone if given, statement period |
| `transactions` | Account, date, time if given, narration, debit, credit, balance, mode, counterparty, reference, order in file |
| `rejected_rows` | File, row, original text, reason |
| `audit_log` | User, computer, time, action, file reference |

- Every parsed row keeps `file_id`, `row_no` or `page`, and the original row text (FR-5.5). Proof shows this stored original.
- `identifiers` is a database view listing every phone, IMEI and account with its case and source row. It powers the other-case links. If it becomes slow, turn it into a stored table.
- The app's database user can only insert into and read `audit_log`, never update or delete (FR-13.2).

### 4.4 Cleaning up numbers

Bad matching creates false links, so these rules matter most.

| Data | Rule |
|---|---|
| Phone | Remove spaces, `+91`, `0091` and leading `0`. Keep 10 digits. |
| Service senders | Names such as `AD-HDFCBK` and short codes are marked `service` and hidden by default. |
| IMEI | Compare the **first 14 digits**. The 15th is a check digit that call records often replace with 0. All-zero values are ignored. |
| IMEI owner | The handset belongs to the **subject** of the call record, not the other party, including on incoming calls. |
| Account | Keep digits as text, with leading zeros. A masked number such as `XXXX4471` can only ever be a possible match. |
| Damaged by Excel | Values such as `4.56E+14` have lost digits. The field is left empty and a warning is raised. |
| Time | Stored as Indian time. If a statement gives only a date, the time stays empty. It is never filled with midnight. |

**Statement check:** for each row, previous balance plus credit minus debit should equal the new balance. This also detects statements listed newest first. Mismatches raise a warning and do not block import.

## 5. Money trail

### 5.1 What the officer does

1. Picks a transaction, usually the victim's payment, and chooses "Follow the money". Starting from a credit works too: the trail begins at the account that received it.
2. Sees accounts laid out left to right, one column per hop. Within a column, the earliest is at the top. **[my call: columns by hop rather than exact time, because real gaps range from seconds to days]**
3. Clicks an account for its details, or an arrow for the matching rows on both sides.
4. Sees "Accounts to act on first" beside the trail.

```
 Victim ──₹4.8L 14:02──▶ ··4471 ──₹2.5L 14:09──▶ ··9023 ──₹2.45L 14:21──▶ (··7750)
                            │                                             no statement
                            └────₹2L 14:11─────▶ ··1188 ──₹1L 14:35────▶ ATM cash

 Solid arrow   matched by reference, or named in the statement
 Dashed arrow  possible match, verify
 Dashed node   no statement loaded
```

Each account appears once, in the column where the money first reached it. Money that returns to it is drawn as an arrow going back.

### 5.2 Matching a payment to the account that received it

For a debit in account A, try these in order:

| Result | Rule | Shown as |
|---|---|---|
| **Matched by reference** | Same UTR or UPI reference on a credit in another loaded statement, and the same amount | Solid arrow |
| **Named in the statement** | The narration names the receiving account or UPI ID, but no statement for it is loaded | Solid arrow to a dashed node |
| **Named but not found** | The named account's statement is loaded and covers that date, but has no matching credit | Solid arrow with the warning "not found in the receiving statement" |
| **Possible match** | Same amount, no conflicting reference, and the credit is within 30 minutes (configurable). If either side has no time, same or next day. | Dashed arrow, "possible match, verify" |
| **Unknown** | Nothing found | Arrow to an "Unknown recipient" node |

- If several credits qualify as possible, show all of them. Never pick one silently.
- Same reference but different amounts is a warning, not a match.
- Cash, cheque and merchant payments end the path, labelled by their mode.

### 5.3 Following money onward

After a credit arrives, list that account's later debits, in statement order. Stop after the debit that brings the total up to or past the credit, or once 24 hours pass (configurable). If only dates are known, use the same and next day.

Money in an account is mixed, so nobody can say which rupees left. The outgoing arrows are labelled **"mixed funds"** if the account already held money, another credit arrived in between, or the earlier balance is unknown. Arrows show the real debit amount and are never split or estimated.

Limits: 6 hops and 200 accounts. The same transaction is never followed twice, which also handles money that circles back. If a limit is reached, the screen says so.

### 5.4 Accounts to act on first

- Accounts with a statement, highest last known balance first, always shown with its date: "₹1,00,000 as of 12 Nov 14:35".
- Accounts with no statement are listed separately as "Balance unknown, request statement".

This is a sorted list of facts, not a risk score.

### 5.5 Indicators

Two required patterns appear as labels (FR-8.5), worded as "Indicator to verify":

- **Rapid credit then debit:** at least 80% of a credit leaves within 60 minutes. **[my call: both numbers, configurable]** Not tested when times are missing.
- **Round amount:** a transfer of ₹10,000 or more in an exact multiple of ₹1,000. **[my call]**

## 6. Case graph

### 6.1 What it shows

| Item | Shape | Stage |
|---|---|---|
| Phone | Circle | 3 |
| Handset (IMEI) | Square | 3 |
| Account | Diamond | 3 |
| Other case | Hexagon | 3 |
| Person, IP address | To be decided | 4 |

| Link | Comes from |
|---|---|
| Called | Call records, one link per pair with count, first and last call |
| Used in handset | Call records, subject number and IMEI |
| Registered phone | Bank statement header, where the bank includes it |
| Also in case | The same phone, IMEI or account in another of the officer's cases |

- **Dashed item:** it appears in the records, but we hold no call record or statement for it. This is the officer's list of what to request next.
- Payments stay out of this graph. Clicking an account offers "Open money trail".
- People and IPs wait until stage 4 because they carry the most false-link risk. The same name is only ever "possible match, verify". A shared public IP needs port and time to match before it links anyone.

### 6.2 What the officer does

- **Starts small:** picks one item and sees its direct links. Clicking "Expand" adds more. Each expansion shows every handset, account and case link, plus the 50 most frequent contacts, and says how many are hidden.
- **Whole case view:** available, and opens showing contacts with at least 2 calls, with the hidden count displayed.
- **Item page:** the side panel shows a summary, a small local graph, and "Appears in", which lists source rows and other cases. This is the start of the number profile in FR-8.1.
- **Filters:** type, minimum calls, service numbers, colour groups. Date range comes in stage 4.
- **How are these two connected?** Pick two items and see the shortest path, up to 6 steps, with proof on each step. It uses recorded links only and never goes through service numbers or case items. If there is no path, it says so.

### 6.3 How it is served

- `GET /cases/{id}/graph` returns the case's items and grouped links. Abyss's existing code then handles depth, filters and colours in the window. This suits roughly 5,000 items on screen, the limit abyss documented. Beyond that, build the neighbourhood in the backend.
- `GET /cases/{id}/proof?link=...` returns the source rows behind one link, a page at a time.
- `GET /cases/{id}/trail?transaction=...` returns the trail with its match type and proof references.

## 7. What comes from abyss

| Abyss file | Use | Changes |
|---|---|---|
| `src/graph.js` | Drawing for both screens | Shapes by type, arrows, dashed links, link clicks, a fixed-position mode for the trail. Drag-to-link is left off by not passing `onLink`. |
| `src/lib/graphdata.js` | Depth, filters, colour groups | **Replace link building.** It resolves links by title (`makeResolver`) and picks one when titles clash. Ours uses exact IDs and keeps every link type between a pair. |
| `src/graphview.js` | Filter bar and settings | Connect to our data. Replace tag and folder filters with types. |
| `src/index.html` | Sidebar, graph and side-panel markup | Keep the layout, replace the wording. |
| `src/style.css` | Theme | Remove editor, splash and tour styles. |
| `src/icons.js` | Icons | Remove the Abyss logo. |
| `test/graphdata.test.js` | Tests | Adapt for the new link rules. |

Not copied: the editor, Anna storage and chat tools, vault import and export, GitHub import (it uses the internet), semantic search, and the tour.

Fonts are bundled. Abyss's Geist has no Tamil letters, so Noto Sans Tamil is added.

**Before the event:** confirm that the hackathon allows existing code, and declare it. Abyss has no licence, so any other contributor needs to agree.

## 8. Language, wording and accessibility

- Each view shows one language, chosen by the officer (changed 27 December 2026; it used to show both). All text lives in `strings.js`. A fluent Tamil speaker checks it before the demo.
- Allowed: "indicator to verify", "possible match", "last known balance". Not used: "guilty", "criminal", "mule", "risk score".
- Each screen has a table view of the same information, because a canvas cannot be read by keyboard or screen reader users. It is also useful for checking.
- Meaning never depends on colour alone.

## 9. Sample case and tests

`sample/generate.py` creates two synthetic cases with known answers. Every file is marked SYNTHETIC. Phone numbers start with 5, which Indian mobile numbers do not, so none is a real person's mobile.

Planted situations:

1. A victim payment that splits across several accounts and ends in cash
2. An account with no statement
3. A date-only statement, and one listed newest first
4. Two equal payments that both look like possible matches
5. An account with mixed funds, and money that returns to an earlier account
6. Two phones that never call each other but share a handset, with different 15th IMEI digits
7. A phone that appears in both cases
8. A call record with extra lines above the header, and an IMEI damaged by Excel
9. A service sender that contacts everyone
10. A payment missing from the receiving account's statement

**Tests that must pass:**

- The trail and graph exactly match the known answers.
- Every arrow and link returns at least one source row.
- An Administrator, and a different IO, are refused.
- The evidence folder's hashes are identical before and after a full run.
- A 100,000-row call record imports in under 3 minutes on the development laptop.
- Both screens work with the network turned off.

## 10. Order of work

Each stage after stage 0 ends with something we can show.

| Stage | Build | What we can demo |
|---|---|---|
| 0 | Sample case, database, app window | - |
| 1 | Login, cases, scan, hashing, CDR and bank parsing (CSV, XLS, XLSX), import summary, audit log | Evidence comes in safely, and nothing is lost silently |
| 2 | **Money trail** with proof and "act on first" | The main story |
| 3 | **Case graph** with other-case links and "how are these connected?" | The reveal |
| 4 | Time slider, date filter, PDF statements, CAF files and people, then IPDR files and IPs | Polish, plus two more mandatory parsers (FR-5.2, 5.3) |

The chat needs its own design next, since it is mandatory. Comparing local models on Tamil does not depend on any stage here and can start straight away.

## 11. Left to the builder

Exact column names, bank layout detection, spacing and colours within the abyss theme, and page sizes, as long as sections 4.4, 5.2 and 5.3 are followed exactly.

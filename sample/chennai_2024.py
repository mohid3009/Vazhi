"""A practice case that follows a real one: the Rs 4.67 crore "digital arrest" fraud in Chennai, September 2024.

    python -m sample.chennai_2024 OUTPUT_FOLDER

The method, places and totals come from news reports, listed in the case folder's README. The police records behind them
are not public, so every name, number, account, date and time is made up. The made-up money adds up to the reported totals.
"""
import sys
from datetime import datetime, timedelta
from pathlib import Path

from sample.generate import _csv, _pdf, _xlsx

CRIME_NO, INCIDENT = "STUDY 1/2024", "2024-09-10"
ABOUT = ("Practice case based on news reports of a Rs 4.67 crore digital arrest fraud in Chennai, September 2024. "
         "Names, numbers, accounts and exact dates are made up. See READ FIRST in the case folder.")
LAKH = 100_000
TOTAL, CASH, HELD = 467 * LAKH, 53 * LAKH, 5_268_000          # as reported: lost, seized in cash, returned to the complainant

COMPLAINANT, COURIER, OFFICER, HANDLER, COLLECTOR = (f"51000000{n}" for n in ("10", "01", "02", "03", "04"))
A_COMPLAINANT = "710000000010"
FIRST = {"A": "720000000101", "B": "720000000102", "C": "720000000103", "D": "720000000104"}        # D's statement is still to be requested
SECOND = {"1": "730000000201", "2": "730000000202", "3": "730000000203"}
TRADER = "740000000301"
HOLDER = {"A": "Holder One A", "B": "Holder One B", "C": "Holder One C", "D": "Holder One D", "1": "Holder Two A", "2": "Holder Two B", "3": "Holder Two C"}
PHONE = {"A": "5100000021", "B": "5100000022", "C": "5100000023", "1": "5100000031", "2": "5100000032", "3": "5100000033"}
FAKE_ROLES_HANDSET, HANDLER_HANDSET = "351000000000011", "351000000000029"

# when, from, to, lakhs. The complainant's five payments add up to 467.
PAID = [("10 11:20", "A", 95), ("10 15:05", "B", 120), ("11 11:40", "C", 87), ("11 15:30", "D", 100), ("12 14:10", "A", 65)]
MOVED = [("10 11:34", "A", "1", 45), ("10 11:41", "A", "2", 48), ("10 15:19", "B", "2", 60), ("10 15:26", "B", "3", 35),
         ("11 11:52", "C", "3", 50), ("11 11:58", "C", "1", 30), ("12 14:22", "A", "1", 40), ("12 14:29", "A", "3", 12)]
DRAWN = [("10 16:10", "B", 20, "VILLIVAKKAM"), ("11 13:05", "1", 15, "VILLIVAKKAM"), ("11 13:40", "2", 18, "TRIPLICANE")]
TO_TRADER = [("10 16:30", "1", 40 * LAKH), ("10 16:40", "2", 85 * LAKH), ("10 17:00", "3", 30 * LAKH), ("11 16:00", "1", 15 * LAKH), ("11 16:20", "3", 48 * LAKH),
             ("12 15:10", "1", 35 * LAKH), ("12 15:40", "3", 832_000)]

README = """READ FIRST

This is a practice case. It follows a real crime that was widely reported, but it is NOT the police record of that crime.
Do not use anything here as evidence or as a statement about any real person.

WHAT THE NEWS REPORTS SAY
- In September 2024 a 72-year-old retired engineer in Chennai lost Rs 4.67 crore.
- A caller said a parcel in the complainant's name held drugs and a fake passport, and that bank accounts opened with
  the complainant's Aadhaar were linked to hawala. The call was passed to a person posing as Mumbai police.
- The complainant was kept on video calls in a room alone, and told to move savings to an account for "RBI verification".
- The money was reportedly turned into the cryptocurrency USDT and moved abroad.
- Police traced a gang to Villivakkam and Triplicane and first arrested 13 people. Later reports give higher numbers.
- About Rs 53 lakh in cash was seized (one report also says Rs 50 lakh). Rs 52.68 lakh was later returned to the complainant.

WHAT IS MADE UP
- Every name, phone number, handset, account, bank, IP address, address and transaction number.
- Exact dates and times, the number of payments and accounts, and who called whom. The reports do not give these.
- The crime number and station.

HOW THE TWO FIT TOGETHER
- The complainant's five payments add up to Rs 4,67,00,000.
- Cash taken out adds up to Rs 53,00,000. Money still in the accounts adds up to Rs 52,68,000.
- Rs 2,61,32,000 goes to a crypto trader. Rs 1,00,00,000 went to an account whose statement is not in this folder.

SOURCES (read on 27 December 2026)
- PTI, 3 October 2024: https://www.newsdrum.in/national/senior-citizen-duped-of-rs-467-cr-following-digital-arrest-in-fedex-scam-7241282
- DT Next, 3 October 2024: https://www.dtnext.in/news/chennai/senior-citizen-loses-rs-47-crore-to-cyber-fraudsters-13-member-gang-busted-in-chennai-806040
- DT Next, March 2025: https://www.dtnext.in/news/chennai/chennai-police-refund-rs-526-lakh-to-72-year-old-victim-of-rs-467-cr-digital-arrest-scam-825461
"""


def _t(text: str) -> datetime:
    return datetime.strptime("2024-09-" + text, "%Y-%m-%d %H:%M")


def _entries() -> dict[str, list[tuple]]:
    """-> account key: (time, narration, ref, debit, credit), oldest first"""
    book: dict[str, list[tuple]] = {k: [] for k in ("V", *FIRST, *SECOND, "T")}
    number = {"V": A_COMPLAINANT, **FIRST, **SECOND, "T": TRADER}
    name = {"V": "COMPLAINANT", **{k: v.upper() for k, v in HOLDER.items()}, "T": "TRADER TEST"}
    book["V"] += [(_t("01 09:00"), "OPENING TRANSFER OWN ACCOUNT", "", 0, 840_000)]
    book["V"] += [(_t(at), "FIXED DEPOSIT CLOSED EARLY", "", 0, n * LAKH) for at, n in (("10 10:40", 215), ("11 10:55", 185), ("12 13:20", 65))]
    moves = [(at, "V", to, n * LAKH) for at, to, n in PAID] + [(at, a, b, n * LAKH) for at, a, b, n in MOVED] + [(at, a, "T", n) for at, a, n in TO_TRADER]
    for i, (at, a, b, rupees) in enumerate(sorted(moves), 1):
        ref = f"6240910{i:05}"
        book[a].append((_t(at), f"IMPS/{ref}/{name[b]}/A/C {number[b]}", ref, rupees, 0))
        book[b].append((_t(at) + timedelta(seconds=20), f"IMPS/{ref}/{name[a]}", ref, 0, rupees))
    for at, a, n, where in DRAWN:
        book[a].append((_t(at), f"CASH WDL BY CHEQUE {where} BRANCH", "", n * LAKH, 0))
    for day, at in (("10", "17:20"), ("11", "16:45"), ("12", "16:05")):            # everything the trader got that day
        book["T"].append((_t(f"{day} {at}"), "P2P USDT PURCHASE CRYPTO EXCHANGE", "", sum(n for t, _a, n in TO_TRADER if t[:2] == day), 0))
    return {k: sorted(v) for k, v in book.items()}


def _calls() -> dict[str, list[tuple]]:
    """-> phone: (time, other, seconds, type, tower)"""
    v, c, o, h = [], [], [], []

    def call(at: datetime, a: str, b: str, seconds: int) -> None:
        for who, log, tower in ((COMPLAINANT, v, "SYNTHETIC Tower, Abhiramapuram"), (COURIER, c, "SYNTHETIC Tower, Villivakkam"),
                                (OFFICER, o, "SYNTHETIC Tower, Villivakkam"), (HANDLER, h, "SYNTHETIC Tower, Triplicane")):
            if who in (a, b):
                log.append((at, b if who == a else a, seconds, "OUT" if who == a else "IN", tower))
    call(_t("10 09:12"), COURIER, COMPLAINANT, 410)                     # the parcel story
    call(_t("10 09:20"), COURIER, OFFICER, 65)                          # then passed on
    call(_t("10 09:24"), OFFICER, COMPLAINANT, 1980)
    for n in range(14):                                                 # the same courier story, tried on others
        call(_t("09 10:00") + timedelta(minutes=23 * n), COURIER, f"51000009{n:02}", 35 + 9 * n)
    for day in (10, 11, 12):
        call(_t(f"{day} 08:05"), OFFICER, COMPLAINANT, 240) if day > 10 else None
        call(_t(f"{day} 21:30"), OFFICER, COMPLAINANT, 420)
        call(_t(f"{day} 23:10"), OFFICER, HANDLER, 180)
    for at, to, _n in PAID:                                             # around every payment
        call(_t(at) - timedelta(minutes=9), OFFICER, HANDLER, 70)
        call(_t(at) - timedelta(minutes=4), OFFICER, COMPLAINANT, 310)
        if to in PHONE:
            call(_t(at) + timedelta(minutes=5), HANDLER, PHONE[to], 55)
    for at, a, _n, _where in DRAWN:
        call(_t(at) - timedelta(minutes=25), HANDLER, PHONE[a], 80)
        call(_t(at) + timedelta(minutes=15), HANDLER, COLLECTOR, 95)
    call(_t("12 17:05"), HANDLER, COLLECTOR, 150)
    call(_t("13 10:15"), COMPLAINANT, OFFICER, 0)                       # no answer: the fraud is noticed
    return {COMPLAINANT: sorted(v), COURIER: sorted(c), OFFICER: sorted(o), HANDLER: sorted(h)}


def generate(out: Path) -> Path:
    case = out / "PRACTICE case STUDY 1-2024"
    calls, bank = case / "calls", case / "bank"
    for d in (calls, bank):
        d.mkdir(parents=True, exist_ok=True)
    (case / "READ FIRST.txt").write_text(README, encoding="utf-8")

    imei = {COMPLAINANT: "351000000000045", COURIER: FAKE_ROLES_HANDSET, OFFICER: FAKE_ROLES_HANDSET, HANDLER: HANDLER_HANDSET}
    for phone, rows in _calls().items():
        head = ["Calling No", "Called No", "Call Date", "Call Time", "Dur(s)", "Call Type", "IMEI", "Tower Location"]
        made = [[phone if kind == "OUT" else other, other if kind == "OUT" else phone, f"{at:%d/%m/%Y}", f"{at:%H:%M:%S}", seconds, kind, imei[phone], tower] for at, other, seconds, kind, tower in rows]
        save, ext = (_xlsx, "xlsx") if phone == HANDLER else (_csv, "csv")
        save(calls / f"CDR_{phone}.{ext}", [["MADE-UP RECORD FOR PRACTICE"], [f"Call details for MSISDN {phone}"], []], head, made)

    owner = {"V": (A_COMPLAINANT, "Complainant (name withheld)", COMPLAINANT), "T": (TRADER, "Trader Test", "5100000041"),
             **{k: ({**FIRST, **SECOND}[k], HOLDER[k], PHONE[k]) for k in PHONE}}
    for k, rows in _entries().items():
        if k not in owner:
            continue
        number, holder, phone = owner[k]
        balance, lines = 0, []
        for at, text, ref, debit, credit in rows:
            balance += credit - debit
            lines.append([f"{at:%d/%m/%Y}", f"{at:%H:%M:%S}", text, ref, debit or "", credit or "", balance])
        _csv(bank / f"Statement_{number}.csv", [["MADE-UP BANK FOR PRACTICE"], ["Account Number", number], ["Account Holder", holder], ["Registered Mobile", phone], []],
             ["Txn Date", "Txn Time", "Narration", "Ref No", "Debit", "Credit", "Balance"], lines)

    # The "remote investigation" video calls
    _csv(case / f"IPDR_{OFFICER}.csv", [["MADE-UP RECORD FOR PRACTICE"]],
         ["MSISDN", "Source IP", "Source Port", "Public IP", "Public Port", "Destination IP", "Destination Port", "Session Start", "Session End", "Data Volume", "IMEI"],
         [[OFFICER, "10.0.0.21", str(5001 + i), "192.0.2.77", str(41001 + i), "198.51.100.30", "443", f"{day}/09/2024 {a}:00", f"{day}/09/2024 {b}:00", str(900_000_000 + i), FAKE_ROLES_HANDSET]
          for i, (day, a, b) in enumerate((("10", "10:02", "13:30"), ("10", "14:10", "18:40"), ("11", "09:05", "13:00"), ("11", "14:00", "18:15"), ("12", "09:10", "15:00")))])

    _csv(case / "CAF_table.csv", [], ["Mobile No", "Name", "Father/Spouse Name", "DOB", "Address", "ID Type", "ID Number", "SIM No", "IMEI at activation", "Activation Date", "Operator", "Circle"],
         [[COURIER, "Subscriber Test A", "Parent Test A", "01/01/1995", "Made-up address, Villivakkam, Chennai", "Voter ID", "PRACTICE01", "8991000000000000101", FAKE_ROLES_HANDSET, "28/08/2024", "Practice Telecom", "Chennai"],
          [HANDLER, "Subscriber Test C", "Parent Test C", "03/03/1991", "Made-up address, Triplicane, Chennai", "Voter ID", "PRACTICE03", "8991000000000000103", HANDLER_HANDSET, "02/06/2023", "Practice Telecom", "Chennai"]])
    _pdf(case / f"CAF_{OFFICER}.pdf", ["MADE-UP CUSTOMER APPLICATION FORM FOR PRACTICE", f"Mobile Number: {OFFICER}", "Name of Subscriber: Subscriber Test B", "Father/Spouse Name: Parent Test B",
                                       "Date of Birth: 02/02/1993", "Address: Made-up address, Villivakkam, Chennai", "ID Type: Driving Licence", "ID Number: PRACTICE02",
                                       "ICCID: 8991000000000000102", "Activation Date: 28/08/2024", "Operator: Practice Telecom Two", "Circle: Chennai"])
    return case


if __name__ == "__main__":
    print(generate(Path(sys.argv[1])))

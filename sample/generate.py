"""Makes two synthetic cases with known answers.

    python -m sample.generate OUTPUT_FOLDER

Nobody here is real. Phone numbers start with 5, which Indian mobile numbers do not.
"""
import csv
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

import openpyxl
import pypdfium2
from fpdf import FPDF
from PIL import ImageFilter

S1, S2, S3, HELPER, VICTIM = "5000000001", "5000000002", "5000000003", "5000000020", "5000000010"
A_VICTIM, A_4471, A_9023, A_7750, A_1188, A_X, A_Y = (
    "100000000001", "200000004471", "300000009023", "400000007750", "500000001188", "600000000061", "600000000062")
DAY = datetime(2026, 11, 12)
IMEI_S1, IMEI_S2 = "350000000000017", "350000000000010"      # same handset: only the last digit differs


def _csv(path: Path, above: list[list], header: list, rows: list[list]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([*above, header, *rows])


def _xlsx(path: Path, above: list[list], header: list, rows: list[list]) -> None:
    book = openpyxl.Workbook()
    for r in [*above, header, *rows]:
        book.active.append(r)
    book.save(path)


def _pdf(path: Path, lines: list[str], table: list[list[str]] = ()) -> None:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=9)
    for x in lines:
        pdf.cell(0, 6, x, new_x="LMARGIN", new_y="NEXT")
    if table:
        with pdf.table() as t:
            for r in table:
                t.row(r)
    pdf.output(str(path))


def paper(out: Path) -> Path:
    """The statement of the account that got the last payment, as a slightly crooked scan. For the demo of reading papers."""
    made = out / "bank" / "7750 paper statement.png"
    if not made.exists():
        pdf = made.with_suffix(".pdf")
        _pdf(pdf, ["SYNTHETIC BANK OF TESTING", f"Account Number: {A_7750}", "Account Holder: Suresh Test", "Registered Mobile: 5000000024"],
             [["Date", "Narration", "Debit", "Credit", "Balance"], ["10/11/2026", "INTEREST", "", "1,000.00", "1,000.00"], ["12/11/2026", "NEFT/SYNBN26317000001/RAVI TEST", "", "2,45,000.00", "2,46,000.00"],
              ["12/11/2026", "ATM WDL SALEM TEST", "40,000.00", "", "2,06,000.00"], ["13/11/2026", "IMPS/611111111108/MANI TEST", "1,50,000.00", "", "56,000.00"]])
        with pypdfium2.PdfDocument(pdf) as d:
            im = d[0].render(scale=200 / 72).to_pil().convert("RGB")
        im.crop((0, 0, im.width, im.height * 2 // 5)).rotate(0.8, expand=True, fillcolor=(236, 232, 222), resample=3).filter(ImageFilter.GaussianBlur(0.8)).save(made)
        pdf.unlink()
    return made


def _calls_s1() -> list[tuple]:
    rng = random.Random(7)
    calls = [(S1, HELPER, DAY.replace(hour=13, minute=58), 95, "OUT", "")]                              # 4 minutes before the payment
    calls += [(S1, S3, DAY - timedelta(days=d, hours=-2, minutes=-10 * d), 60, "OUT", "") for d in range(1, 6)]     # 2 am to 3 am
    calls += [(S1, HELPER, DAY.replace(hour=9) + timedelta(minutes=11 * i), 30, "OUT", "") for i in range(22)]      # a busy day
    calls += [(HELPER, S1, DAY - timedelta(days=d, hours=-15), 40, "IN", "") for d in range(1, 8)]
    calls += [(S1, VICTIM, DAY.replace(hour=13, minute=30), 310, "OUT", ""), (S1, VICTIM, DAY.replace(hour=13, minute=50), 200, "OUT", "")]
    calls += [(S1, "5000000077", DAY.replace(hour=18), 0, "CALL FORWARD", "5000000099")]
    calls += [("AD-HDFCBK", S1, DAY - timedelta(days=d, hours=-11), 0, "SMS IN", "") for d in range(0, 10)]
    calls += [(S1, f"50000003{rng.randrange(30):02}", DAY - timedelta(days=rng.randrange(1, 30), minutes=-rng.randrange(480, 1200)), rng.randrange(5, 300), "OUT", "") for _ in range(40)]
    return sorted(calls, key=lambda c: c[2])


def generate(out: Path) -> dict[str, Path]:
    one, two = out / "SYNTHETIC case 101-2026", out / "SYNTHETIC case 102-2026"
    for d in (one / "calls", one / "bank", two):
        d.mkdir(parents=True, exist_ok=True)

    # Call record with lines above the heading, one Excel-damaged handset number and one unreadable row
    rows = [[a, b, t.strftime("%d/%m/%Y"), t.strftime("%H:%M:%S"), dur, kind, IMEI_S1, "404400000000001", "404-40-1201-55", "SYNTHETIC Tower, Anna Nagar", f]
            for a, b, t, dur, kind, f in _calls_s1()]
    rows[3][6] = "3.50000E+14"
    rows.append([S1, HELPER, "not a date", "", "10", "OUT", IMEI_S1, "", "", "", ""])
    _csv(one / "calls" / "CDR_5000000001.csv", [["SYNTHETIC TELECOM LTD"], [f"Call details for MSISDN {S1}"], []],
         ["Calling No", "Called No", "Call Date", "Call Time", "Dur(s)", "Call Type", "IMEI", "IMSI", "First Cell ID", "Tower Location", "Call Forward"], rows)

    # A different layout: Excel, target number first
    rows = [[S2, HELPER, DAY - timedelta(days=d, hours=-10), 75, "Incoming" if d % 2 else "Outgoing", IMEI_S2] for d in range(8)]
    rows += [[S2, "AD-HDFCBK", DAY - timedelta(days=d, hours=-12), 0, "SMS-MT", IMEI_S2] for d in range(5)]
    _xlsx(one / "calls" / "CDR_5000000002.xlsx", [["SYNTHETIC operator two"]], ["Target No", "B Party No", "Date Time", "Duration", "Call Type", "IMEI"], rows)

    # Statements
    head = ["Txn Date", "Txn Time", "Narration", "Ref No", "Debit", "Credit", "Balance"]
    bank = one / "bank"

    def statement(name, account, holder, mobile, rows, columns=head, save=_csv):
        save(bank / name, [["SYNTHETIC BANK OF TESTING"], ["Account Number", account], ["Account Holder", holder], ["Registered Mobile", mobile], []], columns, rows)

    statement("victim.csv", A_VICTIM, "Test Victim", VICTIM, [
        ["10/11/2026", "10:00:00", "SALARY CREDIT", "", "", "600000", "600000"],
        ["12/11/2026", "14:02:00", f"IMPS/611111111101/TEST RECEIVER/A/C {A_4471}", "611111111101", "480000", "", "120000"]])
    statement("4471.csv", A_4471, "Murugan S", S1, [
        ["11/11/2026", "09:00:00", "CASH DEPOSIT", "", "", "5000", "5000"],
        ["12/11/2026", "14:02:10", "IMPS/611111111101/TEST VICTIM", "611111111101", "", "480000", "485000"],
        ["12/11/2026", "14:09:00", f"UPI/611111111102/RAVI TEST/A/C {A_9023}", "611111111102", "250000", "", "235000"],
        ["12/11/2026", "14:11:00", f"IMPS/611111111103/KUMAR TEST/A/C {A_1188}", "611111111103", "200000", "", "35000"],
        ["12/11/2026", "14:15:00", f"IMPS/611111111104/KUMAR TEST/A/C {A_1188}", "611111111104", "10000", "", "25000"],      # never arrives
        ["12/11/2026", "15:30:00", f"IMPS/611111111106/KUMAR TEST/A/C {A_1188}", "611111111106", "", "20000", "45000"]])     # money comes back
    # amount with Dr/Cr, and the receiving account has no statement
    statement("9023.xlsx", A_9023, "Ravi Test", "5000000021", [
        ["12-Nov-2026 14:09:20", "UPI/611111111102/MURUGAN S", "250000", "CR", "252000"],
        ["12-Nov-2026 14:21:00", f"NEFT/SYNBN26317000001/SURESH TEST/A/C {A_7750}", "245000", "DR", "7000"]],
        ["Transaction Date Time", "Description", "Amount (INR)", "Dr/Cr", "Balance (INR)"], _xlsx)
    # dates only, newest first
    statement("1188.csv", A_1188, "Kumar Test", "5000000022", [
        ["12/11/26", f"IMPS/611111111106/MURUGAN S/A/C {A_4471}", "20,000.00", "", "31,000.00"],
        ["12/11/26", "TRANSFER", "50,000.00", "", "51,000.00"],
        ["12/11/26", "ATM WDL CHENNAI TEST", "1,00,000.00", "", "1,01,000.00"],
        ["12/11/26", "IMPS/611111111103/MURUGAN S", "", "2,00,000.00", "2,01,000.00"],
        ["09/11/26", "INTEREST", "", "1,000.00", "1,000.00"]], ["Date", "Particulars", "Withdrawals", "Deposits", "Balance"])
    # two equal credits that could each be the unexplained 50,000
    statement("0061.csv", A_X, "Person X Test", "5000000023", [["12/11/2026", "16:00:00", "DEPOSIT", "", "", "50000", "50000"]])
    _pdf(bank / "0062.pdf", ["SYNTHETIC BANK OF TESTING", f"Account Number: {A_Y}", "Account Holder: Person Y Test"],
         [["Date", "Narration", "Debit", "Credit", "Balance"], ["12/11/2026", "DEPOSIT", "", "50,000.00", "50,000.00"], ["13/11/2026", "ATM WDL", "4,000.00", "", "46,000.00"]])

    # Internet sessions
    _csv(one / "IPDR_5000000001.csv", [["SYNTHETIC IPDR"]],
         ["MSISDN", "Source IP", "Source Port", "Public IP", "Public Port", "Destination IP", "Destination Port", "Session Start", "Session End", "Data Volume", "IMEI"],
         [[S1, "10.0.0.7", "5001", "192.0.2.15", "40001", "198.51.100.4", "443", "12/11/2026 14:00:00", "12/11/2026 14:30:00", "150000", IMEI_S1],
          [S1, "10.0.0.7", "5002", "192.0.2.15", "40002", "198.51.100.9", "443", "12/11/2026 20:00:00", "12/11/2026 20:05:00", "9000", IMEI_S1]])

    # Subscriber details: a table and a form
    _csv(one / "CAF_table.csv", [], ["Mobile No", "Name", "Father/Spouse Name", "DOB", "Address", "ID Type", "ID Number", "SIM No", "IMEI at activation", "Activation Date", "Operator", "Circle"],
         [[S1, "Murugan S", "Selvam Test", "01/01/1990", "1 Synthetic Street, Chennai", "Voter ID", "TEST0001", "8991000000000000001", IMEI_S1, "01/06/2026", "Synthetic Telecom", "Tamil Nadu"]])
    _pdf(one / "CAF_5000000002.pdf", ["SYNTHETIC CUSTOMER APPLICATION FORM", f"Mobile Number: {S2}", "Name of Subscriber: Ravi Test", "Father/Spouse Name: Mani Test",
                                      "Date of Birth: 02/02/1992", "Address: 2 Synthetic Street, Madurai", "ID Type: Driving Licence", "ID Number: TEST0002",
                                      "ICCID: 8991000000000000002", "Activation Date: 05/06/2026", "Operator: Synthetic Two", "Circle: Tamil Nadu"])

    # Files that must be reported and skipped
    (one / "scan.png").write_bytes(bytes.fromhex("89504e470d0a1a0a") + b"SYNTHETIC")
    (one / "broken.xlsx").write_bytes(b"this is not a workbook")
    (one / "notes.xyz").write_bytes(b"SYNTHETIC")

    # Second case: shares one phone with the first
    _csv(two / "CDR_5000000050.csv", [["SYNTHETIC"], ["MSISDN: 5000000050"]], ["Calling No", "Called No", "Call Date", "Call Time", "Duration", "Call Type", "IMEI"],
         [["5000000050", S3, "01/10/2026", "11:00:00", 60, "OUT", "351111111111110"], ["5000000050", S3, "02/10/2026", "11:00:00", 60, "OUT", "351111111111110"],
          ["5000000051", "5000000050", "02/10/2026", "12:00:00", 20, "IN", "351111111111110"]])
    return {"one": one, "two": two}


def big_cdr(path: Path, rows: int = 100_000) -> None:
    rng = random.Random(1)
    _csv(path, [["SYNTHETIC"], [f"MSISDN {S1}"]], ["Calling No", "Called No", "Call Date", "Call Time", "Duration", "Call Type", "IMEI"],
         [[S1, f"5{rng.randrange(10**4):09}", (t := DAY - timedelta(minutes=i)).strftime("%d/%m/%Y"), t.strftime("%H:%M:%S"), rng.randrange(600), "OUT", IMEI_S1] for i in range(rows)])


if __name__ == "__main__":
    print(generate(Path(sys.argv[1])))

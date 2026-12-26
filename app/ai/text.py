"""Reads an officer's question without a model: its language, and the numbers, dates,
amounts and known names in it. Those are swapped for tags (P1, A1, ...) so the model
never has to copy a digit."""
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, Literal

TAMIL = "\u0b80-\u0bff"

# Common Tamil words as officers type them in English letters, with frequent misspellings.
TANGLISH = set("""
yaar yaaru yaru yar yaarukku enna ennaa yenna enga engae enge eppo eppa eppadi epdi yen
evlo evalo evvalavu ethana ethanai entha endha indha intha andha antha idhu ithu adhu athu
ivan avan ivar avar avanga ivanga inga anga ku kku oda kooda koodaa la irundhu irunthu
pannanga panna pannunga pannuna pannirukkan pannirukanga pannaan panran pesinaan pesina
irukku iruku iruka irukka illa illai illaya sollu sollunga kaattu kaatu kaami kodu kudu
kudunga venum vendum adhigama athigama adikadi panam kaasu poachu pochu pona vandhuchu
vanthuchu mattum ellam ellaam apparam adutha aduthu munnadi pinnadi neram naal maasam
masam thethi eduthaan edutha anuppinaan anuppuna mela keezha sattam vazhakku
""".split())

# Endings that can follow a Tamil name ("முருகன்" -> "முருகனுக்கு"). Only these are accepted,
# so a different name that merely starts the same way is not matched.
CASE_ENDINGS = "்|ுக்கு|க்கு|ிடம்|ிடமிருந்து|ின்|ுடன்|ோடு|ுடைய|ை|ால்"


@dataclass(frozen=True)
class Tagged:
    text: str
    values: dict[str, str]
    hours: tuple[int, int] | None = None


def detect_language(text: str) -> Literal["ta", "en", "tanglish"]:
    if re.search(f"[{TAMIL}]", text):
        return "ta"
    words = re.findall(r"[a-z]+", text.lower())
    return "tanglish" if TANGLISH.intersection(words) else "en"


_UNIT = {"lakh": 10**5, "lakhs": 10**5, "லட்சம்": 10**5, "crore": 10**7, "crores": 10**7, "கோடி": 10**7, "thousand": 1000, "ஆயிரம்": 1000}
_NUM = r"\d[\d,]*(?:\.\d+)?"
_UNITS = "|".join(sorted(_UNIT, key=len, reverse=True))
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()

_FOUND = re.compile(rf"""
    (?P<ip>(?<![\d.])\d{{1,3}}(?:\.\d{{1,3}}){{3}}(?![\d.]))
  | (?P<iso>(?<!\d)\d{{4}}-\d{{1,2}}-\d{{1,2}}(?!\d))
  | (?P<dmy>(?<!\d)\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{4}}(?!\d))
  | (?P<dmon>(?<!\d)\d{{1,2}}\s+(?:{'|'.join(_MONTHS)})[a-z]*\.?,?\s+\d{{4}}(?!\d))
  | (?P<money>(?:₹|\brs\.?|\binr\b)\s*{_NUM}(?:\s*(?:{_UNITS}))?
             |(?<![\d.]){_NUM}\s*(?:{_UNITS}|rupees?\b|ரூபாய்))
  | (?P<imei_label>\bimei\b(?:\s+(?:no\.?|number))?[\s:#-]*)(?P<imei>\d{{14,16}})(?!\d)
  | (?P<acc_label>(?:\baccount\b|\bacct\b|\ba/c\b|கணக்கு)(?:\s+(?:no\.?|number|எண்))?[\s:#-]*)(?P<acc>\d{{9,18}})(?!\d)
  | (?P<phone>(?<![\d+])(?:\+91|0091|91|0)?[\s-]?\d{{5}}[\s-]?\d{{5}}(?!\d))
  | (?P<long>(?<!\d)\d{{11,18}}(?!\d))
""", re.I | re.X)


def _luhn(d: str) -> bool:
    total = 0
    for i, c in enumerate(reversed(d)):
        n = int(c) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _iso(y: str, m: int, d: str) -> str | None:
    try:
        return date(int(y), m, int(d)).isoformat()
    except ValueError:
        return None


def _amount(raw: str) -> str:
    n = Decimal(re.search(_NUM, raw).group().replace(",", ""))
    unit = re.search(_UNITS, raw, re.I)
    if unit:
        n *= _UNIT[unit.group().lower()]
    return str(int(n)) if n == n.to_integral_value() else str(n.normalize())


def _read(m: re.Match) -> tuple[str, str, str | None]:
    """-> (text to keep in front, tag letter, value or None if it is not a real one)."""
    g = m.groupdict()
    if g["ip"]:
        return "", "N", g["ip"] if all(int(p) < 256 for p in g["ip"].split(".")) else None
    if g["iso"]:
        y, mo, d = g["iso"].split("-")
        return "", "D", _iso(y, int(mo), d)
    if g["dmy"]:
        d, mo, y = re.split("[/-]", g["dmy"])
        return "", "D", _iso(y, int(mo), d)
    if g["dmon"]:
        d, mo, y = re.split(r"[\s,.]+", g["dmon"])
        return "", "D", _iso(y, _MONTHS.index(mo[:3].lower()) + 1, d)
    if g["money"]:
        return "", "M", _amount(g["money"])
    if g["imei"]:
        return g["imei_label"], "I", g["imei"]
    if g["acc"]:
        return g["acc_label"], "A", g["acc"]
    if g["phone"]:
        lead = g["phone"][:len(g["phone"]) - len(g["phone"].lstrip())]
        return lead, "P", re.sub(r"\D", "", g["phone"])[-10:]
    d = g["long"]
    return "", "I" if len(d) == 15 and _luhn(d) else "A", d


def _hour(n: str, half: str) -> int | None:
    h = int(n)
    if not 1 <= h <= 12:
        return None
    return h % 12 + (12 if half.lower() == "pm" else 0)


def _hours(text: str) -> tuple[int, int] | None:
    m = re.search(r"\b(\d{1,2})\s*(am|pm)?\s*(?:to|and|-|–)\s*(\d{1,2})\s*(am|pm)\b", text, re.I)
    if m:
        a, b = _hour(m[1], m[2] or m[4]), _hour(m[3], m[4])
        return (a, b) if a is not None and b is not None else None
    m = re.search(r"\b([01]?\d|2[0-3]):00\s*(?:to|and|-|–)\s*([01]?\d|2[0-3]):00\b", text, re.I)
    return (int(m[1]), int(m[2])) if m else None


def _name_pattern(name: str) -> str:
    words = r"\s+".join(re.escape(w) for w in name.split())
    if re.search(f"[{TAMIL}]", name):
        stem = words[:-1] if name.endswith("்") else words
        endings = CASE_ENDINGS if name.endswith("்") else f"(?:{CASE_ENDINGS})?"
        return f"(?<![{TAMIL}]){stem}(?:{endings})(?![{TAMIL}])"
    return rf"(?<!\w){words}(?!\w)"


def tag(text: str, known_names: Iterable[str] = ()) -> Tagged:
    values: dict[str, str] = {}
    seen: dict[tuple[str, str], str] = {}

    def give(letter: str, value: str) -> str:
        if (letter, value) not in seen:
            t = f"{letter}{sum(k[0] == letter for k in seen) + 1}"
            seen[letter, value] = t
            values[t] = value
        return seen[letter, value]

    out = text
    for name in sorted({n.strip() for n in known_names if n.strip()}, key=len, reverse=True):
        out = re.sub(_name_pattern(name), lambda _: give("H", name), out, flags=re.I)

    def swap(m: re.Match) -> str:
        lead, letter, value = _read(m)
        return m.group() if value is None else lead + give(letter, value)

    return Tagged(_FOUND.sub(swap, out), values, _hours(text))

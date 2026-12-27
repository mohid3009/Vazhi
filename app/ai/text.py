"""Reads an officer's question without a model: its language, and the numbers, dates,
amounts and known names in it. Those are swapped for tags (P1, A1, ...) so the model
never has to copy a digit. What looks like one of these but cannot be read is reported in
Tagged.unread, so the officer is asked instead of getting an answer that ignores it."""
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, Literal

from app.ai import tanglish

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
masam thethi avaru ivaru yarukku yaruku yaaruku yarkitta yaarkitta pesuraru pesunaru pesuran pesuna
edhu ethu edhavadhu yaaravadhu eppovadhu kitta innum innaiku innaikku sollunga vandha vantha indhaa eduthaan edutha anuppinaan anuppuna mela keezha sattam vazhakku
""".split())

# Endings that can follow a Tamil name ("முருகன்" -> "முருகனுக்கு"). Only these are accepted,
# so a different name that merely starts the same way is not matched.
_CASE = "ுக்கு|க்கு|ிடம்|ிடமிருந்து|ின்|ுடன்|ோடு|ுடைய|ை|ால்"


@dataclass(frozen=True)
class Tagged:
    text: str
    values: dict[str, str]
    hours: tuple[int, int] | None = None
    unread: str | None = None       # name of the message in wording.json to ask with
    round: bool = False             # only round amounts are wanted
    rapid: bool = False             # only money that came and left quickly is wanted


_ROUND = re.compile(
    r"\bround(?:ed)?[\s-]+(?:amounts?|figures?|sums?|numbers?|values?|transfers?|transactions?|payments?|credits?|debits?|deposits?|withdrawals?|thousands?|lakhs?|rupees?)\b"
    r"|\bround[\s-]?(?:ah|aa|ana)\b|ரவுண்ட்|முழுத் ?தொகை(?:கள்|களில்|யிலான)", re.I)
# Money that came and left quickly: a word for quick, one for money and one for moving. Who was called and where the money went are other questions.
_RAPID = re.compile(
    rf"^(?!.*(?:\bcall|\bspoke|\btalk|\bphon|\bpesi|^\W*where\b|\bwhere (?:did|does|do|has|have|is|was)\b|\benga|அழை|பேசி|எங்க))(?=.*(?:\b(?:rapid|quick|fast|immediate|instant)(?:ly)?\b|\b(?:soon|right|straight|just) (?:after|away)\b|\bwithin (?:a few |\d+ )?minutes?\b"
    rf"|\b(?:udane|odane|udanae|vegama|seekiram)\b|உடனே|உடனடி|வேகமாக|விரைவா))(?=.*(?:\b(?:money|credit|debit|deposit|account|amount|payment|transaction|transfer|pa?nam|kaa?su)|பண|கணக்க|தொகை))"
    rf"(?=.*(?:\bdebit|\bsent\b|\bleft\b|\bout\b|\bwithdr|\btransfer|\bmov|\bpass|\bveliy|\bpo(?:na|chu|achu)\b|\beduth|\banupp|வெளிய|போன|போனது|எடுத்த|அனுப்ப|மாறி|மாற்ற))", re.I | re.S)


def wants(text: str) -> dict[str, bool]:
    """Limits on payments that are said in words."""
    return {"round": bool(_ROUND.search(text)), "rapid": bool(_RAPID.search(text))}


# Tamil verb endings typed in English letters: "pesirukka", "nadandhuchu", "vaanganum". No English word looks like these.
_TAMIL_VERB = re.compile(r"[a-z]{2,}(?:irukka|irukku|irukanga|irukangala|irukkanga|udhu|uchu|aachu|aanga|ttanga|anganum|angala|judhu|juthu)")


def detect_language(text: str) -> Literal["ta", "en", "tanglish"]:
    if re.search(f"[{TAMIL}]", text):
        return "ta"
    words = re.findall(r"[a-z]+", text.lower())
    return "tanglish" if TANGLISH.intersection(words) or any(_TAMIL_VERB.fullmatch(w) for w in words) or tanglish.known(words) > 1 else "en"


_UNIT_WORDS = {
    10**5: "lakhs? lacs? lakhs l latcham latchathu laksham latsam லட்சம் லட்சத்து லட்ச",
    10**7: "crores? cr kodi கோடியே கோடி",
    1000: "thousand k aayiram ஆயிரத்து ஆயிரம் ஆயிர",
}
_UNIT = {w: n for n, words in _UNIT_WORDS.items() for w in words.split()}
_KU = "(?:u?k?kum?)?"            # "lakhukku": the ending is typed as part of the word
_by_length = sorted(_UNIT, key=len, reverse=True)
_UNITS = rf"(?:(?:{'|'.join(w for w in _by_length if len(w) > 3)}){_KU}|(?:{'|'.join(w for w in _by_length if len(w) <= 3)}))(?![a-z])"
_NUM = r"\d[\d,]*(?:\.\d+)?"
_SUMS = rf"{_NUM}\s*{_UNITS}(?:\s*{_NUM}\s*{_UNITS})*"
_MONTH_WORDS = [
    "jan(?:uary)?|ஜனவரி", "feb(?:ruary)?|பிப்ரவரி", "mar(?:ch)?|மார்ச்", "apr(?:il)?|ஏப்ரல்", "may|மே", "june?|ஜூன்", "july?|ஜூலை",
    "aug(?:ust)?|ஆகஸ்ட்", "sept?(?:ember)?|செப்டம்பர்", "oct(?:ober)?|அக்டோபர்", "nov(?:ember)?|நவம்பர்", "dec(?:ember)?|டிசம்பர்",
]
_MONTH = rf"(?<![a-z{TAMIL}])(?:{'|'.join(_MONTH_WORDS)})(?![a-z{TAMIL}])\.?"
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_ACCOUNT = rf"\b(?:acc?o?u?nts?|acct|a/c)\b|கணக்க[{TAMIL}]*|அக்க[வௌ]ு?ண்ட்"          # கணக்கு, கணக்கில், கணக்கிலிருந்து
_LABELLED = r"(?:\d{9,18}(?!\d)|(?:\d[ -]?){8,17}\d(?![\d/]|\.\d))"      # digits together, or split by spaces or dashes

_FOUND = re.compile(rf"""
    (?P<ip>(?<![\d.])\d{{1,3}}(?:\.\d{{1,3}}){{3}}(?![\d.]))
  | (?P<iso>(?<!\d)\d{{4}}-\d{{1,2}}-\d{{1,2}}(?!\d))
  | (?P<dmy>(?<![\d/.-])\d{{1,2}}(?P<sep>[/.-])\d{{1,2}}(?P=sep)(?:\d{{4}}|\d\d)(?![\d/]|[.-]\d))
  | (?P<dmon>(?<!\d){_DAY}\s*{_MONTH},?\s*\d{{4}}(?!\d))
  | (?P<mdon>{_MONTH}\s*{_DAY},?\s+\d{{4}}(?!\d))
  | (?P<money>(?:₹|\brs\.?|\binr\b)\s*(?:{_SUMS}|{_NUM}(?![\w.]))
             |(?<![\d.]){_SUMS}
             |(?<![\d.]){_NUM}\s*(?:rupees?\b|rooba[iy]?\b|amount\b|ரூபாய்|/-))
  | (?P<imei_label>(?:\b(?:imei|handset)\b|கைபேசி)(?:\s+(?:no\.?|number|எண்))?[\s:#-]*)(?P<imei>{_LABELLED})
  | (?P<acc_label>(?:{_ACCOUNT})(?:\s+(?:no\.?|number|எண்))?[\s:#-]*)(?P<acc>{_LABELLED})
  | (?P<phone>(?<![\d+])(?:\+91|0091|91|0)?[\s-]?\d{{5}}[\s-]?\d{{5}}(?!\d))
  | (?P<long>(?<!\d)\d{{11,18}}(?!\d))
""", re.I | re.X)

# "above 2 lakh" is not "2 lakh". The amount keeps the sign, so a search never leaves out the larger ones.
_THAN = r"(?:\s+(?:or\s+)?equals?\s+to|\s+(?:about|around|the|amounts?|of))*\s*"
_OVER = r"(?:above|over|beyond|exceed(?:s|ed|ing)?|cross(?:es|ed|ing)?|(?:more|greater|higher|larger|bigger)\s+than)"
_UNDER = r"(?:below|under|(?:less|lower|smaller|fewer)\s+than)"
_NOT = r"\b(?:not|no|never|without|cannot|didn['’]?t|doesn['’]?t|don['’]?t)\s+(?:(?:be|go|going)\s+)?"
_ENDING = rf"(?:-?[{TAMIL}]+|\s*-?k?kum?\b)?\s*(?:(?:and|or)\s+)?"        # what may stand between an amount and "mela"
_ALONE = r"(?!\s*(?:than\b|M\d))"                       # "2 lakh more than once", "above 1 lakh and below 2 lakh"
_NOT_LESS = re.compile(rf"{_NOT}{_UNDER}{_THAN}\b(M\d+)", re.I)
_NOT_MORE = re.compile(rf"{_NOT}{_OVER}{_THAN}\b(M\d+)", re.I)
_MORE = re.compile(
    rf"(?:\b(?:{_OVER}|at ?least|min(?:imum)?)|>\s*=?|≥){_THAN}\b(M\d+)"
    rf"|(M\d+){_ENDING}(?:above|more|higher|greater|upwards?|onwards?|minimum|plus\b|\+|mela|mel\b|a[dt]h?igam|மேல்|மேலே|மேலான|மேற்பட்ட|அதிக){_ALONE}", re.I)
_LESS = re.compile(
    rf"(?:\b(?:{_UNDER}|at ?most|up ?to|within|max(?:imum)?)|<\s*=?|≤){_THAN}\b(M\d+)"
    rf"|(M\d+){_ENDING}(?:below|under|less|lower|maximum|keezha|kee?zh?e|kizha|kila|kammi|kuraiv|கீழ்|கீழே|குறைவ|குறைந்த|உட்பட்ட){_ALONE}", re.I)
_RANGE = re.compile(
    rf"\bbetween\s+(M\d+)\s*(?:and|to|-|–)\s*(M\d+)|(M\d+)\s*(?:to|-|–|mu[dt]h?al|முதல்)\s*(M\d+)"
    rf"|(M\d+){_ENDING}(M\d+){_ENDING}(?:na[dt]u|idaiy|இடை|நடு)", re.I)
# A comparison that no pattern above understood. "More than once" is about something else.
_COMPARED = re.compile(
    rf"\b(?:above|below|exceed\w*|(?:more|greater|higher|larger|less|lower|smaller)\s+than(?!\s+(?:once|twice|one\b|two\b|\w+\s+times))|at ?least|at ?most|around|approx\w*|roughly|nearly|almost)\b"
    r"|[<>≤≥]|\d\s*(?:to|-|–|or|and)\s*M\d", re.I)
_UNIT_LEFT = re.compile(r"\b(?:lakhs?|lacs?|latcham|laksham|crores?|thousand)\b|லட்ச|கோடி|ஆயிரம்|ஆயிரத்", re.I)

# What is left after tagging that still looks like something the officer meant.
_UNREAD_DATE = re.compile(
    rf"\d\s*/\s*\d|\d[.-]\d{{1,2}}[.-]\d|{_DAY}\s*{_MONTH}|{_MONTH}\s*\d|(?<!\d)(?:19|20)\d\d(?!\d)", re.I)
_OPEN_DATE = re.compile(
    r"\b(?:after|before|since|until|till)\s+(?:the\s+)?D\d"
    r"|D\d+\s*(?:-?ku|-?க்கு|la irundhu)?\s*(?:apparam|aprom|appuram|pinnadi|munnadi|பிறகு|பின்|முன்)", re.I)
_UNREAD_NUMBER = re.compile(r"\d(?:[\s,.-]?\d){3,}|\d\.\d|[x*]{2,}\s?\d{2,}|(?:₹|\brs\.?)\s*\d", re.I)
_UNREAD_TIME = re.compile(r"\d\s*(?:am|pm|mani|மணி)(?![a-z])", re.I)


def _luhn(d: str) -> bool:
    total = 0
    for i, c in enumerate(reversed(d)):
        n = int(c) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _iso(y: str, m: str, d: str) -> str | None:
    try:
        return date(int(y) + (2000 if len(y) == 2 else 0), int(m), int(re.match(r"\d+", d).group())).isoformat()
    except ValueError:
        return None


def _month(text: str) -> str:
    return next(str(i) for i, w in enumerate(_MONTH_WORDS, 1) if re.search(f"(?:{w})(?![a-z{TAMIL}])", text, re.I))


def _amount(raw: str) -> str:
    pairs = re.findall(rf"({_NUM})\s*({_UNITS})?", raw, re.I)
    n = sum(Decimal(num.replace(",", "")) * next((v for w, v in _UNIT.items() if unit and re.fullmatch(w + (_KU if len(w) > 3 else ""), unit, re.I)), 1)
            for num, unit in pairs)
    return str(int(n)) if n == n.to_integral_value() else str(n.normalize())


def _read(m: re.Match) -> tuple[str, str, str | None]:
    """-> (text to keep in front, tag letter, value or None if it is not a real one)."""
    g = m.groupdict()
    if g["ip"]:
        return "", "N", g["ip"] if all(int(p) < 256 for p in g["ip"].split(".")) else None
    if g["iso"]:
        y, mo, d = g["iso"].split("-")
        return "", "D", _iso(y, mo, d)
    if g["dmy"]:
        d, mo, y = g["dmy"].split(g["sep"])
        return "", "D", _iso(y, mo, d)
    if g["dmon"]:
        return "", "D", _iso(g["dmon"][-4:], _month(g["dmon"]), g["dmon"])
    if g["mdon"]:
        return "", "D", _iso(g["mdon"][-4:], _month(g["mdon"]), re.search(r"\d+", g["mdon"]).group())
    if g["money"]:
        return "", "M", _amount(g["money"])
    if g["imei"]:
        d = re.sub(r"\D", "", g["imei"])
        return g["imei_label"], "I", d if 14 <= len(d) <= 16 else None
    if g["acc"]:
        return g["acc_label"], "A", re.sub(r"\D", "", g["acc"])
    if g["phone"]:
        lead = g["phone"][:len(g["phone"]) - len(g["phone"].lstrip())]
        return lead, "P", re.sub(r"\D", "", g["phone"])[-10:]
    d = g["long"]
    if len(d) == 15:        # a handset or an account number
        handset, account = (re.search(w, m.string, re.I) for w in (r"\b(imei|handset)\b|கைபேசி", _ACCOUNT))
        if not (_luhn(d) or bool(handset) != bool(account)):
            return "", "?", None
        return "", "I" if handset or not account else "A", d
    return "", "A", d


_CLOCK = r"(\d{1,2})(?::([0-5]\d))?"
_TO = r"\s*(?:to|and|-|–)\s*"
_RANGE_12 = re.compile(rf"\b{_CLOCK}\s*(am|pm)?{_TO}{_CLOCK}\s*(am|pm)\b", re.I)
_RANGE_24 = re.compile(rf"\b(\d{{1,2}}):([0-5]\d){_TO}(\d{{1,2}}):([0-5]\d)\b")


def _hours(text: str) -> tuple[tuple[int, int] | None, str]:
    """-> (start and end hour, the text without them). Part hours widen to whole ones."""
    m = _RANGE_12.search(text)
    if m:
        a, b = int(m[1]), int(m[4])
        if not (1 <= a <= 12 and 1 <= b <= 12):
            return None, text
        end = b % 12 + 12 * (m[6].lower() == "pm")
        starts = [a % 12 + 12 * (h == "pm") for h in ([m[3].lower()] if m[3] else ["am", "pm"])]
        start = min(starts, key=lambda s: (end - s) % 24 or 24)        # "11 to 4 am" is 11 pm to 4 am
        late = m[5]
    else:
        m = _RANGE_24.search(text)
        if not m or int(m[1]) > 23 or int(m[3]) > 23:
            return None, text
        start, end, late = int(m[1]), int(m[3]), m[4]
    if late and int(late):
        end = (end + 1) % 24
    return (start, end), text[:m.start()] + " " + text[m.end():]


def _name_pattern(name: str) -> str:
    words = r"\s+".join(re.escape(w) for w in name.split())
    if not re.search(f"[{TAMIL}]", name):
        return rf"(?<!\w){words}(?:k?ku|oda|kitta)?(?!\w)"
    if name.endswith("ம்"):
        forms = f"{words}|{words[:-2]}த்த(?:{_CASE})"
    elif name.endswith("்"):
        forms = f"{words}|{words[:-1]}(?:{_CASE})"
    else:
        forms = f"{words}(?:[வய]?(?:{_CASE}))?"
    return f"(?<![{TAMIL}])(?:{forms})(?![{TAMIL}])"


def _unread(text: str, names: list[str]) -> str | None:
    if _OPEN_DATE.search(text):
        return "which_dates"
    text = re.sub(r"(?<![A-Za-z])[PAINMDH]-?\d+", " ", text)
    for message, pattern in (("which_date", _UNREAD_DATE), ("which_time", _UNREAD_TIME), ("which_number", _UNREAD_NUMBER)):
        if pattern.search(text):
            return message
    parts = {p for n in names for p in n.split() if len(p) > 3}
    return "which_name" if any(re.search(_name_pattern(p), text, re.I) for p in parts) else None


def tag(text: str, known_names: Iterable[str] = ()) -> Tagged:
    values: dict[str, str] = {}
    seen: dict[tuple[str, str], str] = {}

    def give(letter: str, value: str) -> str:
        if (letter, value) not in seen:
            t = f"{letter}{sum(k[0] == letter for k in seen) + 1}"
            seen[letter, value] = t
            values[t] = value
        return seen[letter, value]

    # Tamil digits become ordinary ones. "A1" typed by the officer (accused no. 1) must not look like a tag.
    out = re.sub(r"\b([PAINMDH])(\d+)\b", r"\1-\2", re.sub("[௦-௯]", lambda m: str(int(m[0])), text))
    hours, _ = _hours(out)
    names = sorted({n.strip() for n in known_names if n.strip()}, key=len, reverse=True)
    for name in names:
        out = re.sub(_name_pattern(name), lambda _: give("H", name), out, flags=re.I)
    unclear = []

    def swap(m: re.Match) -> str:
        lead, letter, value = _read(m)
        if letter == "?":
            unclear.append("which_kind")
        return m.group() if value is None else lead + give(letter, value)

    out = _FOUND.sub(swap, out)
    # Each amount is read once, in this order, so "not more than" is settled before "more than" is looked for.
    rest = out
    for sign, pattern in (("<>", _RANGE), ("≥", _NOT_LESS), ("≤", _NOT_MORE), ("≥", _MORE), ("≤", _LESS)):
        def note(m: re.Match) -> str:
            tags = [t for t in m.groups() if t]
            if sign == "<>" and Decimal(values[tags[0]].lstrip("≥≤")) > Decimal(values[tags[-1]].lstrip("≥≤")):
                tags.reverse()
            for t, s in zip(tags, "≥≤" if sign == "<>" else sign):
                values[t] = s + values[t].lstrip("≥≤")
            return " "
        rest = pattern.sub(note, rest)
    if any(t[0] == "M" for t in values) and _COMPARED.search(rest) or _UNIT_LEFT.search(rest):
        unclear.append("which_amount")
    return Tagged(out, values, hours, unclear[0] if unclear else _unread(_hours(out)[1], names), **wants(text))

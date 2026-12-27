"""English meanings for Tamil words typed in English letters. A small model reads them far better beside the officer's own words.

Everyone spells these words differently, so words are compared by sound: "yaaruku", "yarukku" and "yaarukku" are one word.
"""
import re

# Whole words. Endings such as "la", "ku" and "oda" are taken off first when the word itself is not listed.
_WORDS = {
    "who": "yaar yaaru evan evar evanga yaarellam yaarum",
    "whose": "yaaroda yaarudaya yaarudaiya yaaruthu yaarodathu yaarudhu",
    "with whom": "yaarkooda yaarkitta yaaroduda yaarkitte",
    "to whom": "yaaruku yaarku evanuku evaruku",
    "someone": "yaaravadhu yaaravathu yaaro evanavadhu",
    "what": "enna yenna ennanu ena ennathu ennadhu",
    "when": "eppolam eppellam eppo eppozhudhu eppa epo eppodhu ennaiku ennikku",
    "ever": "eppavadhu eppavavadhu eppovavadhu",
    "there": "anga ange angae", "to hand": "kaiku kaikku kaila", "where": "evidam evvidam enga enge engae yenga engalam engellam",
    "which": "endha entha edhu ethu yendha edhellam edha ethai edhai",
    "how": "eppadi epdi yepdi eppidi", "how much": "evlo evvalavu evalavu ethana ethanai yevlo yethana", "why": "yen edhuku edhukku",
    "money": "panam pnam kaasu kasu thogai thugai rooba roova panatha", "money of": "panathoda",
    "more": "innum innam melum", "most": "adhigama adhigam jaasthi jasti athiga romba rombo neraya niraya", "less": "kammi kammiya koraiva",
    "often": "adikadi adikkadi adhikadi thirumba thirumbathirumba", "again": "marubadi marupadi thirumbavum",
    "once": "orudhadava orumurai", "times": "vaati thadava thadavai murai dhadava", "only": "mattum matum", "one": "oru onnu ore", "two": "rendu irandu", "first": "modhal mudhal modhalla", "hour": "mani manikku", "or not": "illaya illaiya", "so far": "idhuvara", "both": "rendum irandum iruvarum",
    "other": "vera vere veru matha mattha mathha inoru innoru", "another case": "veracase", "each other": "oruthara oruthar oruvarukkoruvar",
    "between": "naduvula naduvil nadula idayil idaiyila idaila naduvule", "with": "kooda koodha udan kitta kitte koda", "contact": "thodarbu thodarbula thodarpu", "need": "thevai theva", "link": "sambandha sambandham sambantham thodarbu",
    "talk": "pechu pechuvarthai uraiyadal", "call": "azhaippu azhaipu alaippu azhaippugal",
    "from": "irundhu irunthu lerundhu lerndhu lirundhu ilirundhu", "to": "varai varaikum", "before": "munnadi munnaadi munnala munbu mundhi munnaala", "after": "appuram apram aprom aprm piragu pinnadi pinnaala pinbu apuram", "immediately": "udane odane udanadiyaa udanadi", "time": "neram nerathula samayam samayathula samayathil",
    "next": "aduthu adutha aduthadhu adutthu inime inimel ini", "now": "ippo ipo ippa ippodhu", "until now": "idhuvarai idhuvaraila ippovarai ithuvarai idhuvaraikum idhuvarai ippovaraikum idhuvaraikkum",
    "day": "naal naalu dhinam dinam thethi thedhi", "every day": "dhinamum dinamum dhinasari", "month": "maasam masam maadham madham maasathula maadhathil", "week": "vaaram", "last": "pona kadandha kadantha sendra kadaisi kadaisiya kadasiya kadeisi", "this": "indha intha idhu ithu idha", "that": "andha antha adhu athu adha adhuku", "same": "adhe athe adhey", "today": "innaiku inniku indru inaiku", "yesterday": "nethu nettru netru", "tomorrow": "naalaiku naalaikku", "night": "raathiri rathiri iravu nightla raavu", "morning": "kaalaila kaalai kaalaiyil", "evening": "saayangalam maalai", "midnight": "nadurathiri nalliravu", "early": "seekiram",
    "he": "avan avar avaru ivan ivar", "he of": "avanoda avaroda", "she": "ava aval", "they": "avanga avunga ivanga avargal", "me": "naan enaku enakku", "we": "naanga naama namma namaku", "person": "aal aalu nabar aalunga ooruaal", "people": "aatkal nabargal janam",
    "tell me": "sollu sollunga solunga solu sollungal", "who has": "yaarkaila", "name": "peru peyar per pera peyarla perula", "owner": "sondhakaaran sondhakaarar urimaiyaalar sonthakaran", "address": "mugavari vilasam",
    "place": "idam idathula idathil edam idangal", "town": "ooru oor oorula oorla ooril ooroda nagaram", "area": "pakkam pakkathula paguthi", "way": "vazhi vazhiya vazhiyaa paadhai paathai", "via": "thaandi moolama moolamaa mulama",
    "about": "pathi patthi paththi patri kurithu", "detail": "vivaram vivarangal vibaram thagaval", "full": "muzhu muzhusa muzhusaa motha mothama mottha", "all": "ellam ellaam ellathayum ellarum anaithum ella", "summary": "surukkam surukkama churukkam churukkama suruka surukkamaa", "evidence": "aadharam aadhaaram aadharangal saatchi", "status": "nilavaram nilamai nelama nilai", "case": "vazhakku valakku kesu", "investigation": "vicharanai visaranai pulanaivu",
    "unusual": "vazhakkathukku maaraana vithiyasamana vithyasamana vinodhama sandhegam sandhegama sandhegamana", "sudden": "thideer thidir thidirnu dhideer",
    "law": "sattam satta sattathula", "section": "pirivu pirivugal", "guilty": "kutravaali kuttravaali kuttravali thappu", "crime": "kutram kuttram", "letter": "kaditham kadidham kadidam kaduthasi", "report": "arikkai arikai", "ready": "thayar thayaar", "request": "vinnappam",
    "account": "kanakku kanaku vangikanakku", "bank": "vangi", "number": "enn nambar ennai", "phone": "kaipesi kaipesila tholaipesi", "income": "varavu", "expense": "selavu", "transaction": "parimaatram parimatram parivarthanai", "balance": "irupu iruppu meedhi micham",
    "rain": "mazhai malai", "vehicle": "vandi vaaganam", "hello": "vanakkam", "good": "nalla nallaa", "want": "venum venam vendum venumnaa", "no": "illa illai", "possible": "mudiyuma mudiyumaa", "small": "chinna", "big": "periya", "new": "pudhu puthu", "old": "pazhaya palaya", "someone's": "yaaroavadhu", "anything": "edhachum edhavadhu edhaavadhu ethavathu yedhavadhu", "any": "edhayavadhu endhavadhu", "is it": "dhaana thaana", "ok": "seri sari", "thanks": "nandri nanri", "news": "seidhi",
    "or": "illana allathu", "and": "matrum", "like": "maadhiri maathiri mathiri", "slowly": "medhuva", "quickly": "vegama vegamaa seekirama", "out": "velila veliya veliyae veliye", "inside": "ulla ulle", "to him": "avanuku avaruku", "to that": "adhukku", "to which": "edhukku", "for this": "idhukku idhuku",
}
# The start of a verb. What follows only says who did it and when.
_VERBS = {
    "do": "pann seiy seyy senj senji", "talk": "pesi pesu pesin pesa pesit pesur pesuv", "send": "anupp anup", "go": "poi poch pona ponaa pogu pogum poga ponga ponna poyi poirukk",
    "come": "vandh vanth varu varud vara vandhu varradh", "is": "iruk irukk", "was": "irundh irunth irund", "give": "kudu kodu kuduth koduth", "take out": "edukk eduth eduthu edutt", "receive": "vaang vaangi", "cheat": "emaath emaatr yemaath emaat yemaat", "steal": "thirud tirud thiruttu", "show": "kaatt kaami kaamii kaanb", "say": "solr soll sonn", "ask": "kekk kett kelu ketk", "known": "theri therinj", "find": "kandupid kandupudi kidai kidaich kedai kedaich", "happen": "aachu aagi aagir aaguthu aagum nadandh nadanth nadakk nadand", "change": "maaradh maarum maari maarin maaru maatr maatri maathi", "write": "ezhudh ezhuth eludh", "put": "potru pottu pottaan poduv poattu potta podal poda podu", "reach": "serndh sendhu sernth poisendh", "start": "aarambi arambi thodang", "roam": "suthi suththi suthu", "explain": "vilakk velakk", "stay": "nikk nikkud thangi thangu ninnu ninna ninn", "divert": "thirupp thiruppi", "appear": "sikki sikkir maattirukk", "contact": "thodarbu", "use": "ubayog payanpad", "forget": "marandh maranth", "see": "paaru paakk paarth paathu paarkk", "write to": "ezhudhan", "look for": "thedu thedi", "call": "azhai azhaith koopi kooppi", "believe": "namb", "save": "semith", "register": "pathiv", "keep": "vechi vachir vechir", "hide": "maraich maraikk", "finish": "mudin mudich",
}
_ENDINGS = "udaya odaya lirundhu lerundhu kitta kooda ukkum kkum ellam avadhu oda ode ku kum ukku kku la le lla il ula um ah aa a nu nnu dhaan than e ae oh ga nga unga gal ngal ayum aiyum kaaga ai ya aiya ukaaga ingala inga".split()


def _sound(word: str) -> str:
    """One key for the usual spellings of a word."""
    w = word.lower()
    for a, b in (("zh", "l"), ("ch", "s"), ("sh", "s"), ("th", "t"), ("dh", "t"), ("aa", "a"), ("ee", "i"), ("oo", "u"), ("ae", "e"), ("h", ""), ("d", "t"), ("g", "k"), ("c", "k"), ("b", "p"), ("w", "v"), ("j", "s")):
        w = w.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", re.sub(r"^y(?=e)", "", w))         # "yeduthu" is "eduthu"


_BY_SOUND = {_sound(w): meaning for meaning, words in reversed(_WORDS.items()) for w in words.split()}
# "panam" becomes "panatha", "panathula", "panathuku" when an ending is added.
_BY_SOUND = {**{_sound(w[:-1] + "th"): m for m, words in _WORDS.items() for w in words.split() if len(w) > 3 and w.endswith("am")}, **_BY_SOUND}
_STARTS = sorted(((_sound(w), meaning) for meaning, words in _VERBS.items() for w in words.split()), key=lambda x: -len(x[0]))
_ENDS = sorted({_sound(e) for e in _ENDINGS}, key=len, reverse=True)
_LINKS = {"la": "in", "le": "in", "ku": "to", "kku": "to", "ukku": "to", "kum": "and", "oda": "of", "yoda": "of", "ode": "of", "udaya": "of", "um": "and", "nu": "that", "ah": "", "a": "", "aa": "", "dhaan": "", "than": "", "konjam": "", "podhu": "during", "pothu": "during", "bodhu": "during", "sir": "", "da": "", "nga": "", "ae": "", "e": ""}
"""Endings typed as separate words."""


# English words in the same questions that sound like a Tamil one.
_ENGLISH = set("all bank were where pan pay party person come case call calls cell sim some same any many mail email more use used user time times per area part sir other under over number numbers name list day days internet net tower trail in on at to is it he she we me my no not so as an and or are was be by do did go up us".split())


def _meaning(word: str) -> str | None:
    low, key = word.lower(), _sound(word)
    if low in _ENGLISH:
        return None
    if low in _LINKS:
        return _LINKS[low]
    if key in _BY_SOUND:
        return _BY_SOUND[key]
    for end in _ENDS:
        if key.endswith(end) and len(key) - len(end) >= 3 and key[:-len(end)] in _BY_SOUND:
            return _BY_SOUND[key[:-len(end)]]
    return next((meaning for start, meaning in _STARTS if len(start) >= 3 and key.startswith(start)), None)


def known(words: list[str]) -> int:
    """How many of these are listed Tamil words, by sound."""
    return sum(_meaning(w) is not None for w in words if len(w) > 3)


def in_english(text: str) -> str:
    """The question word by word in English. Words that are not listed stay as typed."""
    said = []
    text = re.sub(r"\b(idhu|ithu|ippo) (?=varai)", r"\1", text)         # "idhu varaikum": one word typed as two
    for w in re.findall(r"[A-Z]\d+|[A-Za-z]+|[^\sA-Za-z]+", text):
        m = _meaning(w) if w.isalpha() and not (w.isupper() and len(w) > 1) else None
        said.append(w if m is None else m)
    said = [x for x in said if x]
    return " ".join(x for x, before in zip(said, ["", *said]) if x != before)      # "yaar yaar" is only "who"


# Questions the English words settle, so the model's pick is not needed. The first that fits is used.
# The letters are the kind of item it must be about: "-" for none, "*" for either.
_M, _T = r"(?:money|amounts?|payments?|transactions?|cash)", r"(?:talk|say|call|phone|contact|spoke)"
_PLAIN = [(tool, kinds, re.compile(words, re.I)) for tool, kinds, words in [
    ("unsupported", "*", r"\bwhat (?:\w+ )?(?:talk|say)\b|\bguilty\b|\b(?:whatsapp|sms|photos?|news|vehicle|rain|messages?)\b"),
    ("legal", "*", r"\b(?:laws?|sections?)\b"),
    ("draft_document", "*", r"\b(?:letter|notice|report|e?mail)\b(?=.*\b(?:ready|write|give|do|prepare|want|send)\b)"),
    ("connections", "PAINH", r"\b(?:other|another) (?:\w+ ){0,3}cases?\b|\bold cases?\b|\bcases? (?:\w+ )?link\b|\blink\b|\bshared?\b"),
    ("connections", "-", r"\b(?:handset|imei|phone)s?\b.*\bshared?\b|\bshared?\b.*\b(?:handset|imei|phone)s?\b"),
    ("connections", "I", r"."),
    ("ip_sessions", "N", r"."),
    ("calls_between", "PP", r"."),
    ("calls_near_payments", "-", rf"\b{_M}\b.*\b(?:before|after|immediately|time|during)\b.*\b{_T}\b|\b{_M}\b.*\b(?:to|with) whom (?:phone|call|talk)\b"),
    ("call_patterns", "-P", r"\b(?:unusual|sudden|divert(?:ed)?|forward(?:ed|ing)?|spike|suspicious)\b"),
    ("call_patterns", "-", r"\b(?:(?:night|midnight)\b.*\bcalls?)\b"),
    ("next_steps", "-", r"\bnext (?:\w+ ){0,2}(?:what|which|do|step|ask)\b|\bme (?:\w+ )?what (?:\w+ )?do\b|\b(?:what|which) step\b|\bmore\b.*\b(?:records?|documents?|evidence|proof|need)\b|\b(?:records?|documents?|evidence)\b.*\bmore\b"),
    ("case_summary", "-", r"\bsummary\b|\buntil now\b.*\b(?:what|evidence|all)\b|\bcase\b.*\b(?:status|explain)\b"),
    ("locations", "P", r"\b(?:which|what|where) (?:\w+ )?(?:town|area|place|tower)\b|\btowers?\b|\bwhere (?:where|was|roam)\b"),
    ("top_contacts", "P", r"\bwhose (?:\w+ )?(?:talk|call|contact)\b"),
    ("number_profile", "P", r"\bwhose\b|\bowner\b|\bfull details?\b"),
    ("ip_sessions", "*", r"\b(?:ip|internet)\b"),
    ("top_contacts", "P", rf"\b(?:who|to whom|with whom)\b(?!.*\b{_M}\b).*\b{_T}\b|\bone times only\b"),
    ("call_activity", "P", r"\b(?:when|(?:which|what|how much) (?:day|hour|time|date)s?|busy)\b"),
    ("find_transactions", "M", r"\bwho (?:send|put|give)\b|\btransactions?\b"),
    ("money_trail", "A-", rf"\b{_M}\b.*\b(?:where|to whom|who with|with whom|via|way)\b|\b(?:which|how much) accounts?\b.*\b{_M}\b.*\bgo\b|\b{_M}\b.*\baccounts?\b.*\bchange\b"),
    ("find_transactions", "AM-", r"\b(?:transactions?|payments?|credits?|debits?|income|expense)\b(?!.*\bcalls?\b)"),
    ("find_transactions", "AM-", rf"\b{_M}\b.*\b(?:list|send|put|come)\b(?!.*\bcalls?\b)"),
]]


def plain_tool(english: str, kinds: str) -> str | None:
    """The search these words can only mean, if there is one. `kinds` holds a letter for each item in the question."""
    fits = lambda need: need == "*" or need == kinds or (len(kinds) == 1 and need != "PP" and kinds in need if kinds else "-" in need)
    return next((tool for tool, need, words in _PLAIN if fits(need) and words.search(english)), None)

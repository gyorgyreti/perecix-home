"""Hungarian word forms for the names the assistant hears ("a nappali lámpát", "a konyhában", "konyhai").

Only for recognising: the forms a name may take in a command are made from the name as the user wrote it. The
last word takes the ending (a name is a noun phrase: "Nappali lámpa" -> "Nappali lámpát"). Where the rule cannot
know (an abbreviation, a number, a foreign word), several forms are made: hearing one that nobody says costs
nothing, missing one that people say does. The answers do not inflect names (they say "Nappali lámpa: kikapcsolva").

The rules: vowel harmony from the word's vowels (back / front / front rounded), a final a/e lengthened (lámpa ->
lámpát, tévé -> tévét), a linking vowel before -t after most consonants (aljzat -> aljzatot), and a short list of
words that do not follow them (ház -> házat, pince -> pincében).
"""

import re

BACK, FRONT, ROUNDED = "back", "front", "rounded"
BACK_VOWELS, FRONT_VOWELS, ROUNDED_VOWELS = set("aáoóuú"), set("eéií"), set("öőüű")
VOWELS = BACK_VOWELS | FRONT_VOWELS | ROUNDED_VOWELS
# After these the accusative -t comes straight (kapcsolót, redőnyt, ventilátort); after the others with a vowel.
STRAIGHT_T = ("ly", "ny", "sz", "zs", "j", "l", "n", "r", "s", "z")

# Words whose forms the rules miss: {word: {case: [forms]}} (the rules' forms are added unless "only").
EXCEPTIONS = {
    "ház": {"t": ["házat"]},
    "fal": {"t": ["falat"]},
    "kert": {"t": ["kertet"]},
    "híd": {"t": ["hidat"], "ban": ["hídban", "hídon"]},
    "kút": {"t": ["kutat"]},
    "út": {"t": ["utat"], "ban": ["úton"]},
    "nyár": {"t": ["nyarat"]},
    "tér": {"t": ["teret"]},
    "tó": {"t": ["tavat"], "ban": ["tóban"]},
    "ló": {"t": ["lovat"]},
    "kávé": {"ban": ["kávéban"]},
    "tető": {"t": ["tetőt"], "ban": ["tetőn"]},
    "pince": {"ban": ["pincében"]},
    "terasz": {"ban": ["teraszon"]},
    "erkély": {"ban": ["erkélyen"]},
    "emelet": {"ban": ["emeleten"]},
    "padlás": {"ban": ["padláson"]},
    "udvar": {"ban": ["udvaron"]},
    "folyosó": {"ban": ["folyosón"]},
    "lépcsőház": {"ban": ["lépcsőházban"], "t": ["lépcsőházat"]},
    "előszoba": {"ban": ["előszobában"]},
    "kint": {"ban": ["kint", "kinn", "odakint", "odakinn"]},
}

# How each digit is said decides its ending: 1 egy -> 1-et, 2 kettő -> 2-t, 3 három -> 3-at, 5 öt -> 5-öt, 6 hat -> 6-ot.
DIGIT_T = {"0": ["-t", "-át"], "1": ["-et"], "2": ["-t", "-őt"], "3": ["-at"], "4": ["-et"], "5": ["-öt"],
           "6": ["-ot"], "7": ["-et"], "8": ["-at"], "9": ["-et"]}
DIGIT_BAN = {"0": ["-ban"], "1": ["-ben"], "2": ["-ben"], "3": ["-ban"], "4": ["-ben"], "5": ["-ben"],
             "6": ["-ban"], "7": ["-ben"], "8": ["-ban"], "9": ["-ben"]}


def _exception(word, case):
    """The exception list's forms for the word, a compound's last member too (szökőkút -> szökőkutat)."""
    lower = word.lower()
    if lower in EXCEPTIONS:
        return list(EXCEPTIONS[lower].get(case, []))
    for key in sorted(EXCEPTIONS, key=len, reverse=True):
        if len(key) >= 3 and lower.endswith(key) and case in EXCEPTIONS[key]:
            return [word[:len(word) - len(key)] + form for form in EXCEPTIONS[key][case]]
    return []


def harmony(word):
    """back / front / rounded: which set of endings the word takes."""
    vowels = [char for char in word.lower() if char in VOWELS]
    if not vowels:
        return None
    last = vowels[-1]
    if last in ROUNDED_VOWELS:
        return ROUNDED
    if last in BACK_VOWELS:
        return BACK
    # The last vowel is e, é, i or í: a back vowel before it makes the word back only when the word is not a
    # compound ending in a front member; the best guess without a dictionary: i/í after back vowels is back
    # (nappali -> nappaliban), a final é after back vowels too (kávé -> kávéban), anything else front (mosógép).
    earlier = vowels[:-1]
    if last in "ií" and earlier and earlier[-1] in BACK_VOWELS:
        return BACK
    if last == "é" and word.lower().endswith("é") and earlier and earlier[-1] in BACK_VOWELS and len(vowels) == 2:
        return BACK
    if last in "ií" and earlier and earlier[-1] in ROUNDED_VOWELS:
        return ROUNDED
    return FRONT


def _plain(word):
    """Whether the word is an ordinary Hungarian-looking word (letters only, not an abbreviation)."""
    return bool(re.fullmatch(r"[a-záéíóöőúüű]+", word.lower())) and not (word.isupper() and len(word) > 1)


def _lengthened(word):
    """lámpa -> lámpá, tévé stays, pince -> pincé: the stem before an ending."""
    if word[-1] == "a":
        return word[:-1] + "á"
    if word[-1] == "e":
        return word[:-1] + "é"
    return word


def accusative(word):
    """The word's accusative forms (lámpát, aljzatot, kertet, redőnyt, PC-t, Lámpa 2-t)."""
    lower = word.lower()
    if re.fullmatch(r"\d+", word):
        return [word + ending for ending in DIGIT_T[word[-1]]] + [word + "-t"]
    if not _plain(word):  # an abbreviation or a foreign spelling: every likely ending, with and without a hyphen
        endings = ["t", "et", "ot", "öt", "at"]
        return sorted({word + ending for ending in endings} | {word + "-" + ending for ending in endings})
    kind = harmony(word)
    if kind is None:
        return [word + "t", word + "-t"]
    found = _exception(word, "t")
    if lower[-1] in VOWELS or lower.endswith("y") and lower[-2:-1] not in ("l", "n", "g", "t"):
        found.append(_lengthened(word) + "t")
    elif lower.endswith(STRAIGHT_T):
        found.append(word + "t")
    else:
        found.append(word + {BACK: "ot", FRONT: "et", ROUNDED: "öt"}[kind])
    return list(dict.fromkeys(_keep_case(word, form) for form in found))


def inessive(word):
    """In a place: -ban/-ben, and -on/-en/-ön/-n too (some places take that: teraszon, erkélyen, emeleten)."""
    lower = word.lower()
    if re.fullmatch(r"\d+", word):
        return [word + ending for ending in DIGIT_BAN[word[-1]]]
    if not _plain(word):
        return sorted({word + ending for ending in ("ban", "ben", "-ban", "-ben", "on", "en", "-on", "-en")})
    kind = harmony(word) or FRONT
    found = _exception(word, "ban")
    stem = _lengthened(word)
    found.append(stem + ("ban" if kind == BACK else "ben"))
    if lower[-1] in VOWELS:
        found.append(stem + "n")
    else:
        found.append(word + {BACK: "on", FRONT: "en", ROUNDED: "ön"}[kind])
    return list(dict.fromkeys(_keep_case(word, form) for form in found))


def adjective(word):
    """The place as an adjective: konyha -> konyhai, kert -> kerti, nappali stays, fürdőszoba -> fürdőszobai."""
    lower = word.lower()
    if lower.endswith("i"):
        return [word]
    if lower == "kint":
        return ["kinti", "külső"]
    return [word + "i"]


def _keep_case(word, form):
    return form if not word[:1].isupper() else form[:1].upper() + form[1:]


def phrase_forms(name, case):
    """A name's forms in a case ("Nappali lámpa", "t") -> ["Nappali lámpát"]; the last word takes the ending."""
    words = name.split()
    if not words:
        return []
    head, last = " ".join(words[:-1]), words[-1]
    endings = {"t": accusative, "ban": inessive, "i": adjective}[case](last)
    return [(head + " " + form).strip() for form in endings]


def with_article(forms):
    """Each form with the article it may come with in a sentence: lámpát, a lámpát; ablakot, az ablakot."""
    result = []
    for form in forms:
        result.append(form)
        first = form[:1].lower()
        result.append(("az " if first in VOWELS or first.isdigit() and first in "15" else "a ") + form)
    return result

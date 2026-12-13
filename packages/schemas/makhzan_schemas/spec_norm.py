"""Spec normalisation: one spelling for every quantity, in the index and in the query.

Shops write the same value many ways: "100uF", "100 µF", "100 uF"; "10KΩ", "10k ohm",
"10000 Ohm"; "1/4W" and "0.25W"; "2.2Ah" and "2200mAh". Meilisearch matches words,
so each spelling only finds itself. This module rewrites each quantity it reads
into **canonical words**, by fixed rules, so a query and a title that state the
same value share them. It never uses a list of product words.

**A quantity is two words: its number and its unit.** The number carries a metric
prefix: the largest one that keeps it an integer (SPICE's letters: `g`, `meg`,
`k`, none, `m`, `u`, `n`, `p`). The unit is its name. So 10KΩ, 10 kohm and 10000 Ω
are `10k ohm`; 100µF and 100 uF are `100u farad`; 14.8V is `14800m volt`; 1/4W and
0.25W are `250m watt`; 2.2Ah and 2200mAh are `2200m ah`. Lengths are the one
exception, in millimetres without a prefix: 80cm and 0.8m are `800 mm`.
There is never a dot in a word, because Meilisearch splits words at one.

**The normaliser never invents a unit.** A bare "10K" is a number with a prefix,
so it stays `10k`: no ohm is added, and a "4K monitor" stays `4k`. Only a code that
states its unit by convention gets one: a resistor's RKM code (IEC 60062: 4K7, 2R2,
1M5 are 4.7 kΩ, 2.2 Ω, 1.5 MΩ, so `4700 ohm`) and a voltage written the same way
(3V3 is `3300m volt`).

Besides units, a few notations are written one way: AWG either side of the number
(`22 awg`), metric threads (M8x20 is `m8` and `20 mm`), motor KV (`1000kv`, one
word with its number as written: KV is rpm per volt, not kilovolts, and takes no prefix), sizes (16×2 is `16x2`,
10x4.5 is `10x4p5`), and battery chemistries by their standard designations, a
closed set (Lithium Polymer and Li-Po are `lipo`; `liion`, `lifepo4`, `nimh`).

**Two rules depend on context:**

* a battery's series cell count and its nominal voltage imply each other (14.8 V
  LiPo is `4s`, and a 4S LiPo is `14800m volt`), only when the text states a
  chemistry **and** a capacity: a "4S BMS" or a charger states no capacity;
* a propeller's size and its four-digit code imply each other (10x4.5 is `1045`,
  and "Propeller 1045" is `10x4p5`), only when the text says prop or propeller.

`augment(text)` keeps the text and appends the canonical words of every quantity
spelled otherwise (for the index: appended, so no original word moves);
`normalize_query(q)` replaces each quantity by its canonical words (for the query).
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from makhzan_schemas.values import GLUED_ONLY, UNITS

#: Each dimension's unit word, and the factor from `values.UNITS`' base unit to the
#: SI unit the prefixes apply to (`values` counts charge in mAh, length in mm and
#: volume in ml).
_UNIT_WORD: dict[str, tuple[str, Decimal]] = {
    "resistance": ("ohm", Decimal(1)),
    "capacitance": ("farad", Decimal(1)),
    "inductance": ("henry", Decimal(1)),
    "volt": ("volt", Decimal(1)),
    "amp": ("amp", Decimal(1)),
    "watt": ("watt", Decimal(1)),
    "charge": ("ah", Decimal("0.001")),
    "frequency": ("hertz", Decimal(1)),
    "length": ("mm", Decimal(1)),
    "mass": ("gram", Decimal(1)),
    "volume": ("litre", Decimal("0.001")),
    "speed": ("rpm", Decimal(1)),
}

#: SPICE's prefix letters, largest first. "meg", not "m": Meilisearch lower-cases
#: everything, and mega and milli must not meet.
_PREFIXES = [
    ("g", Decimal(10) ** 9),
    ("meg", Decimal(10) ** 6),
    ("k", Decimal(1000)),
    ("", Decimal(1)),
    ("m", Decimal("1e-3")),
    ("u", Decimal("1e-6")),
    ("n", Decimal("1e-9")),
    ("p", Decimal("1e-12")),
]

#: Spellings read here on top of `values.UNITS` (which the grouping uses, and which
#: these must not change).
_EXTRA: dict[str, tuple[str, Decimal]] = {
    "mw": ("watt", Decimal("0.001")),
    "uh": ("inductance", Decimal("1e-6")),
    "µh": ("inductance", Decimal("1e-6")),
    "μh": ("inductance", Decimal("1e-6")),
    "nh": ("inductance", Decimal("1e-9")),
    "mh": ("inductance", Decimal("1e-3")),
    "k ohm": ("resistance", Decimal(1000)),
    "k ohms": ("resistance", Decimal(1000)),
    "kohms": ("resistance", Decimal(1000)),
    "megohm": ("resistance", Decimal(10) ** 6),
    "megohms": ("resistance", Decimal(10) ** 6),
}
#: Read and canonicalised: every spelling of a dimension above. Not inches (a 1/2"
#: drive, a 10" propeller and a 0.96" display are nominal sizes), not horsepower, not
#: "kv" (on a motor it is rpm per volt: kept as written, `_KV`), not a bare "k":
#: that is a prefix without a unit (`_PREFIX_ONLY`), and not a bare "g". The grouping
#: reads "500g" as grams (`values.UNITS`), but in a title a G after a number is far
#: more often something else: "4G" (a network, or 4 GB of video memory), "2.5G LAN",
#: a model number's "-20G". Grams spelled out ("gram", "grams", "gm", "gr") and
#: kilograms ("kg") are still read.
_TABLE = {
    spelling: unit
    for spelling, unit in {**UNITS, **_EXTRA}.items()
    if unit[0] in _UNIT_WORD and spelling not in {"inch", "inches", '"', "kv", "k", "g", "hp"}
}

_D = r"\d+(?:[.,]\d+)?"
_SPELLED = "|".join(
    re.escape(u) for u in sorted(_TABLE, key=len, reverse=True) if u not in GLUED_ONLY
)
_GLUED = "|".join(re.escape(u) for u in sorted(GLUED_ONLY & _TABLE.keys(), key=len, reverse=True))
#: Not glued to a letter, a digit or a decimal point before it ("MG996R" is not 996 Ω,
#: "AMS1117" not 1117 of anything); after a comma only when no digit precedes the comma
#: ("5.0mA,10V" holds 10 V; in "1,5V" the "5" is a decimal).
_LEFT = r"(?<![a-z0-9.µμ/])(?<!\d,)"
_RIGHT = r"(?![a-z0-9µμω])"

_VALUE = re.compile(
    rf"{_LEFT}(?:(\d)/(\d{{1,2}})|({_D}))(?:\s*-?\s*({_SPELLED})|({_GLUED})){_RIGHT}",
    re.IGNORECASE,
)
#: An envelope ("9-42V", "3.3V~3.3V"). Only the ends written with a unit are values,
#: as Meilisearch reads them: "5-12V" is "5" and "12v". "1/4W" is a fraction, not one.
_RANGE = re.compile(
    rf"{_LEFT}(?!\d/\d{{1,2}}(?!\d))({_D})\s*-?\s*({_SPELLED}|{_GLUED})?"
    rf"\s*(?:-|~|–|…|\.{{2,3}}|/|to)\s*({_D})\s*-?\s*({_SPELLED}|{_GLUED}){_RIGHT}",
    re.IGNORECASE,
)
#: A number with a prefix and no unit ("10K", "4.7k"): a number, kept as one.
_PREFIX_ONLY = re.compile(rf"{_LEFT}({_D})k{_RIGHT}", re.IGNORECASE)
#: RKM code (IEC 60062): the letter is the decimal point and states the unit. R, K, M
#: for resistance ("4K7", "2R2", "1M5"), V for voltage ("3V3").
_RKM = re.compile(r"(?<![a-z0-9.])(\d{1,3})([rkmv])(\d{1,2})(?![a-z0-9])", re.IGNORECASE)
_KV = re.compile(rf"{_LEFT}({_D})\s*-?\s*kv{_RIGHT}", re.IGNORECASE)
_AWG = re.compile(
    r"(?<![a-z0-9])(?:(\d{1,2})\s*-?\s*awg|awg\s*-?\s*(\d{1,2}))(?![a-z0-9])", re.IGNORECASE
)
_THREAD = re.compile(
    r"(?<![a-z0-9])m(\d{1,2}(?:\.\d)?)(?:\s*[x×*]\s*(\d{1,3}(?:\.\d+)?))?(?:\s*mm)?(?![a-z0-9.])",
    re.IGNORECASE,
)
_SIZE = re.compile(
    rf"(?<![a-z0-9.])({_D})\s*[x×*]\s*({_D})(?:\s*[x×*]\s*({_D}))?"
    rf"(?:\s*(?:mm|cm|inch|in|\"|″))?(?![a-z0-9]|[.,]\d)",
    re.IGNORECASE,
)
_CELLS = re.compile(r"(?<![a-z0-9.])(\d{1,2})\s*s(?:\d*p)?(?![a-z0-9])", re.IGNORECASE)
_PROPELLER = re.compile(r"(?<![a-z])prop(?:eller)?s?(?![a-z])", re.IGNORECASE)
_PROP_CODE = re.compile(r"(?<![a-z0-9.])(\d{4})(?![0-9]|[.,]\d)")

#: Battery chemistries by their standard designations, and each one's nominal cell
#: voltage. A closed set fixed by chemistry, not a product vocabulary.
_CHEMISTRIES: list[tuple[re.Pattern[str], str, Decimal]] = [
    (
        re.compile(
            r"(?<![a-z0-9])(?:li[\s-]?po(?:ly(?:mer)?)?|lithium[\s-]+polymer)(?![a-z0-9])",
            re.IGNORECASE,
        ),
        "lipo",
        Decimal("3.7"),
    ),
    (
        re.compile(
            r"(?<![a-z0-9])(?:li[\s-]?fe[\s-]?po4?|lithium[\s-]+iron[\s-]+phosphate)(?![a-z0-9])",
            re.IGNORECASE,
        ),
        "lifepo4",
        Decimal("3.2"),
    ),
    (
        re.compile(r"(?<![a-z0-9])(?:li[\s-]?ion|lithium[\s-]+ion)(?![a-z0-9])", re.IGNORECASE),
        "liion",
        Decimal("3.7"),
    ),
    (
        re.compile(
            r"(?<![a-z0-9])(?:ni[\s-]?mh|nickel[\s-]+metal[\s-]+hydride)(?![a-z0-9])",
            re.IGNORECASE,
        ),
        "nimh",
        Decimal("1.2"),
    ),
]
#: How far a stated voltage may be from n cells' nominal voltage and still be n cells.
_CELL_TOLERANCE = Decimal("0.1")
_MAX_CELLS = 14

Span = tuple[int, int, list[str]]


def _dec(text: str) -> Decimal:
    """A number as shops write it: "1,5" is 1.5, "1,000" is a thousand."""
    if "," in text:
        whole, _, frac = text.partition(",")
        text = whole + frac if len(frac) == 3 else f"{whole}.{frac}"
    return Decimal(text)


def _plain(value: Decimal) -> str:
    """A number without a dot (Meilisearch splits words at one): 4.5 is "4p5"."""
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", "p")


def number(value: Decimal) -> str | None:
    """A number with the largest prefix that keeps it an integer: 14.8 is "14800m",
    10000 is "10k", 4700 is "4700", 0.0001 is "100u"."""
    if value <= 0:
        return None
    for letter, multiplier in _PREFIXES:
        mantissa = value / multiplier
        if mantissa >= 1 and mantissa == mantissa.to_integral_value():
            return f"{int(mantissa)}{letter}"
    letter, multiplier = _PREFIXES[-1]
    return f"{int((value / multiplier).to_integral_value())}{letter}"


def quantity(dimension: str, magnitude: Decimal) -> list[str]:
    """The canonical words of a magnitude in `values.UNITS`' base unit of a dimension."""
    unit, factor = _UNIT_WORD[dimension]
    if dimension == "length":
        # In millimetres, without a prefix: the trade states lengths in mm, and a "5m"
        # (milli) would be the word a "5M" cable already holds.
        return [_plain(magnitude), "mm"] if magnitude > 0 else []
    num = number(magnitude * factor)
    return [num, unit] if num else []


def _free(taken: list[tuple[int, int]], start: int, end: int) -> bool:
    return all(end <= s or start >= e for s, e in taken)


def _unit_spans(text: str) -> list[Span]:
    spans: list[Span] = []
    taken: list[tuple[int, int]] = []

    def add(match: re.Match[str], words: list[str]) -> None:
        if words:
            spans.append((match.start(), match.end(), words))
            taken.append(match.span())

    for m in _SIZE.finditer(text):
        add(m, ["x".join(_plain(_dec(g)) for g in m.groups() if g)])
    for m in _RANGE.finditer(text):
        if not _free(taken, *m.span()):
            continue
        lo, first, hi, unit = m.groups()
        if unit.lower() not in _TABLE:
            continue
        dimension, multiplier = _TABLE[unit.lower()]
        words = quantity(dimension, _dec(hi) * multiplier)
        if first:
            if first.lower() not in _TABLE or _TABLE[first.lower()][0] != dimension:
                continue  # "30V-5A": two values, read one by one below
            words = quantity(dimension, _dec(lo) * _TABLE[first.lower()][1]) + words
        add(m, words)
    for m in _KV.finditer(text):
        if _free(taken, *m.span()):
            add(m, [f"{_plain(_dec(m.group(1)))}kv"])
    for m in _RKM.finditer(text):
        if _free(taken, *m.span()):
            whole, letter, frac = m.groups()
            letter = letter.lower()
            value = _dec(f"{whole}.{frac}")
            if letter == "v":
                add(m, quantity("volt", value))
            else:
                add(m, quantity("resistance", value * {"r": 1, "k": 1000, "m": 10**6}[letter]))
    for m in _VALUE.finditer(text):
        if not _free(taken, *m.span()):
            continue
        num, den, plain, spelled, glued = m.groups()
        dimension, multiplier = _TABLE[(spelled or glued).lower()]
        if num:
            # Proper fractions of a unit ("1/4W", "1/2W"); a denominator of 0 is not one.
            if int(den) == 0 or int(num) >= int(den):
                continue
            value = Decimal(num) / Decimal(den)
        else:
            value = _dec(plain)
        add(m, quantity(dimension, value * multiplier))
    for m in _PREFIX_ONLY.finditer(text):
        if _free(taken, *m.span()):
            num = number(_dec(m.group(1)) * 1000)
            if num:
                add(m, [num])
    for m in _AWG.finditer(text):
        if _free(taken, *m.span()):
            add(m, [str(int(m.group(1) or m.group(2))), "awg"])
    for m in _THREAD.finditer(text):
        if _free(taken, *m.span()):
            words = [f"m{_plain(_dec(m.group(1)))}"]
            if m.group(2) and _dec(m.group(2)) >= 3:  # a length, not a pitch (M8x1.25)
                words += quantity("length", _dec(m.group(2)))
            add(m, words)
    return spans


def _chemistries(text: str) -> list[tuple[int, int, str, Decimal]]:
    found: list[tuple[int, int, str, Decimal]] = []
    for pattern, name, nominal in _CHEMISTRIES:
        for m in pattern.finditer(text):
            if _free([(s, e) for s, e, _, _ in found], *m.span()):
                found.append((m.start(), m.end(), name, nominal))
    return found


def _prop_code(diameter: Decimal, pitch: Decimal) -> str | None:
    """A propeller's four-digit code: 10 x 4.5 inch is "1045", 8 x 4.5 is "8045",
    9.4 x 5 is "9450"."""
    if not (2 <= diameter <= 30 and 1 <= pitch < 10):
        return None
    p = int(pitch * 10)
    if pitch * 10 != p:
        return None
    if diameter >= 10:
        return f"{int(diameter)}{p:02d}" if diameter == diameter.to_integral_value() else None
    d = diameter * 10
    return f"{int(d)}{p:02d}" if d == d.to_integral_value() else None


def _parse_prop_code(code: str) -> tuple[Decimal, Decimal] | None:
    head, tail = int(code[:2]), int(code[2:])
    diameter = Decimal(head) if 10 <= head < 20 else Decimal(head) / 10
    pitch = Decimal(tail) / 10
    return (diameter, pitch) if _prop_code(diameter, pitch) == code else None


_SIZE_WORD = re.compile(r"(\d+(?:p\d+)?)x(\d+(?:p\d+)?)")


def _size_code(word: str) -> str | None:
    m = _SIZE_WORD.fullmatch(word)
    if not m:
        return None
    return _prop_code(*(Decimal(g.replace("p", ".")) for g in m.groups()))


def _magnitude(num: str) -> Decimal:
    """The value of a canonical number ("14800m" is 14.8)."""
    for letter, multiplier in _PREFIXES:
        if letter and num.endswith(letter) and num[: -len(letter)].isdigit():
            return Decimal(num[: -len(letter)]) * multiplier
    try:
        return Decimal(num)
    except InvalidOperation:
        return Decimal(0)


def analyse(text: str | None, *, derive: bool = True) -> list[Span]:
    """Every quantity in `text`: (start, end, canonical words), in text order.

    `derive` applies the two context-gated rules (cell count and voltage, propeller
    size and code).
    """
    if not text:
        return []
    spans = _unit_spans(text)
    chemistries = _chemistries(text)
    spans += [(s, e, [name]) for s, e, name, _ in chemistries]
    if derive:
        capacity = any(words[-1] == "ah" for _, _, words in spans)
        if chemistries and capacity:
            nominal = chemistries[0][3]
            for _, _, words in spans:
                if len(words) < 2 or words[-1] != "volt":
                    continue
                volts = _magnitude(words[-2])
                n = int((volts / nominal).to_integral_value())
                if 1 <= n <= _MAX_CELLS and abs(volts - n * nominal) <= _CELL_TOLERANCE:
                    words.append(f"{n}s")
            for m in _CELLS.finditer(text):
                n = int(m.group(1))
                if 1 <= n <= _MAX_CELLS:
                    spans.append((m.start(), m.end(), [f"{n}s", *quantity("volt", n * nominal)]))
        if _PROPELLER.search(text):
            for _, _, words in spans:
                code = _size_code(words[0])
                if code:
                    words.append(code)
            taken = [(s, e) for s, e, _ in spans]
            for m in _PROP_CODE.finditer(text):
                parsed = _parse_prop_code(m.group(1))
                if parsed and _free(taken, *m.span()):
                    size = "x".join(_plain(v) for v in parsed)
                    spans.append((m.start(), m.end(), [m.group(1), size]))
    spans.sort(key=lambda s: (s[0], -s[1]))
    return spans


_WORD = re.compile(r"[a-z0-9µμω]+")


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def augment(text: str | None) -> str | None:
    """`text`, then the canonical words of each quantity it spells otherwise. For the
    index: appended, so every original word keeps its place."""
    if not text:
        return text
    extra: list[str] = []
    for s, e, words in analyse(text):
        if words != _words(text[s:e]):
            extra += words
    return f"{text} {' '.join(extra)}" if extra else text


def tokens(text: str | None) -> list[str]:
    """Every canonical word in `text`, in order."""
    return [w for _, _, words in analyse(text) for w in words]


def normalize_query(query: str) -> str:
    """The query with each quantity replaced by its canonical words: "100µF" is
    "100u farad", "10K resistor" stays "10k resistor", "lithium polymer 3s" is
    "lipo 3s", and with "propeller" in it, "10x4.5" is "1045". Never called for a
    part-number query (the API's `looks_like_identifier`)."""
    spans = analyse(query, derive=False)
    if not spans:
        return query
    prop = bool(_PROPELLER.search(query))
    out, pos = [], 0
    for s, e, words in spans:
        if s < pos:
            continue
        code = _size_code(words[0]) if prop else None
        out += [query[pos:s], " ".join([code] if code else words)]
        pos = e
    out.append(query[pos:])
    return re.sub(r"\s+", " ", "".join(out)).strip()

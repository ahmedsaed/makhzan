"""Computer hardware's AI matching vetoes: the PC trade's conventions, read from titles and codes.

The owner's rulings on PC conventions (2026-12-15), each a check below:

1. A colour named on one listing and not the other is a difference; a listing that names no
   colour is the black one (`colour`).
2. A boxed CPU is not a tray one; tray and MPK are one packaging; a listing that states no
   packaging is compatible with either (`packaging`).
3. A listing covering several capacities or colours is kept out of AI matching
   (`multi_variant`, and `excluded`: never a candidate).
4. A bundle (a CPU with a cooler, a graphics card with a game, a case with a power supply) is
   not the item alone (`bundle`).
5. Two laptop SKUs with the same specifications are two products (`laptop_sku`).
6. A UK plug is not an EU one (`plug`).

And the variants a PC shop sells as separate SKUs: capacity and VRAM, a memory kit's layout,
memory speed and latency, wattage, screen size and refresh rate, DDR generation, the model
number's suffix (225 vs 225F, RTX 4070 vs 4070 SUPER), ARGB vs RGB, a stated version (V2 vs V3)
and a graphics card's fan count.

Unlike electronics' value veto, these read the units the trade uses (GB and TB, MT/s, CL) and
leave out what PC titles state loosely: clock speeds in GHz (base on one listing, boost on the
other), and screen sizes a shop rounds (21.5" written 22"). Prices are compared only when both
look real (`price`): placeholder amounts and stale prices of a few pounds are not evidence.

Every check compares only what both listings state, except where a ruling says silence means
something (colour, the quantity a bundle adds). The facts are read once per listing text
(`facts`, cached).

Nothing here names a shop. A shop's own SKU scheme is never read as a maker code unless it
has the shape of one; EANs are read only with a valid check digit.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from typing import Any

from makhzan_schemas.ai.vetoes import VetoSet, remembered, same_shop

DOMAIN = "computer-hardware"

# --- colour ------------------------------------------------------------------------------------

_COLOURS = {
    "black": "black",
    "white": "white",
    "silver": "silver",
    "grey": "grey",
    "gray": "grey",
    "pink": "pink",
    "red": "red",
    "blue": "blue",
    "green": "green",
    "purple": "purple",
    "beige": "beige",
    "yellow": "yellow",
    "orange": "orange",
    "brown": "brown",
    "cyan": "cyan",
    # Makers' colour names, by family (2026-12-15, after "Rose" and "Graphite" listings of one
    # webcam merged). Graphite is the maker's black (a maker's "Graphite" is its
    # dark colourway), so it never refuses a pair that names black or nothing. Left out as
    # product or line names in these titles: aqua, sage, sakura, sand, titanium, violet, coral,
    # midnight, charcoal, gold. "Off-white" and "pale grey" already read as white and grey.
    "rose": "pink",
    "magenta": "pink",
    "lilac": "purple",
    "lavender": "purple",
    "mint": "green",
    "navy": "blue",
    "teal": "cyan",
    "turquoise": "cyan",
    "graphite": "black",
    "أسود": "black",
    "اسود": "black",
    "أبيض": "white",
    "ابيض": "white",
}
_COLOUR_WORD = "|".join(sorted(_COLOURS, key=len, reverse=True))
# A colour word that is not the product's colour: a switch type, a backlight, an efficiency
# rating, a maker's product line written with a colour.
_NOT_COLOUR = re.compile(
    rf"(?:\b(?:(?:rose|lavender|lilac|mint|navy|teal|turquoise|magenta)[\s-]+)?"
    rf"(?:{_COLOUR_WORD})[\s-]*(?:(?:optical|mechanical|magnetic|quiet|silent|linear|tactile|"
    rf"clicky)[\s-]+)?(?:switch(?:es)?|sw|led|leds|"
    rf"backlit|backlight|light(?:ing)?|edition\s+switch|linear|tactile|clicky)\b"
    rf"|\bgraphite\s+(?:series|thermal|pad|sheet)\b"
    rf"|\b(?:gateron|outemu|kailh|cherry(?:\s+mx)?|huano|akko|jwk|ttc)\s+(?:pro\s+)?"
    rf"(?:{_COLOUR_WORD})\b"
    rf"|(?:80\s*\+|80\s*plus|plus|cybenetics|rated|certified)\s+(?:{_COLOUR_WORD})\b"
    rf"|\bwd[\s_]+(?:{_COLOUR_WORD})\b|\bwestern\s+digital\s+(?:{_COLOUR_WORD})\b"
    rf"|\bsilver\s*stone\b|\b(?:{_COLOUR_WORD})sw\b)",
    re.I,
)
_COLOUR = re.compile(rf"(?<![\w])({_COLOUR_WORD})(?![\w])", re.I)
# Two colours offered in one listing ("Black/White", "black or white", "multiple colours").
_MULTI_COLOUR = re.compile(
    rf"\b(?:{_COLOUR_WORD})\s*(?:/|\bor\b)\s*(?:{_COLOUR_WORD})\b"
    r"|\bmulti(?:ple)?[\s-]*colou?rs?\b|\bvarious\s+colou?rs?\b|\bavailable\s+in\b",
    re.I,
)
# A model code's colour suffix: "K552-W", "NE1000G-WH".
#: a model code's white suffix, glued with a hyphen ("K552-W") or after a space ("E1-410 WH"),
#: where the code has letters and digits (so "1000 W" stays a wattage)
_CODE_WHITE = re.compile(
    r"\b[a-z]*\d+[a-z0-9]*-(?:w|wh|wht)\b"
    r"|\b(?=[a-z0-9-]*[a-z])(?=[a-z0-9-]*\d)[a-z0-9]+(?:-[a-z0-9]+)*\s(?:w|wh|wht)\b(?![/.&])",
    re.I,
)

#: A colour edition named by a word that is not a colour (owner, 2026-12-15: keep it short
#: and certain). "Ice Lake" is an Intel generation, not an edition.
_EDITION_WHITE = re.compile(
    r"\b(?:snow|ice)\b(?!\s*lake)|\bfrost(?:ed)?\s+(?:edition|white)\b|\barctic\s+white\b",
    re.I,
)

#: "Arctic" names a white edition ("Acme Q4 Arctic" against "Acme Q4"), except
#: as the first word (the maker ARCTIC: "Arctic Freezer", "Arctic MX-4"), in "Arctic Grey"
#: (a grey, read as such), in ARCTIC's lines, or after a fan model listed in a case's title
#: ("4PCS Q20A Arctic" in a black case's list of fans).
_EDITION_ARCTIC = re.compile(
    r"(?<![a-z]\d\da\s)(?<![a-z]\d\da)\barctic\b(?!\s*(?:gr[ae]y|freezer|liquid|mx|alpine|hunter|p\d|f\d))",
    re.I,
)
_ARCTIC_MAKER = re.compile(r"^\W*arctic\b", re.I)

#: Leaves where a listing naming no colour is unknown rather than black (owner, 2026-12-15):
#: shops leave a laptop's or a pre-built desktop's colour out far more often than they sell two
#: colours of one SKU. Everywhere else ruling 1 holds: no colour named is black.
SILENT_COLOUR_UNKNOWN: frozenset[str] = frozenset({"laptops", "desktops"})

# --- values ------------------------------------------------------------------------------------

_L, _R = r"(?<![a-z0-9.])", r"(?![a-z0-9])"
_KIT = re.compile(rf"{_L}(\d{{1,2}})\s*[x×]\s*(\d{{1,3}})\s*(?:gb?)?{_R}", re.I)
_CAPACITY = re.compile(rf"{_L}(\d+(?:\.\d+)?)\s*(gb|tb|g|t){_R}", re.I)
_SPEED = re.compile(rf"{_L}(\d{{4}})\s*(?:mhz|mt/?s){_R}|\bddr[45][\s-](\d{{4}}){_R}", re.I)
_LATENCY = re.compile(rf"\bcl\s?-?(\d{{2}}){_R}|{_L}c(\d{{2}}){_R}", re.I)
_WATT = re.compile(rf"{_L}(\d{{2,4}})\s*(?:w|watts?){_R}", re.I)
_INCH = re.compile(rf"{_L}(\d{{2}}(?:\.\d)?)\s*(?:\"|”|″|''|-?\s*inch(?:es)?|in){_R}?", re.I)
_REFRESH = re.compile(rf"{_L}(\d{{2,3}})\s*hz{_R}", re.I)
_MM = re.compile(rf"{_L}(\d{{2,3}})\s*mm{_R}", re.I)
_DDR = re.compile(r"(?<![a-z])(?:ddr|d)([345])(?![0-9a-z])", re.I)
_LIGHTING = re.compile(r"(?<![a-z])(non[\s-]?rgb|no[\s-]rgb|argb|a-rgb|rgb)(?![a-z])", re.I)
_HEATSINK = re.compile(r"\b(?:(with)|(no|without|w/o))\s+heat\s*sink\b", re.I)
_VERSION = re.compile(r"(?<![a-z0-9])(?:v|ver\.?\s?|version\s)(\d)(?![0-9])", re.I)
_ROMAN = re.compile(r"(?<![a-z0-9])(ii|iii|iv)(?![a-z0-9])", re.I)
_GPU_FANS = re.compile(
    r"(?<![a-z0-9])([234])\s*x(?![a-z0-9])|(?<![a-z0-9])([234])[\s-]?fans?\b", re.I
)

# The model number and its suffix: a letter prefix, 3 to 5 digits, and the letters glued after
# (or one of the words that make a separate chip or board).
_MODEL = re.compile(r"(?<![a-z0-9])([a-z]{0,4})(\d{3,5})([a-z]{0,4}|x3d)(?![a-z0-9])", re.I)
_SUFFIX_WORDS = frozenset(
    {"ti", "super", "xt", "xtx", "gre", "x3d", "pro", "plus", "max", "ultra", "lite", "mini",
     "elite", "se"}
)  # fmt: skip
#: Single letters written apart that end a model ("B650 E"); unit letters left out.
_SUFFIX_LETTERS = frozenset("abcdefhijnoqrsuyz")
_UNIT_SUFFIX = frozenset(
    {"gb", "tb", "mb", "w", "hz", "khz", "mhz", "ghz", "mm", "cm", "mah", "dpi", "mt", "mts",
     "ms", "rpm", "v", "p", "fps", "m", "l", "nm", "cl", "in", "mbps", "gbps", "kg", "gr"}
)  # fmt: skip

# --- bundles, plugs, packaging -----------------------------------------------------------------

_COMPONENT = (
    r"(?:free\s+)?(?:games?|game\s+(?:code|key|bundle)|cooler|cpu\s+cooler|psu|power\s+supply|"
    r"mouse|keyboard|headset|mouse\s*pad|ram|ssd|gift)"
)
_BUNDLE = re.compile(
    rf"\bbundle\b|\bfree\s+games?\b|\bgame\s+(?:code|key)\b"
    rf"|\+\s*{_COMPONENT}\b|\bwith\s+(?:a\s+|an\s+)?{_COMPONENT}\b"
    rf"|(?:\+|\bwith\b)\s*(?:[\w./-]+\s+){{0,4}}?\d{{3,4}}\s*w\b",
    re.I,
)
_PLUG_WORD = re.compile(
    r"\b(uk|eu|us)\s*(?:plug|cord|version|adapter|socket|power\s+cord)\b"
    r"|\b(?:plug|cord)\s*:?\s*(uk|eu|us)\b|\ba/(uk|eu|us)\b|(?<![a-z0-9/])(uk|eu)(?![a-z0-9/])",
    re.I,
)
_CODE_REGION = re.compile(r"[-_](uk|eu|us)$", re.I)
_BOX = re.compile(r"(?<![a-z])(box|boxed)(?![a-z])", re.I)
_TRAY = re.compile(r"(?<![a-z])(tray|mpk|oem)(?![a-z])", re.I)
# Maker CPU codes: Intel's BX80 boxed / CM80 tray; AMD's 100-100... boxed (WOF, BOX, MPK
# suffixes aside) / 100-000... tray.
_INTEL_BOX, _INTEL_TRAY = re.compile(r"^BX80", re.I), re.compile(r"^CM80", re.I)
_AMD_BOX = re.compile(r"^100-?100\d{4,}(?:WOF|BOX|MBK)?$", re.I)
_AMD_TRAY = re.compile(r"^100-?000\d{4,}$", re.I)

# --- codes -------------------------------------------------------------------------------------

_SEP = re.compile(r"[\s\-_./\\()\[\]+,:;'\"‎‏™®]+")
_JUNK = {"", "NA", "N/A", "NONE", "NOTPROVIDED", "UNKNOWN", "NULL"}
_ASIN = re.compile(r"(?:^|[-_])B0[A-Z0-9]{8}$", re.I)
_SPECISH = re.compile(
    r"^(?:\d+(?:GB|TB|MB|G|T|W|HZ|MHZ|GHZ|MTS|MT|MM|CM|IN|INCH|K|P|FPS|MS|V|MAH|DPI|RPM|BIT)"
    r"|G?DDR\d+X?|CL\d+|PCIE\d*|GEN\d+(?:X\d+)?|X\d+|\d+X\d+(?:GB|G)?|USB\d*[A-Z]?|WIFI\d*[A-Z]?|"
    r"(?:RTX|GTX|RX|GT|ARC)\d+[A-Z]*|M2|M2280|\d{4}|I[3579]|R[3579]|HDMI\d*|DP\d*|"
    r"I[3579]\d{4,5}[A-Z]{0,3}|\d{4,5}[A-Z]{0,3}|R[3579]\d{4}[A-Z0-9]{0,3}|LGA\d+|AM\d\+?|"
    r"ATX\d*|\d+K|FHD|QHD|UHD|WQHD|OLED|IPS|NVME|SATA\d*)$"
)
_TITLE_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-./]{4,}[A-Za-z0-9]")
_CODE_SPEC_KEY = re.compile(
    r"part ?number|\bmpn\b|model number|model no|manufacturer part|^model$|item model", re.I
)
_EAN_SPEC_KEY = re.compile(r"\bean\b|\bupc\b|gtin|barcode", re.I)


def _norm(code: str | None) -> str:
    return _SEP.sub("", str(code or "").strip().upper())


def _ean_ok(digits: str) -> bool:
    """A GTIN-12/13/14 with a valid check digit (a shop's own numbers rarely pass)."""
    if not (digits.isdigit() and len(digits) in (12, 13, 14)) or set(digits) == {"0"}:
        return False
    body, check = digits[:-1], int(digits[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def _codeish(value: str, min_len: int = 6) -> str | None:
    """A maker-code-looking value, normalised (letters and digits, no prose), or None."""
    v = str(value or "").strip()
    if not v or len(v) > 40 or len(v.split()) > 3 or _ASIN.search(v):
        return None
    n = _norm(v)
    if n in _JUNK or len(n) < min_len or _SPECISH.match(n):
        return None
    if not (re.search(r"\d", n) and re.search(r"[A-Z]", n)):
        return None
    return n


def _title_codes(title: str) -> set[str]:
    out = set()
    for token in _TITLE_CODE.findall(title or ""):
        n = _codeish(token, 6)
        if n and ("-" in token or len(re.findall(r"\d+", n)) >= 2 or len(n) >= 8):
            out.add(n)
    return out


# --- the facts ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Facts:
    """What one computer-hardware listing states that tells its variant apart."""

    colours: frozenset[str] = frozenset()
    #: The page sells several options, or the title offers two colours.
    multi: bool = False
    #: The title offers two capacities ("1TB - 2TB"): read as several products except where
    #: a title lists different parts' sizes (a laptop's RAM and SSD).
    several_capacities: bool = False
    packaging: frozenset[str] = frozenset()
    capacity_small: frozenset[Decimal] = frozenset()
    capacity_large: frozenset[Decimal] = frozenset()
    kits: frozenset[tuple[int, int]] = frozenset()
    speeds: frozenset[int] = frozenset()
    latency: frozenset[int] = frozenset()
    watts: frozenset[int] = frozenset()
    inches: frozenset[Decimal] = frozenset()
    refresh: frozenset[int] = frozenset()
    mm: frozenset[int] = frozenset()
    ddr: frozenset[int] = frozenset()
    lighting: frozenset[str] = frozenset()
    heatsink: frozenset[str] = frozenset()
    versions: frozenset[str] = frozenset()
    models: Mapping[str, frozenset[str]] = field(default_factory=dict)
    gpu_fans: frozenset[int] = frozenset()
    #: Processor and graphics chip model numbers ("12400", "7900", "4070"), suffix left out.
    cpus: frozenset[str] = frozenset()
    gpus: frozenset[str] = frozenset()
    bundle: bool = False
    plugs: frozenset[str] = frozenset()
    codes: frozenset[str] = frozenset()
    eans: frozenset[str] = frozenset()


def _attributes(listing: Any) -> dict:
    a = getattr(listing, "attributes", None)
    return a if isinstance(a, dict) else {}


def _multi_offer(attributes: Mapping) -> bool:
    """The listing's own page sells several options: variants or an option with two values."""
    variants = attributes.get("variants")
    if isinstance(variants, list) and len(variants) > 1:
        return True
    try:
        if int(attributes.get("variant_count") or 0) > 1:
            return True
    except (TypeError, ValueError):
        pass
    options = attributes.get("options")
    if isinstance(options, dict):
        return any(isinstance(v, list) and len(v) > 1 for v in options.values())
    return False


def _gb(number: str, unit: str) -> Decimal:
    value = Decimal(number)
    return value * 1000 if unit.lower().startswith("t") else value


def _codes_and_eans(title: str, attributes: Mapping) -> tuple[set[str], set[str]]:
    codes, eans = _title_codes(title), set()
    sku = str(attributes.get("sku") or "").strip()
    if sku.isdigit():
        if _ean_ok(sku.lstrip("0").zfill(13)) or _ean_ok(sku):
            eans.add(sku.lstrip("0"))
    elif (code := _codeish(sku)) is not None:
        codes.add(code)
    for key in ("model", "mfr_part_number", "mpn"):
        value = attributes.get(key)
        if isinstance(value, str) and (code := _codeish(value)) is not None:
            codes.add(code)
    for key in ("ean", "upc"):
        value = str(attributes.get(key) or "").strip()
        if _ean_ok(value) or (value.isdigit() and _ean_ok(value.zfill(13))):
            eans.add(value.lstrip("0"))
    specs = attributes.get("specs")
    if isinstance(specs, dict):
        for name, value in specs.items():
            if not isinstance(value, str):
                continue
            if _EAN_SPEC_KEY.search(name):
                eans.update(d.lstrip("0") for d in re.findall(r"\d{12,14}", value) if _ean_ok(d))
            elif _CODE_SPEC_KEY.search(name.strip()):
                for part in re.split(r"\s+/\s+|,|;", value):
                    code = _codeish(re.sub(r"\(.*?\)", "", part))
                    if code is not None:
                        codes.add(code)
    return codes, eans


def _packaging(title: str, codes: set[str], sku: str) -> set[str]:
    found = set()
    if _BOX.search(title):
        found.add("box")
    if _TRAY.search(title):
        found.add("tray")
    for code in {*codes, _norm(sku)}:
        raw = code.replace("-", "")
        if _INTEL_BOX.match(raw):
            found.add("box")
        elif _INTEL_TRAY.match(raw):
            found.add("tray")
    for raw in (sku, *re.findall(r"100-?[01]00\d{4,}\w*", title)):
        raw = raw.strip().upper()
        if _AMD_BOX.match(raw):
            found.add("box")
        elif _AMD_TRAY.match(raw):
            found.add("tray")
    return found


def _models(text: str) -> dict[str, frozenset[str]]:
    """Each model number's suffixes: {"14700": {"kf"}, "4070": {"super"}, "650": {"e"}}.

    The suffix is the letters glued to the number, plus the next word when it is one that
    makes a separate model (Ti, SUPER, XT, Pro...) or a single letter written apart ("B650 E").
    A suffix word written just before a bare model ("Pro K530") is read both ways, as its
    suffix and as none; two models differ only when no reading is shared.
    A number followed by a unit is a value, not a model."""
    words = re.findall(r"[a-z0-9]+", text)
    out: dict[str, set[str]] = {}
    for i, word in enumerate(words):
        m = _MODEL.fullmatch(word)
        if not m:
            continue
        _, digits, rest = m.groups()
        after = words[i + 1] if i + 1 < len(words) else ""
        if rest in _UNIT_SUFFIX or (not rest and after in _UNIT_SUFFIX):
            continue
        before = words[i - 1] if i else ""
        if after in _SUFFIX_WORDS or (not rest and len(after) == 1 and after in _SUFFIX_LETTERS):
            rest += after
        elif not rest and before in _SUFFIX_WORDS:
            # a suffix word written before the model ("Pro K530") may be its suffix or the
            # line's name ("PRO B650-P"): either reading is the model
            out.setdefault(digits, set()).add(before)
        out.setdefault(digits, set()).add(rest)
    return {k: frozenset(v) for k, v in out.items()}


@lru_cache(maxsize=200_000)
def _facts(title: str, sku: str, multi_offer: bool, codes_key: tuple) -> Facts:
    text = title.lower()
    codes, eans = set(codes_key[0]), set(codes_key[1])

    # colour
    multi = multi_offer or bool(_MULTI_COLOUR.search(text))
    plain = _NOT_COLOUR.sub(" ", text)
    colours = {_COLOURS[w.lower()] for w in _COLOUR.findall(plain)}
    if _CODE_WHITE.search(text) or re.search(r"-(?:wh|wht)$", sku, re.I):
        colours.add("white")
    if _EDITION_WHITE.search(text):
        colours.add("white")
    if not _ARCTIC_MAKER.match(text) and _EDITION_ARCTIC.search(text):
        colours.add("white")

    # capacities: a kit's sticks first, then the totals
    kits = set()
    for count, size in _KIT.findall(text):
        c, s = int(count), int(size)
        if c and s and (c <= 8 or s <= 8):
            kits.add(tuple(sorted((c, s))))
    rest = _KIT.sub(" ", text)
    small, large = set(), set()
    for number, unit in _CAPACITY.findall(rest):
        if unit.lower() in ("g", "t") and ("." in number or Decimal(number) < 2):
            continue  # "2.4G" wireless, not a capacity
        value = _gb(number, unit)
        (large if value >= 128 else small).add(value.normalize())
    # a multi-capacity listing: "1TB - 2TB", "128GB/256GB", "8GB, 16GB & 32GB"
    alternatives = re.findall(
        rf"{_L}(\d+(?:\.\d+)?)\s*(gb|tb){_R}\s*(?:/|-|–|,|&|\bor\b)\s*(\d+(?:\.\d+)?)\s*(gb|tb)?",
        rest,
        re.I,
    )
    several = any(
        _gb(n1, u1) != _gb(n2, u2 or u1) and (_gb(n1, u1) >= 128) == (_gb(n2, u2 or u1) >= 128)
        for n1, u1, n2, u2 in alternatives
    )

    speeds = {int(a or b) for a, b in _SPEED.findall(text)}
    latency = {int(a or b) for a, b in _LATENCY.findall(text)}
    watts = {int(w) for w in _WATT.findall(text) if int(w) >= 30}
    inches = {Decimal(x) for x in _INCH.findall(text) if 10 <= Decimal(x) <= 65}
    refresh = {int(x) for x in _REFRESH.findall(text) if 50 <= int(x) <= 999}
    mm = {int(x) for x in _MM.findall(text)}
    ddr = {int(x) for x in _DDR.findall(text)}
    lighting = set()
    for word in _LIGHTING.findall(text):
        w = word.lower().replace("-", "").replace(" ", "")
        lighting.add("none" if w in ("nonrgb", "norgb") else w)
    heatsink = {"with" if w else "without" for w, _ in _HEATSINK.findall(text)}
    versions = {f"v{v}" for v in _VERSION.findall(text)}
    versions |= {{"ii": "v2", "iii": "v3", "iv": "v4"}[r.lower()] for r in _ROMAN.findall(text)}
    gpu_fans = {int(a or b) for a, b in _GPU_FANS.findall(text)}
    plugs = set()
    for groups in _PLUG_WORD.findall(text):
        plugs.update(g.lower() for g in groups if g)
    for raw in (sku, *_TITLE_CODE.findall(title)):
        m = _CODE_REGION.search(raw.strip())
        if m:
            plugs.add(m.group(1).lower())

    return Facts(
        colours=frozenset(colours),
        multi=multi,
        several_capacities=several,
        packaging=frozenset(_packaging(title, codes, sku)),
        capacity_small=frozenset(small),
        capacity_large=frozenset(large),
        kits=frozenset(kits),
        speeds=frozenset(speeds),
        latency=frozenset(latency),
        watts=frozenset(watts),
        inches=frozenset(inches),
        refresh=frozenset(refresh),
        mm=frozenset(mm),
        ddr=frozenset(ddr),
        lighting=frozenset(lighting),
        heatsink=frozenset(heatsink),
        versions=frozenset(versions),
        models=_models(text),
        gpu_fans=frozenset(gpu_fans),
        cpus=frozenset(a or b for a, b in _CPU.findall(text)),
        gpus=frozenset(_GPU.findall(text)),
        bundle=bool(_BUNDLE.search(text)),
        plugs=frozenset(plugs),
        codes=frozenset(codes),
        eans=frozenset(eans),
    )


def facts(listing: Any) -> Facts:
    """What a listing states, read once per text (cached on the inputs), and once per
    listing object under `vetoes.remembering` (the candidate catalogue)."""
    return remembered("computer-hardware facts", listing, _read_facts)


def _read_facts(listing: Any) -> Facts:
    title = listing.title_en or listing.title_ar or ""
    attributes = _attributes(listing)
    sku = str(attributes.get("sku") or "")
    codes, eans = _codes_and_eans(title, attributes)
    return _facts(
        title,
        sku,
        _multi_offer(attributes),
        (tuple(sorted(codes)), tuple(sorted(eans))),
    )


def _leaf(listing: Any, leaves: Mapping) -> str | None:
    return leaves.get(getattr(listing, "category_id", None))


def _apart(x: frozenset, y: frozenset) -> bool:
    """Both state it and share no value."""
    return bool(x) and bool(y) and not (x & y)


# --- the checks --------------------------------------------------------------------------------


#: Leaves whose titles list several parts' sizes side by side ("16GB - 512GB").
_MANY_PARTS = frozenset({"laptops", "desktops"})


def _several(listing: Any, leaves: Mapping) -> bool:
    f = facts(listing)
    return f.multi or (f.several_capacities and _leaf(listing, leaves) not in _MANY_PARTS)


def multi_variant(a: Any, b: Any, leaves: Mapping) -> bool:
    return _several(a, leaves) or _several(b, leaves)


def colour(a: Any, b: Any, leaves: Mapping) -> bool:
    fa, fb = facts(a), facts(b)
    unknown = _leaf(a, leaves) in SILENT_COLOUR_UNKNOWN or _leaf(b, leaves) in SILENT_COLOUR_UNKNOWN
    ca, cb = fa.colours, fb.colours
    if unknown:
        return _apart(ca, cb)
    if ca and cb:
        # one colour named in more words on one side ("Silver White" against a -W code)
        return not (ca <= cb or cb <= ca)
    return (ca or frozenset({"black"})) != (cb or frozenset({"black"}))


def packaging(a: Any, b: Any, leaves: Mapping) -> bool:
    if "processors" not in (_leaf(a, leaves), _leaf(b, leaves)):
        return False
    pa, pb = facts(a).packaging, facts(b).packaging
    # a listing stating both (a box listing whose page mentions the tray code) says nothing
    return len(pa) == 1 and len(pb) == 1 and pa != pb


_CAPACITY_LEAVES_SKIPPED = frozenset({"motherboards", "processors", "monitors"})


def capacity(a: Any, b: Any, leaves: Mapping) -> bool:
    if {_leaf(a, leaves), _leaf(b, leaves)} & _CAPACITY_LEAVES_SKIPPED:
        return False
    fa, fb = facts(a), facts(b)
    return _apart(fa.capacity_small, fb.capacity_small) or _apart(
        fa.capacity_large, fb.capacity_large
    )


def kit(a: Any, b: Any, leaves: Mapping) -> bool:
    return _apart(facts(a).kits, facts(b).kits)


def memory_speed(a: Any, b: Any, leaves: Mapping) -> bool:
    if "memory" not in (_leaf(a, leaves), _leaf(b, leaves)):
        return False
    fa, fb = facts(a), facts(b)
    return _apart(fa.speeds, fb.speeds) or _apart(fa.latency, fb.latency)


def wattage(a: Any, b: Any, leaves: Mapping) -> bool:
    return _apart(facts(a).watts, facts(b).watts)


def screen(a: Any, b: Any, leaves: Mapping) -> bool:
    """Screen sizes more than half an inch apart (23.8" is 24"), or refresh rates that differ."""
    fa, fb = facts(a), facts(b)
    if fa.inches and fb.inches:
        if not any(abs(x - y) <= Decimal("0.6") for x in fa.inches for y in fb.inches):
            return True
    if {_leaf(a, leaves), _leaf(b, leaves)} & {"monitors", "laptops"}:
        return _apart(fa.refresh, fb.refresh)
    return False


def size_mm(a: Any, b: Any, leaves: Mapping) -> bool:
    return _apart(facts(a).mm, facts(b).mm)


def ddr(a: Any, b: Any, leaves: Mapping) -> bool:
    return _apart(facts(a).ddr, facts(b).ddr)


def model_suffix(a: Any, b: Any, leaves: Mapping) -> bool:
    """The same model number with different suffixes: 225 vs 225F, 4070 vs 4070 SUPER."""
    ma, mb = facts(a).models, facts(b).models
    return any(not (ma[k] & mb[k]) for k in ma.keys() & mb.keys())


#: A processor's model number: Intel's "i5-12400F", "Core Ultra 5 225", AMD's "Ryzen 7 5700X3D".
_CPU = re.compile(
    r"\b(?:i[3579]|ultra\s*[3579])[\s-]*(\d{3,5})[a-z]{0,3}\b"
    r"|\bryzen\s*(?:[3579]\s*)?(?:pro\s*)?(\d{4})[a-z0-9]{0,3}\b",
    re.I,
)
#: A graphics chip's model number: "RTX 4070", "GTX1650", "RX 7900", "Arc B580".
_GPU = re.compile(r"\b(?:rtx|gtx|rx|arc\s*[ab]?)\s*-?\s*(\d{3,4})\b", re.I)
_CHIP_LEAVES = {
    "cpus": frozenset({"processors", "laptops", "desktops"}),
    "gpus": frozenset({"graphics-cards", "laptops", "desktops"}),
}


def chip(a: Any, b: Any, leaves: Mapping) -> bool:
    """Different processor or graphics chip models (12400 vs 12600, RTX 4060 vs 4070), where
    the chip is the product or defines it (processors, graphics cards, laptops, desktops).
    The suffix is `model_suffix`'s."""
    here = {_leaf(a, leaves), _leaf(b, leaves)}
    fa, fb = facts(a), facts(b)
    return any(
        here & _CHIP_LEAVES[kind] and _apart(getattr(fa, kind), getattr(fb, kind))
        for kind in ("cpus", "gpus")
    )


#: Words naming a cooler's own variant, sold apart from the plain model: an AIO with a VRM fan.
_COOLER_VARIANT = re.compile(r"\bvrm\b", re.I)
#: A graphics card's factory-overclocked version: "OC", "OC Edition", "Overclocked", or a
#: maker code's "O16G" (ASUS). Makers sell it beside the plain card, under its own SKU.
_GPU_OC = re.compile(r"\boc\b|\bo\d{1,2}g\b|overclock", re.I)


def _gpu_oc(x: Any) -> bool:
    return bool(_GPU_OC.search(" ".join(filter(None, (x.title_en or x.title_ar, x.part_number)))))


def variant_marker(a: Any, b: Any, leaves: Mapping) -> bool:
    """ARGB vs RGB, with vs without a heatsink, V2 vs V3, a graphics card's 2X vs 3X or its
    OC version vs the plain card, a cooler with vs without its VRM fan."""
    fa, fb = facts(a), facts(b)
    if "cpu-coolers" in (_leaf(a, leaves), _leaf(b, leaves)):
        ta, tb = (bool(_COOLER_VARIANT.search(x.title_en or x.title_ar or "")) for x in (a, b))
        if ta != tb:
            return True
    if _apart(fa.lighting, fb.lighting) or _apart(fa.heatsink, fb.heatsink):
        return True
    if _apart(fa.versions, fb.versions):
        return True
    if "graphics-cards" in (_leaf(a, leaves), _leaf(b, leaves)):
        # OC on one side only is a difference, unlike packaging (owner, 2026-12-16: the
        # first audit found TUF 5070 Ti OC merged with the plain card, 85,000 against
        # 68,000 EGP); a shop that drops "OC" from a title costs a match, not a wrong one.
        return _apart(fa.gpu_fans, fb.gpu_fans) or _gpu_oc(a) != _gpu_oc(b)
    return False


def bundle(a: Any, b: Any, leaves: Mapping) -> bool:
    return facts(a).bundle != facts(b).bundle


def plug(a: Any, b: Any, leaves: Mapping) -> bool:
    return _apart(facts(a).plugs, facts(b).plugs)


_LAPTOP_CODE = re.compile(r"^(?=.*\d.*\d)(?=.*[A-Z].*[A-Z])[A-Z0-9]{7,}$")
#: A processor's model, which a laptop's title also carries: "I31005G1", "I713700H", "R75800H".
_CPU_CODE = re.compile(
    r"^(?:CORE)?(?:I[3579]|R[3579]|RYZEN[3579]?|ULTRA[3579])\d{3,5}[A-Z]{0,3}\d?$"
)


#: Title words glued into a "code" ("DDR5-512GB", "165Hz-Gunmetal"): a spec inside it means it
#: is not a SKU. A maker's name glued in front ("ASUS X1504VA-BQ4615W") is dropped.
_NOT_SKU = re.compile(r"HZ|GB|TB|DDR|RTX|GTX|INCH|SSD|NVME|CORE|LAPTOP|GAMING")
_MAKER_PREFIX = re.compile(
    r"^(?:GIGABYTE|LENOVO|ASUS|ACER|DELL|MSI|HP|APPLE|SAMSUNG|HUAWEI|DYNABOOK|TOSHIBA)"
)


def _laptop_codes(listing: Any) -> set[str]:
    out = set()
    for c in facts(listing).codes:
        c = _MAKER_PREFIX.sub("", c)
        if (
            _LAPTOP_CODE.match(c)
            and not _SPECISH.match(c)
            and not _CPU_CODE.match(c)
            and not _NOT_SKU.search(c)
        ):
            out.add(c)
    return out


def _matched(code: str, others: set[str], other_title: str = "") -> bool:
    """The code is one of the other listing's codes (or one holds the other), or the other's
    title spells it out ("HP 250 G7" for a model field's HP250G7)."""
    if len(code) >= 6 and code in other_title:
        return True
    return any(
        code == o or (min(len(code), len(o)) >= 8 and (code in o or o in code)) for o in others
    )


def laptop_sku(a: Any, b: Any, leaves: Mapping) -> bool:
    """Each laptop states a maker code the other's codes do not match (83JE00WVED vs
    83JE00YLPS): two SKUs, even with the same specifications."""
    if not {_leaf(a, leaves), _leaf(b, leaves)} & {"laptops", "desktops"}:
        return False
    ca, cb = _laptop_codes(a), _laptop_codes(b)
    if not ca or not cb:
        return False
    ta, tb = (_norm(x.title_en or x.title_ar or "") for x in (a, b))
    return any(not _matched(c, cb, tb) for c in ca) and any(not _matched(c, ca, ta) for c in cb)


#: Below this a stated price is taken for a placeholder or a stale amount, not evidence.
PRICE_FLOOR = Decimal("100")
PRICE_RATIO = Decimal("4")


def price(a: Any, b: Any, leaves: Mapping) -> bool:
    """Both priced at a real-looking amount, more than `PRICE_RATIO` apart."""
    pa, pb = a.price, b.price
    if pa is None or pb is None or pa < PRICE_FLOOR or pb < PRICE_FLOOR:
        return False
    return max(pa, pb) / min(pa, pb) > PRICE_RATIO


def excluded(listing: Any, leaves: Mapping) -> bool:
    """A listing selling several capacities or colours: kept out of AI matching (ruling 3)."""
    return _several(listing, leaves)


def codes(listing: Any) -> frozenset[str]:
    """Maker codes and EANs (prefixed), the extra candidate source."""
    f = facts(listing)
    return frozenset({*(c for c in f.codes if len(c) >= 7), *(f"EAN:{e}" for e in f.eans)})


VETOES = VetoSet(
    DOMAIN,
    (
        ("same_shop", same_shop),
        ("multi_variant", multi_variant),
        ("colour", colour),
        ("packaging", packaging),
        ("capacity", capacity),
        ("kit", kit),
        ("memory_speed", memory_speed),
        ("wattage", wattage),
        ("screen", screen),
        ("size_mm", size_mm),
        ("ddr", ddr),
        ("model_suffix", model_suffix),
        ("chip", chip),
        ("variant_marker", variant_marker),
        ("bundle", bundle),
        ("plug", plug),
        ("laptop_sku", laptop_sku),
        ("price", price),
    ),
    excluded=excluded,
    same_leaf=True,
    codes=codes,
    neighbours_after_vetoes=True,
)

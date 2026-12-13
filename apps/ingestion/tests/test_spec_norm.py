"""Spec normalisation (makhzan_schemas.spec_norm): one spelling for every quantity,
in the index and in the query."""

from __future__ import annotations

from decimal import Decimal

import pytest
from makhzan_schemas.search import build_product_document, member_fields, MemberText
from makhzan_schemas.models import Product
from makhzan_schemas.spec_norm import augment, normalize_query, number, tokens
from makhzan_schemas.values import UNITS


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("10000", "10k"),
        ("4700", "4700"),
        ("14.8", "14800m"),
        ("0.25", "250m"),
        ("0.0001", "100u"),
        ("0.0000001", "100n"),
        ("2400000000", "2400meg"),
        ("1", "1"),
    ],
)
def test_the_largest_prefix_that_keeps_the_number_whole(value, expected):
    assert number(Decimal(value)) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Every spelling of a value has the same words: the number, then the unit.
        ("Resistor 10KΩ", ["10k", "ohm"]),
        ("Resistor 10Kohm", ["10k", "ohm"]),
        ("Resistor 10K Ohm", ["10k", "ohm"]),
        ("Resistor 10000 Ω", ["10k", "ohm"]),
        ("Capacitor 100µF", ["100u", "farad"]),
        ("Capacitor 100uF", ["100u", "farad"]),
        ("Capacitor 0.1uF", ["100n", "farad"]),
        ("Capacitor 100nF", ["100n", "farad"]),
        ("Pack 2.2Ah", ["2200m", "ah"]),
        ("Pack 2200mAh", ["2200m", "ah"]),
        ("Pack 14.8V", ["14800m", "volt"]),
        ("Resistor 1/4W", ["250m", "watt"]),
        ("Resistor 0.25W", ["250m", "watt"]),
        ("Zener 500mW", ["500m", "watt"]),
        ("Battery 1,5V", ["1500m", "volt"]),
        ("Battery 2,000mAh", ["2", "ah"]),
        ("Inductor 33uH", ["33u", "henry"]),
        ("WiFi 2.4GHz", ["2400meg", "hertz"]),
        # Lengths in millimetres.
        ("Heat shrink 80cm", ["800", "mm"]),
        ("Drill bit 10mm", ["10", "mm"]),
        # An envelope: the high end, and the low end only when it states its unit.
        ("Arduino 7-12V", ["12", "volt"]),
        ("Module 3.3V~5V", ["3300m", "volt", "5", "volt"]),
    ],
)
def test_a_quantity_is_its_number_and_its_unit(text, expected):
    assert tokens(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "10K resistor",  # a number with a prefix: no unit is invented
        "4K Monitor",
        "1/2 inch socket",  # inches are nominal sizes: not read
        "0.96 OLED",
        "LM358 Op-Amp",
        "MG90S servo",
        "AMS1117 regulator",
        "RTX 3050 Ti 4G",  # a G after a number is not grams in search
        "Motherboard 2.5G LAN",
        "Graphics card 11350-03-20G",
    ],
)
def test_no_unit_is_invented(text):
    units = {"ohm", "farad", "volt", "amp", "watt", "gram"}
    assert not any(t in units for t in tokens(text))


def test_grams_are_read_only_when_spelled_out():
    assert tokens("Hammer 300 gram") == ["300", "gram"]
    assert tokens("Hammer 500gm") == ["500", "gram"]
    assert tokens("Scale 40 Kg") == ["40k", "gram"]
    assert tokens("Hammer 500g") == []
    # The grouping's table still reads it: search's choice only.
    assert UNITS["g"] == ("mass", Decimal(1))


def test_a_bare_prefix_stays_a_number():
    assert tokens("10K resistor") == ["10k"]
    assert tokens("4K Monitor") == ["4k"]
    assert augment("4K Monitor") == "4K Monitor"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # RKM codes (IEC 60062) state their unit: the letter is the decimal point.
        ("Resistor 4K7", ["4700", "ohm"]),
        ("Resistor 2R2", ["2200m", "ohm"]),
        ("Resistor 1M5", ["1500k", "ohm"]),
        ("Regulator 3V3", ["3300m", "volt"]),
        ("Cable 22 AWG", ["22", "awg"]),
        ("Wire AWG-22", ["22", "awg"]),
        ("Hex Bolt M8x20", ["m8", "20", "mm"]),
        ("Nut M8*1.25", ["m8"]),  # a pitch, not a length
        ("Brushless Motor 1000 KV", ["1000kv"]),  # rpm per volt: one word, no prefix
        ("LCD 16×2", ["16x2"]),
        ("Bearing 8x22x7", ["8x22x7"]),
        ("Lithium Polymer Battery", ["lipo"]),
        ("Li-Ion cell", ["liion"]),
        ("LiFePO4 pack", ["lifepo4"]),
    ],
)
def test_notations(text, expected):
    assert tokens(text) == expected


def test_cell_count_and_voltage_need_a_chemistry_and_a_capacity():
    pack = "Lithium Polymer Battery 14.8V 10000mAh 25C"
    assert "4s" in tokens(pack)
    assert tokens("Lithium Polymer Battery 4S 5500mAh") == [
        "lipo",
        "4s",
        "14800m",
        "volt",
        "5500m",
        "ah",
    ]
    # No capacity: a BMS or a charger.
    assert "4s" not in tokens("BMS 14.8V Li-Ion Battery Protection Board")
    # No chemistry.
    assert "4s" not in tokens("Power bank 14.8V 10000mAh")
    # A voltage that is no whole number of cells.
    assert not any(t.endswith("s") for t in tokens("LiPo power bank 10000mAh 15V"))


def test_propeller_size_and_code_need_the_word_propeller():
    assert tokens("Propeller 10x4.5") == ["10x4p5", "1045"]
    # The code alone gives the size: a bare "10x4.5" query finds it.
    assert tokens("Propeller 1045") == ["1045", "10x4p5"]
    assert "10x4p5" in augment("Propeller 1045").split()
    assert tokens("Plastic prop 8045") == ["8045", "8x4p5"]
    # Without the word, a size is a size and four digits are four digits.
    assert tokens("O-Ring 10x4.5") == ["10x4p5"]
    assert tokens("Bearing 1045") == []


def test_augment_appends_and_keeps_every_original_word():
    title = "Capacitor 100µF 25V"
    assert augment(title) == "Capacitor 100µF 25V 100u farad 25 volt"
    # Already canonical: nothing to add.
    assert augment("Drill bit 10 mm") == "Drill bit 10 mm"
    assert augment(None) is None


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("100uf 25v", "100u farad 25 volt"),
        ("100µF", "100u farad"),
        ("10kΩ resistor", "10k ohm resistor"),
        ("10k resistor", "10k resistor"),
        ("4k7 resistor", "4700 ohm resistor"),
        ("1/4w resistor", "250m watt resistor"),
        ("3v3 regulator", "3300m volt regulator"),
        ("22awg wire", "22 awg wire"),
        ("lithium polymer battery", "lipo battery"),
        ("propeller 10x4.5", "propeller 1045"),
        ("10x4.5", "10x4p5"),
        ("4k monitor", "4k monitor"),
        ("4s lipo", "4s lipo"),
        ("608zz", "608zz"),
        ("6205-2rs", "6205-2rs"),
    ],
)
def test_queries_are_written_the_way_the_index_writes_them(query, expected):
    assert normalize_query(query) == expected


def test_the_query_and_the_title_share_words():
    for query, title in [
        ("100uf capacitor", "Electrolytic Capacitor 100µF 16V"),
        ("0.1uf", "Ceramic Capacitor 100nF"),
        ("10k ohm", "Carbon Resistor 10KΩ 1W"),
        ("4.7k ohm", "Resistor 4K7"),
        ("2.2ah", "Pack 2200mAh"),
        ("14.8v lipo", "Lithium Polymer Battery 4S 5500mAh"),
        ("10x4.5", "Propeller 1045"),
    ]:
        indexed = set(augment(title).lower().split())
        assert set(normalize_query(query).split()) <= indexed, (query, title)


def test_the_document_searches_the_normalised_titles():
    doc = build_product_document(
        Product(title_en="Capacitor 100µF 25V"),
        None,
        None,
        members=[MemberText("Electrolytic Capacitor 100uF 25V")],
    )
    assert doc["title_en"] == "Capacitor 100µF 25V"  # shown as the shop wrote it
    assert doc["search_title_en"] == "Capacitor 100µF 25V 100u farad 25 volt"
    assert doc["member_titles_en"] == ["Electrolytic Capacitor 100uF 25V 100u farad 25 volt"]
    assert member_fields([MemberText(None, "مكثف 100uF")])["member_titles_ar"] == [
        "مكثف 100uF 100u farad"
    ]

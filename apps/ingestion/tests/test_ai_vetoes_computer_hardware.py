"""Computer hardware's AI matching vetoes, one by one, on synthetic PC titles.

The listings are made up, in the shape PC shops write titles; makers' names and their code
patterns (Intel's box and tray codes, a GS1 check digit) appear only where a check reads them.
No shop and no catalogue text.
Each veto refuses a stated difference and lets silence through, except where the owner's
rulings (2026-12-15) say silence means something: no colour named is black.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
from makhzan_schemas.ai import vetoes
from makhzan_schemas.ai import vetoes_computer_hardware as ch

#: `category_id` is the leaf slug in these tests, so the slugs map to themselves.
LEAVES = {
    leaf: leaf
    for leaf in (
        "processors", "memory", "graphics-cards", "ssds", "laptops", "monitors", "pc-cases",
        "power-supplies", "keyboards", "motherboards", "mice", "desktops", "cpu-coolers",
        "mini-pcs",
    )
}  # fmt: skip


def item(title, leaf=None, *, shop=None, price=None, **attributes):
    return SimpleNamespace(
        id=uuid.uuid4(),
        title_en=title,
        title_ar=None,
        attributes=attributes,
        price=None if price is None else Decimal(str(price)),
        category_id=leaf,
        supplier_id=shop or uuid.uuid4(),
        domain="computer-hardware",
        part_number=None,
    )


def fires(name, a, b):
    check = dict(ch.VETOES.checks)[name]
    return check(a, b, LEAVES)


def test_the_department_has_its_own_set_and_electronics_keeps_todays():
    assert vetoes.for_domain("computer-hardware") is ch.VETOES
    assert vetoes.for_domain("electronics").names == ("same_shop", "values", "form", "price")
    # A department without a set of its own gets today's checks, as before sets existed.
    assert vetoes.for_domain("tools") is vetoes.ELECTRONICS
    assert vetoes.for_domain(None) is vetoes.ELECTRONICS
    assert ch.VETOES.same_leaf and ch.VETOES.codes and ch.VETOES.excluded
    assert "values" not in ch.VETOES.names  # electronics' value veto is not shared


# --- colour (ruling 1) -------------------------------------------------------------------------


def test_a_named_colour_against_none_is_a_difference_and_none_means_black():
    plain = item("Zento ZX750 750W 80 Plus Gold Fully Modular Power Supply", "power-supplies")
    white = item("Zento ZX750 750W 80 Plus Gold Fully Modular Power Supply White", "power-supplies")
    black = item("Zento ZX750 Black 750W 80 Plus Gold Power Supply", "power-supplies")
    assert fires("colour", plain, white)
    assert not fires("colour", plain, black)
    assert fires("colour", white, black)
    assert not fires("colour", white, item("Zento ZX750 White Edition 750W PSU", "power-supplies"))


def test_words_that_are_not_the_products_colour_are_not_read_as_one():
    # switch types, backlights, efficiency ratings, a maker's product line
    a = item("Acme K90 Mechanical Keyboard Red Switches White LED", "keyboards")
    b = item("Acme K90 Mechanical Keyboard", "keyboards")
    assert not fires("colour", a, b)
    psu = item("Zento ZX850 850W 80 Plus Silver Power Supply", "power-supplies")
    assert not fires("colour", psu, item("Zento ZX850 850W Power Supply", "power-supplies"))
    ssd = item("WD Blue SN9000 1TB NVMe SSD", "ssds")
    assert not fires("colour", ssd, item("Western Digital SN9000 1TB NVMe SSD", "ssds"))


def test_a_model_codes_white_suffix_is_white():
    assert fires(
        "colour", item("Acme K552-W Keyboard", "keyboards"), item("Acme K552 Keyboard", "keyboards")
    )
    spaced = item("Acme FROST E1-410 WH ARGB CPU Cooler", "cpu-coolers")
    assert fires("colour", spaced, item("Acme FROST E1-410 ARGB CPU Cooler", "cpu-coolers"))
    # a wattage and "W/O" are not a colour
    psu = item("Acme ZX1000 1000 W Gold Power Supply", "power-supplies")
    assert not fires("colour", psu, item("Acme ZX1000 1000W Gold Power Supply", "power-supplies"))
    assert not fires(
        "colour", item("Acme NV9 2TB W/O Heatsink", "ssds"), item("Acme NV9 2TB", "ssds")
    )


def test_a_laptops_or_desktops_unnamed_colour_is_unknown():
    # owner, 2026-12-15: silence is unknown for laptops and pre-built desktops only
    silver = item('Acme Book 15 i7-13700H 16GB 512GB 15.6" Silver Laptop', "laptops")
    plain = item('Acme Book 15 i7-13700H 16GB 512GB 15.6" Laptop', "laptops")
    assert not fires("colour", silver, plain)
    assert fires("colour", silver, item("Acme Book 15 i7-13700H Grey Laptop", "laptops"))
    tower = item("Acme Tower R5 RTX 5060 White Gaming PC", "desktops")
    assert not fires("colour", tower, item("Acme Tower R5 RTX 5060 Gaming PC", "desktops"))
    # everywhere else no colour named is still black
    case = item("Acme Wave 500 White Mid Tower Case", "pc-cases")
    assert fires("colour", case, item("Acme Wave 500 Mid Tower Case", "pc-cases"))


def test_a_white_edition_named_by_a_word_is_white():
    ice = item("Acme Elite P1000W 80+ Platinum ICE Fully Modular", "power-supplies")
    plain = item("Acme Elite P1000W 80+ Platinum Fully Modular", "power-supplies")
    assert fires("colour", ice, plain)
    snow = item("Acme Ripper 3 Snow Wireless Mouse", "mice")
    assert fires("colour", snow, item("Acme Ripper 3 Wireless Mouse", "mice"))
    assert not fires("colour", ice, item("Acme Elite P1000W White Platinum", "power-supplies"))
    # an Intel generation is not an edition; "Frost" alone may be a model's name
    lake = item("Acme NUC Core i5 Ice Lake Mini PC", "mini-pcs")
    assert not fires("colour", lake, item("Acme NUC Core i5 Mini PC", "mini-pcs"))
    frost = item("Acme Frost 240 Liquid Cooler", "cpu-coolers")
    assert not fires("colour", frost, item("Acme Frost 240 Liquid Cooler Black", "cpu-coolers"))


def test_a_makers_colour_name_is_read_in_its_family():
    rose = item("Acme Cam 100 Full HD Webcam (Rose)", "webcams-streaming")
    graphite = item("Acme Cam 100 Full HD Webcam - Graphite", "webcams-streaming")
    assert fires("colour", rose, graphite)
    # graphite is the maker's black: never apart from black or from no colour named
    assert not fires("colour", graphite, item("Acme Cam 100 Full HD Webcam", "webcams-streaming"))
    assert not fires("colour", graphite, item("Acme Cam 100 Webcam Black", "webcams-streaming"))
    lilac = item("Acme H7 Wireless Headset (Lilac)", "headsets")
    assert fires("colour", lilac, item("Acme H7 Wireless Headset", "headsets"))
    assert not fires("colour", lilac, item("Acme H7 Lavender Wireless Headset", "headsets"))
    mint = item("Acme M2 Silent Mouse Mint", "mice")
    assert fires("colour", mint, item("Acme M2 Silent Mouse White", "mice"))


def test_a_colour_name_in_a_switch_or_a_product_line_is_not_the_colour():
    pink_switch = item("Acme K104 Keyboard KTT Rose Pink Switches", "keyboards")
    assert not fires("colour", pink_switch, item("Acme K104 Keyboard", "keyboards"))
    red_linear = item("Acme K70 RGB Red Linear Switches Mechanical Keyboard", "keyboards")
    assert not fires("colour", red_linear, item("Acme K70 RGB Mechanical Keyboard", "keyboards"))
    series = item("Acme Graphite Series 760T White Full Tower Case", "pc-cases")
    assert ch.facts(series).colours == {"white"}


def test_arctic_names_a_white_edition_but_not_the_maker_arctic():
    arctic = item("Acme Q4 Digital Arctic ARGB Air CPU Cooler", "cpu-coolers")
    assert fires("colour", arctic, item("Acme Q4 Digital ARGB Air CPU Cooler", "cpu-coolers"))
    assert not fires("colour", arctic, item("Acme Q4 Digital White CPU Cooler", "cpu-coolers"))
    maker = item("Arctic Freezer 36 CPU Cooler", "cpu-coolers")
    assert ch.facts(maker).colours == frozenset()
    assert ch.facts(item("Acme Liquid Arctic Freezer 240", "cpu-coolers")).colours == frozenset()
    assert ch.facts(item("Acme 300 Arctic Grey Wireless Mouse", "mice")).colours == {"grey"}
    # a fan model in a case's list of included fans is not the case's colour
    fans = item("Acme Tower 4 ARGB FANS, 4PCS Q20A Arctic & Fan Control", "pc-cases")
    assert ch.facts(fans).colours == frozenset()


def test_one_colour_named_in_more_words_on_one_side_is_one_colour():
    coded = item("Acme Swift PG27-W Gaming Monitor", "monitors")
    worded = item("Acme Swift PG27 W 27 Inch OLED Silver White Gaming Monitor", "monitors")
    assert not fires("colour", coded, worded)
    assert fires("colour", worded, item("Acme Swift PG27 Black", "monitors"))


# --- packaging (ruling 2) ----------------------------------------------------------------------


def test_a_boxed_cpu_is_not_a_tray_one_and_tray_is_mpk():
    box = item("Intel Core i5-12400F Desktop Processor Box", "processors")
    tray = item("Intel Core i5-12400F Processor Tray", "processors")
    mpk = item("Intel Core i5-12400F Processor (MPK)", "processors")
    silent = item("Intel Core i5-12400F 2.5 GHz LGA 1700", "processors")
    assert fires("packaging", box, tray)
    assert not fires("packaging", tray, mpk)
    assert not fires("packaging", box, silent) and not fires("packaging", tray, silent)


def test_packaging_is_read_from_the_makers_box_and_tray_codes():
    boxed_by_code = item("Intel Core i3-14100 Processor", "processors", sku="BX8071514100")
    tray_by_code = item("Intel Core i3 14100 4.7 GHz", "processors", sku="CM8071505092206")
    assert fires("packaging", boxed_by_code, tray_by_code)
    amd_box = item("AMD Ryzen 7 7700X Processor", "processors", sku="100-100000591WOF")
    amd_tray = item("AMD Ryzen 7 7700X Tray", "processors")
    assert fires("packaging", amd_box, amd_tray)


def test_packaging_is_only_a_cpus():
    a = item("Zento V4 600W 80+ White Tray Power Supply", "power-supplies")
    b = item("Zento V4 600W Power Supply Box", "power-supplies")
    assert not fires("packaging", a, b)


# --- several variants on one page (ruling 3) ---------------------------------------------------


def test_a_listing_selling_several_options_is_kept_out():
    multi = item("Acme Wave 500 Mid Tower Case", "pc-cases", options={"Color": ["Black", "White"]})
    variants = item("Acme NV9 NVMe SSD", "ssds", variants=[{"title": "1TB"}, {"title": "2TB"}])
    one_option = item("Acme RAM 16GB", "memory", options={"Type": ["Desktop"]})
    assert ch.excluded(multi, LEAVES) and ch.excluded(variants, LEAVES)
    assert not ch.excluded(one_option, LEAVES)
    assert ch.excluded(item("Acme NV9 NVMe SSD 1TB - 2TB", "ssds"), LEAVES)
    assert ch.excluded(item("Acme Mouse M5 Black/White", "mice"), LEAVES)
    assert fires("multi_variant", multi, item("Acme Wave 500 Mid Tower Case", "pc-cases"))


def test_a_laptop_title_listing_ram_and_storage_is_not_several_capacities():
    laptop = item("Acme Book 15 – RTX 4060 8GB – 16GB DDR5 – 512GB SSD", "laptops")
    assert not ch.excluded(laptop, LEAVES)


# --- bundles (ruling 4) ------------------------------------------------------------------------


def test_a_bundle_is_not_the_item_alone():
    alone = item("Acme Ryzen-style CPU 7600X Processor", "processors")
    assert fires("bundle", alone, item("Acme CPU 7600X Processor with Cooler", "processors"))
    assert fires("bundle", item("Acme RTX 5070 12GB + Free Game Code", "graphics-cards"),
                 item("Acme RTX 5070 12GB", "graphics-cards"))  # fmt: skip
    case_psu = item("Acme DK43 Mesh Case With GX750 750W 80 Plus Bronze", "pc-cases")
    assert fires("bundle", case_psu, item("Acme DK43 Glass Case", "pc-cases"))
    # a case's own fans are part of it, not a bundle
    fans = item("Acme Aero XL Full Tower Case with 4 Free RGB Fan", "pc-cases")
    assert not fires("bundle", fans, item("Acme Aero XL RGB Mid Tower Case", "pc-cases"))


# --- laptop SKUs (ruling 5) --------------------------------------------------------------------


def test_two_laptop_skus_with_the_same_specifications_are_two_products():
    a = item('Acme Pro 15IRX10 (83JE00WVED) i7-14700HX RTX 5060 8GB 15.6"', "laptops")
    b = item("Acme Pro 15IRX10 i7-14700HX RTX 5060 8GB 16GB 512GB", "laptops", sku="83JE00YLPS")
    same = item("ACME PRO 15IRX10 83JE00WVED Core i7-14700HX 16GB", "laptops")
    silent = item("Acme Pro 15IRX10 i7-14700HX 16GB DDR5", "laptops", sku="2713692010")
    assert fires("laptop_sku", a, b)
    assert not fires("laptop_sku", a, same)
    assert not fires("laptop_sku", a, silent)  # no maker code on one side: unknown
    assert not fires("laptop_sku", item("Acme 15-fa1039ne Laptop", "laptops"),
                     item("Acme Victus 15 FA1039NE i7", "laptops"))  # fmt: skip


def test_a_cpu_model_or_a_series_the_other_title_spells_is_not_a_laptop_sku():
    a = item("Acme 250 G7 197R2EA Intel Core i3-1005G1 4GB 1TB 15.6 Laptop", "laptops")
    b = item("Acme 250 G7 i3 4GB 1TB Laptop", "laptops", model="ACME 250 G7")
    assert "I31005G1" not in ch._laptop_codes(a)
    assert not fires("laptop_sku", a, b)
    c = item("Acme 250 G7 6MQ82EA i3-1005G1 4GB 1TB Laptop", "laptops")
    assert fires("laptop_sku", a, c)  # two maker SKUs of one series
    # title words glued into a code are not a SKU; a maker's name glued in front is dropped
    glued = item("Acme G6X 9KG Laptop (16GB DDR5-4800, 16-inch 165Hz-Gunmetal Gray)", "laptops")
    assert not {c for c in ch._laptop_codes(glued) if "HZ" in c or "DDR" in c}
    asus = item("ASUS X1504VA-BQ4615W Core 5 Laptop", "laptops", model="ASUS X1504VA-BQ4615W")
    assert "X1504VABQ4615W" in ch._laptop_codes(asus)
    other = item("Asus Vivobook 15 X1504VA-NJ067W i7", "laptops")
    assert fires("laptop_sku", asus, other)


# --- plugs (ruling 6) --------------------------------------------------------------------------


def test_a_uk_plug_is_not_an_eu_one_and_an_unstated_plug_is_either():
    uk = item("Acme CX650 650W Power Supply UK", "power-supplies", sku="CP-9020278-UK")
    eu = item("Acme CX650 650W Power Supply – EU Plug", "power-supplies")
    plain = item("Acme CX650 650W 80 Plus Bronze Power Supply", "power-supplies")
    assert fires("plug", uk, eu)
    assert not fires("plug", uk, plain)
    assert fires("plug", uk, item("Acme CX650 650W PSU", "power-supplies", sku="CP-9020278-EU"))


# --- the variants a PC shop sells apart --------------------------------------------------------


def test_capacity_and_vram_in_gb_and_tb():
    assert fires(
        "capacity", item("Acme NV9 1TB NVMe SSD", "ssds"), item("Acme NV9 2TB NVMe", "ssds")
    )
    assert not fires("capacity", item("Acme NV9 1TB NVMe", "ssds"), item("Acme NV9 1000GB", "ssds"))
    assert fires("capacity", item("Acme RTX 5060 Ti 16GB GDDR7", "graphics-cards"),
                 item("Acme RTX 5060 Ti 8G Graphics Card", "graphics-cards"))  # fmt: skip
    # "2.4G" wireless is not a capacity; a motherboard's "up to 128GB" is not its own
    assert not fires("capacity", item("Acme M5 2.4G Wireless Mouse", "mice"),
                     item("Acme M5 Wireless Mouse", "mice"))  # fmt: skip
    assert not fires("capacity", item("Acme B760M DDR5 up to 192GB", "motherboards"),
                     item("Acme B760M DDR5 128GB max", "motherboards"))  # fmt: skip


def test_a_laptops_ram_and_storage_are_compared_apart():
    a = item("Acme Book i7 16GB RAM 512GB SSD RTX 4060 8GB", "laptops")
    assert not fires("capacity", a, item("Acme Book i7 16GB 512GB", "laptops"))
    assert fires("capacity", a, item("Acme Book i7 24GB 512GB", "laptops"))
    assert fires("capacity", a, item("Acme Book i7 16GB 1TB SSD", "laptops"))


def test_a_memory_kits_layout():
    two = item("Acme Fury 32GB (2x16GB) DDR5 6000MHz", "memory")
    assert fires(
        "kit",
        item("Acme Fury 16GB (2x8GB) DDR5", "memory"),
        item("Acme Fury 16GB (1x16GB) DDR5", "memory"),
    )
    assert not fires("kit", two, item("Acme Fury 32GB (16x2) DDR5", "memory"))  # written backwards
    assert not fires("kit", two, item("Acme Fury 32GB DDR5 6000MHz", "memory"))


def test_memory_speed_and_latency():
    a = item("Acme Ares 32GB DDR5 6000MHz CL30", "memory")
    assert fires("memory_speed", a, item("Acme Ares 32GB DDR5 5600MT/s CL30", "memory"))
    assert fires("memory_speed", a, item("Acme Ares 32GB DDR5 6000MHz CL36", "memory"))
    assert not fires("memory_speed", a, item("Acme Ares 32GB DDR5 6000 MT/s", "memory"))


def test_wattage():
    assert fires("wattage", item("Acme Edge 850W Platinum PSU", "power-supplies"),
                 item("Acme Edge 1300W Platinum PSU", "power-supplies"))  # fmt: skip
    assert not fires("wattage", item("Acme Edge 850W PSU", "power-supplies"),
                     item("Acme Edge 850 Watt PSU", "power-supplies"))  # fmt: skip


def test_screen_sizes_a_shop_rounds_are_one_size_and_refresh_rates_differ():
    a = item("Acme MP225 21.5 Inch 100Hz IPS Monitor", "monitors")
    assert not fires("screen", a, item('Acme MP225 22" 100 Hz Monitor', "monitors"))
    assert not fires(
        "screen",
        item("Acme 24G5 23.8″ 260Hz", "monitors"),
        item("Acme 24G5 24 Inch 260Hz", "monitors"),
    )
    assert fires(
        "screen",
        item("Acme R32 31.5 Inch 180Hz", "monitors"),
        item("Acme R27 27-inch 180Hz", "monitors"),
    )
    assert fires("screen", a, item("Acme MP225 21.5 Inch 75Hz Monitor", "monitors"))


def test_clock_speeds_in_ghz_are_not_compared():
    base = item("Acme Ryzen 9 7900X 12-Core 4.7 GHz AM5 Processor", "processors")
    boost = item("Acme Ryzen 9 7900X 5.6 GHz Max Boost", "processors")
    assert ch.VETOES.first(base, boost, LEAVES) is None


def test_ddr_generation():
    assert fires(
        "ddr",
        item("Acme PRIME B760M-K D4", "motherboards"),
        item("Acme Prime B760M-K DDR5", "motherboards"),
    )
    assert not fires(
        "ddr", item("Acme B760 DS3H", "motherboards"), item("Acme B760 DS3H DDR5", "motherboards")
    )
    # a graphics card's GDDR is not a DDR generation
    assert not fires(
        "ddr",
        item("Acme RTX 4070 12GB GDDR6X", "graphics-cards"),
        item("Acme RTX 4070 DDR5", "graphics-cards"),
    )


def test_the_model_numbers_suffix():
    assert fires("model_suffix", item("Intel Core Ultra 5 225 Processor", "processors"),
                 item("Intel Core Ultra 5 225F Processor", "processors"))  # fmt: skip
    assert fires(
        "model_suffix", item("Acme i7-14700K", "processors"), item("Acme i7-14700KF", "processors")
    )
    assert fires("model_suffix", item("Acme RTX 4070 SUPER 12GB", "graphics-cards"),
                 item("Acme RTX 4070 12GB Twin", "graphics-cards"))  # fmt: skip
    assert fires(
        "model_suffix",
        item("Acme RX 9070 XT 16GB", "graphics-cards"),
        item("Acme RX 9070 16GB", "graphics-cards"),
    )
    assert not fires(
        "model_suffix",
        item("Acme RTX 4060 Ti 8GB", "graphics-cards"),
        item("Acme RTX4060TI 8G", "graphics-cards"),
    )
    assert not fires(
        "model_suffix", item("Acme NM610PRO 1TB", "ssds"), item("Acme NM610 PRO 1TB", "ssds")
    )
    assert fires(
        "model_suffix",
        item("Acme B650 E Wifi", "motherboards"),
        item("Acme B650-F WIFI", "motherboards"),
    )
    # a number with its unit is a value, not a model
    assert not fires(
        "model_suffix", item("Acme 3200MHz 16GB", "memory"), item("Acme 3200 MHz", "memory")
    )
    # a suffix word before the model reads either way
    pre = item("Acme Draconic Pro K530 RGB Wireless Keyboard", "keyboards")
    assert not fires("model_suffix", pre, item("Acme K530 Pro Draconic RGB Keyboard", "keyboards"))
    assert not fires(
        "model_suffix",
        item("Acme PRO B650-P WIFI", "motherboards"),
        item("Acme B650-P WIFI", "motherboards"),
    )
    assert fires("model_suffix", pre, item("Acme K530 Max Keyboard", "keyboards"))


def test_a_different_processor_or_graphics_chip():
    assert fires("chip", item("Intel Core i5-12400F Processor", "processors"),
                 item("Intel Core i5-12600 3.3 GHz LGA 1700", "processors"))  # fmt: skip
    assert not fires("chip", item("Intel Core i5 12400F Tray", "processors"),
                     item("Intel Core i5-12400F 6 Cores", "processors"))  # fmt: skip
    assert fires(
        "chip",
        item("Acme RTX 4060 Ti 8GB", "graphics-cards"),
        item("Acme RTX 4070 12GB", "graphics-cards"),
    )
    laptop = item("Acme Book i7-13700H RTX 4060 16GB", "laptops")
    assert fires("chip", laptop, item("Acme Book i7-13700H RTX 4050 16GB", "laptops"))
    assert fires("chip", laptop, item("Acme Book i5-13500H RTX 4060 16GB", "laptops"))
    # a motherboard names the chips it supports, not its own
    assert not fires("chip", item("Acme B760M for i5 12400", "motherboards"),
                     item("Acme B760M for i7 14700", "motherboards"))  # fmt: skip


def test_variant_markers():
    assert fires("variant_marker", item("Acme K501L ARGB Mid Tower Case", "pc-cases"),
                 item("Acme K501L RGB Mid Tower Case", "pc-cases"))  # fmt: skip
    assert not fires(
        "variant_marker",
        item("Acme K501L ARGB Case", "pc-cases"),
        item("Acme K501L Case", "pc-cases"),
    )
    assert fires(
        "variant_marker",
        item("Acme Elite 600W V3", "power-supplies"),
        item("Acme Elite V4 600W", "power-supplies"),
    )
    assert fires(
        "variant_marker",
        item("Acme NV9 1TB SSD with Heatsink", "ssds"),
        item("Acme NV9 1TB No Heatsink", "ssds"),
    )
    assert fires("variant_marker", item("Acme RTX 4060 Ti Ventus 3X 8G", "graphics-cards"),
                 item("Acme RTX 4060 Ti Ventus 2X 8GB", "graphics-cards"))  # fmt: skip
    # a case's "4x RGB fans" is not a graphics card's fan count
    assert not fires(
        "variant_marker",
        item("Acme GC2 Case 4x RGB Fans", "pc-cases"),
        item("Acme GC2 Case 3x Fans", "pc-cases"),
    )
    # a cooler sold with its VRM fan is not the plain one
    vrm = item("Acme Atmos II VRM 360mm ARGB AIO Liquid Cooler", "cpu-coolers")
    assert fires(
        "variant_marker", vrm, item("Acme Atmos II 360mm ARGB AIO Liquid Cooler", "cpu-coolers")
    )
    assert not fires("variant_marker", item("Acme B850 14+2 VRM Motherboard", "motherboards"),
                     item("Acme B850 Motherboard", "motherboards"))  # fmt: skip
    # a graphics card's OC version is not the plain card, even when one title is silent
    # (owner, 2026-12-16); both naming it, in any spelling, is the same card
    assert fires("variant_marker", item("Acme TUF RTX 5070 Ti OC Gaming 16GB", "graphics-cards"),
                 item("Acme TUF Gaming RTX 5070 Ti 16GB", "graphics-cards"))  # fmt: skip
    assert fires("variant_marker", item("Acme Dual RTX 3060 12GB", "graphics-cards"),
                 item("Acme Dual RTX 3060 12GB Overclocked", "graphics-cards"))  # fmt: skip
    assert not fires("variant_marker", item("Acme Dual RTX 3050 OC 6GB", "graphics-cards"),
                     item("Acme Dual RTX 3050 OC Edition 6GB", "graphics-cards"))  # fmt: skip
    assert not fires("variant_marker", item("Acme RTX 4070 OC 12GB", "graphics-cards"),
                     item("Acme RTX4070-O12G Gaming", "graphics-cards"))  # fmt: skip
    # elsewhere "OC" is not this check's (a PSU's "165Hz (OC)" monitor, a case)
    assert not fires("variant_marker", item("Acme VG240 24 Inch 165Hz (OC)", "monitors"),
                     item("Acme VG240 24 Inch 165Hz", "monitors"))  # fmt: skip


def test_prices_are_compared_only_when_both_look_real():
    card = item("Acme RTX 5070 12GB", "graphics-cards", price=41999)
    assert not fires("price", card, item("Acme RTX 5070 12GB OC", "graphics-cards", price=11))
    assert fires("price", card, item("Acme RTX 5070 12GB", "graphics-cards", price=9000))
    assert not fires("price", card, item("Acme RTX 5070 12GB", "graphics-cards", price=15000))
    assert not fires("price", card, item("Acme RTX 5070 12GB", "graphics-cards"))


# --- candidates from codes ---------------------------------------------------------------------


def test_strong_codes_and_valid_eans_are_candidate_sources():
    a = item("Acme Vengeance 64GB (2 x 32GB) DDR5 CMK64GX5M2D6000Z40", "memory")
    assert "CMK64GX5M2D6000Z40" in ch.codes(a)
    with_ean = item("Acme NV9 1TB", "ssds", sku="4006381333931")  # a valid check digit
    assert "EAN:4006381333931" in ch.codes(with_ean)
    # a shop's own number, an Amazon code and a spec value are not codes
    assert ch.codes(item("Acme NV9 1TB", "ssds", sku="4006381333932")) == frozenset()
    assert ch.codes(item("Acme NV9 1TB", "ssds", sku="XYZ-AMZ-B09642D4VK")) == frozenset()
    assert ch.codes(item("Acme NV9 1TB", "ssds", sku="16GB")) == frozenset()


@pytest.mark.parametrize("name", ch.VETOES.names)
def test_every_check_lets_an_identical_pair_through(name):
    title = "Acme ZX750 750W 80 Plus Gold Power Supply"
    if name == "same_shop":
        return
    assert not fires(
        name, item(title, "power-supplies", price=4000), item(title, "power-supplies", price=4100)
    )

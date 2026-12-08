"""The domain seam.

Phase 1 of the domain generalization: electronics moved behind a profile with no
behaviour change. These tests pin the two things that would silently break —
electronics resolving exactly as before, and a listing taking its domain from its
category rather than from its supplier.

The supplier-level domain is only a fallback. Keying off it would put gaskets and
microcontrollers in the same taxonomy the first time a marketplace spans
verticals, which is precisely the case that motivated this work.
"""

from __future__ import annotations

import pytest
from makhzan_schemas.contracts import RawItem
from makhzan_schemas.db import SessionLocal
from makhzan_schemas.domains import DEFAULT_DOMAIN, PROFILES, DomainProfile, get_profile
from makhzan_schemas.enums import SourceType
from makhzan_schemas.models import Category, Listing
from sqlalchemy import select
from worker.pipeline import run_source
from worker.sources.base import Page, SourceAdapter, SupplierInfo

TEST_DOMAIN = "testvertical"


@pytest.fixture
def other_domain():
    """A second vertical, registered for the duration of one test."""
    profile = DomainProfile(
        slug=TEST_DOMAIN,
        name_en="Test Vertical",
        name_ar="قطاع اختباري",
        taxonomy=[("widgets", "Widgets", "ودجات", None), ("tools", "Tools", "أدوات", None)],
        category_rules=[("widgets", ["widget"]), ("tools", ["spanner"])],
    )
    PROFILES[TEST_DOMAIN] = profile
    yield profile
    PROFILES.pop(TEST_DOMAIN, None)


class OneItemAdapter(SourceAdapter):
    source_type = SourceType.SCRAPED
    polite_delay = 0

    def __init__(self, source_id, domain, title):
        self.source_id = source_id
        self.supplier = SupplierInfo(slug=source_id, name=source_id, domain=domain)
        self._title = title

    async def fetch_page(self, partition: str, page: int) -> Page:
        return Page(
            [
                RawItem(
                    source=self.source_id,
                    external_id="x1",
                    title=self._title,
                    price_text="10 EGP",
                    availability_text="In stock",
                )
            ],
            has_more=False,
        )


async def _only_listing(source_id):
    async with SessionLocal() as s:
        return (await s.execute(select(Listing).where(Listing.source == source_id))).scalar_one()


def test_electronics_is_the_default_domain():
    assert DEFAULT_DOMAIN == "electronics"
    assert get_profile(None).slug == "electronics"
    assert get_profile("nonsense-vertical").slug == "electronics"


def test_electronics_profile_still_resolves_known_categories():
    """Verbatim extraction: these mappings must not drift."""
    electronics = get_profile("electronics")
    assert electronics.resolve_category_slug(None, "10k ohm resistor") == "resistors"
    assert electronics.resolve_category_slug(None, "ESP32 DevKit board") == "dev-boards"
    assert electronics.resolve_category_slug(["Capacitors"], "unrelated") == "capacitors"
    # "led" must not fire inside "assembled"
    assert electronics.resolve_category_slug(None, "assembled enclosure") != "leds"


@pytest.mark.parametrize(
    ("tags", "title", "expected"),
    [
        # A shop tag naming two leaves at once; the title decides.
        (["3D Printer Filament"], "PLA Filament 1.75mm 1Kg Roll for 3D Printer", "filament"),
        (["3D Printer Filament"], "Extrusion Nozzle for 3D Printer (0.4)", "printer-parts"),
        (
            ["3D Printer Filament"],
            "CREALITY Ender-3 V2 3D Printer 220 x 220 x 250mm",
            "printers-3d",
        ),
        # Something sold "for 3D Printer" is not a printer.
        (None, "Anodized Aluminum Heated Bed Plate For 3D Printer", "printer-parts"),
        (None, "ESUN PETG 3D Filament 1.75mm 1Kg Roll for 3D Printer", "filament"),
        # "resin" is a filament word, but not in front of "printer".
        (None, "ELEGOO Mars 5 Ultra 9K Resin 3D Printer", "printers-3d"),
        (None, "Standard Resin V2.0 405nm 1Kg", "filament"),
        (None, "Flashforge Adventurer 5M 3D Printer", "printers-3d"),
    ],
)
def test_filament_and_printer_parts_win_over_a_printer_they_fit(tags, title, expected):
    assert get_profile("electronics").resolve_category_slug(tags, title) == expected


@pytest.mark.parametrize(
    "title",
    ["Steel V-Slot Gantry Plate", "Linear Shaft Chrome Plated 8mm", "Plastic Gear Set 61PCS"],
)
def test_short_filament_names_are_whole_words(title):
    """As prefixes, "pla" and "abs" filed plates, plating and plastic as filament."""
    assert get_profile("electronics").resolve_category_slug(None, title) != "filament"


@pytest.mark.parametrize("title", ["PLA+ Filament 1.75mm", "eSUN ABS+ 1.75mm 1kg", "PLA 1kg"])
def test_short_filament_names_still_match_the_material(title):
    assert get_profile("electronics").resolve_category_slug(None, title) == "filament"


@pytest.mark.parametrize(
    ("tags", "title", "expected"),
    [
        (None, "OV7670 Camera Module", "cameras"),
        (None, "USB Webcam 1080p Full HD", "cameras"),
        # A camera that connects over Wi-Fi is a camera, not a wireless module.
        (None, "Outdoor Smart Wi-Fi Camera, Sound and Light", "cameras"),
        (None, "WIFI Endoscope 5.5mm Industrial", "cameras"),
        (["AI Machine Vision"], "Depth Kit with PoE, IP67", "cameras"),
        # A camera board is still a board.
        (None, "ESP32-CAM Development Board with OV2640 Camera", "dev-boards"),
        # A thermal camera is a test instrument; "thermal" alone said cooling.
        (None, "Infrared Rapid Thermal Camera", "measurement"),
    ],
)
def test_cameras_and_imaging(tags, title, expected):
    assert get_profile("electronics").resolve_category_slug(tags, title) == expected


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # Things merely *for* a camera keep the leaf they had before.
        ("Camera Battery LP-E6", "batteries"),
        ("Camera Battery Charger NP-F550", "batteries"),
        ("CCTV Camera Power Adapter 12V", "power-supplies"),
        ("IP Camera Power Supply", "power-supplies"),
        ("Pan Tilt Camera Mount for SG90 Servo", "servos"),
        ("Camera Tripod Screw", "mechanical"),
        ("Camera Slider Motorized", "motors"),
        ("Security Camera Cable BNC", None),
        ("Webcam Cover Slider", None),
        ("Camera Housing", None),
        ("Camera Flash Trigger", None),
        ("Machine Vision Light Ring", None),
        # "X for camera with Y" is an X, not a camera sold with Y.
        ("Lens Cap for Camera with 1/4 Thread", None),
        ("Battery Pack for Camera with USB-C", "batteries"),
        ("12V Power Adapter for CCTV Camera with DC jack", "power-supplies"),
        ("Mount for Camera with Pan Tilt Servo", "servos"),
        ("Power Adapter for Camera with 12V", "power-supplies"),
        ("Tripod screw for camera with 1/4 thread", "mechanical"),
        # "for <up to four words> camera", not a fixed list of camera kinds.
        ("Mount for Action Camera with Screw", "mechanical"),
        ("Battery for Action Camera with Charger", "batteries"),
        ("Hard Case for Dash Cam", None),
        ("Waterproof Case for GoPro Camera", None),
        ("Battery for Canon Camera", "batteries"),
        ("Tripod for Smartphones and Mirrorless Cameras", None),
        ("USB Data Cable Compatible with Canon, Nikon and Sony Cameras", None),
        # Either word order, and plurals.
        ("Rechargeable Sony Cameras Battery 7.4V", "batteries"),
        ("Camera Mounts", None),
        ("Camera Brackets 2 pcs", "mechanical"),
        ("Camera Holders", None),
        ("Camera Housings", None),
        ("Camera Pole Mount", None),
        ("Camera Wall Bracket", "mechanical"),
        ("Light and Camera Clip Mount", None),
        ("DSLR Camera Quick Release Bracket", "mechanical"),
        ("Camera Charging Cable USB", None),
        ("Camera Power Bank", None),
        ("Camera Pan Tilt Servo Mount", "servos"),
        ("Camera Module with Holder", "modules"),
        ("Camera Cleaning Kit", None),
        ("Camera Flash Speedlite", None),
        ("Camera Backpack", None),
    ],
)
def test_camera_accessories_are_not_cameras(title, expected):
    assert get_profile("electronics").resolve_category_slug(None, title) == expected


@pytest.mark.parametrize(
    "title",
    [
        "IP Camera 1080p PoE",
        "Car Dash Camera Full HD",
        "Dashcam with G-Sensor",
        "OV2640 Camera",
        # The accessory words, in real cameras: a veto is a phrase, not a word.
        "PoE Camera Power over Ethernet",
        "Wireless Camera Battery Powered",
        "Solar Battery Security Camera 4G",
        "IP Camera with Power Adapter",
        "Wall Mount IP Camera",
        "Waterproof Case Camera",
        "USB Camera with 1.5m Cable",
        "Covert Camera Mini",
        "Camera with Flash Memory",
        "Camera Module with Motorized Lens",
        "Endoscope Camera 5mm Semi Rigid Cable 5 Meter",
        # Named first, sold with the accessory: a camera (accepted ambiguity).
        "Camera with Power Adapter Cable",
        "Doorbell Camera Rechargeable Battery",
        "Mini Camera USB Charging 1080P",
        "Dome Camera with Ceiling Mount",
        "Body Worn Camera with Strap Clip",
        "Endoscope Camera 5 Meter Cable Length - Waterproof USB OTG Borescope",
    ],
)
def test_cameras_that_say_so_are_cameras(title):
    """A dash cam is a camera."""
    assert get_profile("electronics").resolve_category_slug(None, title) == "cameras"


def test_a_veto_lets_the_text_fall_through_to_later_rules(other_domain):
    """ "!word" in a rule's keywords stops that rule, not the search."""
    profile = DomainProfile(
        slug="vetotest",
        name_en="Veto",
        name_ar="فيتو",
        category_rules=[("widgets", ["widget", "!spare"]), ("parts", ["spare"])],
    )
    assert profile.resolve_category_slug(None, "Blue widget") == "widgets"
    assert profile.resolve_category_slug(None, "Widget spare spring") == "parts"


@pytest.mark.parametrize(
    "rules",
    [
        [("widgets", ["!spare"])],
        [("widgets", [])],
        [("widgets", ["widget", ""])],
        [("widgets", ["widget", "!"])],
    ],
)
def test_a_rule_with_nothing_to_match_is_refused(rules):
    """An empty pattern matches every text, so such a rule would take the whole
    catalogue; it is an error when the rules are compiled."""
    profile = DomainProfile(slug="emptyrule", name_en="E", name_ar="ف", category_rules=rules)
    with pytest.raises(ValueError, match="widgets"):
        profile.resolve_category_slug(None, "anything")


def test_raspberry_pi_cameras_stay_with_dev_boards():
    """Dev boards come ahead of cameras: a Raspberry Pi camera is filed with the
    Pi, as an ESP32-CAM is with ESP32 (existing policy)."""
    electronics = get_profile("electronics")
    assert electronics.resolve_category_slug(None, "Raspberry Pi Camera Module V3") == "dev-boards"


@pytest.mark.parametrize("domain", sorted(PROFILES))
def test_every_profiles_rules_compile(domain):
    """A rule with nothing to match is refused when compiled; compile them all
    here so a bad rule fails the suite, not the first listing that reaches it."""
    PROFILES[domain].resolve_category_slug(None, "anything")


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        # Shop tags keep the leaf they had before the camera rule.
        (["Camera Accessories"], "accessories"),
        (["Camera Modules"], "modules"),
    ],
)
def test_camera_shop_tags_keep_their_leaf(tags, expected):
    assert get_profile("electronics").resolve_category_slug(tags, None) == expected


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # Accepted ambiguities (see `_FOR_A_CAMERA`): real cameras inference
        # does not file, because the shape is an accessory's. Pinned so that
        # changing them is a decision.
        ("Dash Cam for Car Front and Rear Camera", None),
        ("Dome Camera Ceiling Mount", None),
        ("Bullet Camera Metal Bracket", "mechanical"),
    ],
)
def test_accepted_camera_ambiguities(title, expected):
    assert get_profile("electronics").resolve_category_slug(None, title) == expected


def test_a_closed_part_before_a_gap_is_refused():
    """ "\\b" closes only the last part of "a ... b"; anywhere else it is an error."""
    profile = DomainProfile(
        slug="gapclosed",
        name_en="Gap",
        name_ar="فجوة",
        category_rules=[("parts", [r"for\b ... widget"])],
    )
    with pytest.raises(ValueError, match="last part"):
        profile.resolve_category_slug(None, "anything")


def test_a_gap_keyword_allows_a_few_words_between():
    """ "a ... b" is a, up to four words, then b; whole words at the joins."""
    profile = DomainProfile(
        slug="gaptest",
        name_en="Gap",
        name_ar="فجوة",
        category_rules=[("parts", ["for ... widget"])],
    )
    assert profile.resolve_category_slug(None, "Spring for widget") == "parts"
    assert profile.resolve_category_slug(None, "Spring for the big blue widgets") == "parts"
    assert profile.resolve_category_slug(None, "Spring for one two three four five widget") is None
    assert profile.resolve_category_slug(None, "Spring format widget") is None


def test_a_mixed_security_camera_tag_does_not_file_its_contents_as_cameras():
    """One shop's "Security Camera" tag also holds an RFID card copier and
    barcode modules; only a title that says camera is a camera."""
    electronics = get_profile("electronics")
    assert electronics.resolve_category_slug(["Security Camera"], "RFID Card Copier") is None
    assert (
        electronics.resolve_category_slug(["Devices", "Security Camera"], "Indoor Wi-Fi Camera")
        == "cameras"
    )


@pytest.mark.parametrize(
    ("tags", "title"),
    [
        # Kits name their parts; the kit is what they are.
        (None, "Educational Solar Robot Kit 6 in 1"),
        (None, "Humanoid Robot Kit 17DOF with Servo Motors"),
        (None, "Kids Electric Circuit Kit - 56 Parts DIY STEM Toys"),
        (None, "DIY Wood Traffic Lights - Science Toy"),
        (None, "Digital Logic Design Kit - Faculty of Engineering"),
        (None, "Electronics Kit - Engineering Institute, Spring Term"),
        (["Project Kits"], "Smart City Kit"),
        # Ahead of the parts the kit names.
        (None, "Educational Robot Kit with LED Eyes"),
        # A starter or learning kit is a kit, whatever board it is built on.
        (None, "Arduino Starter Kit UNO R3"),
        (None, "Arduino Learning Kit 36 PCS"),
        # A kit sold soldered, or with a solderless breadboard, is a kit.
        (None, "Electronics Starter Kit (soldered)"),
        (None, "Starter Kit with Solderless Breadboard"),
        # Board bundles named "starter kit" too, by the same policy.
        (None, "ESP32 Starter Kit with Sensors"),
    ],
)
def test_educational_and_robot_kits(tags, title):
    assert get_profile("electronics").resolve_category_slug(tags, title) == "kits"


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # A printer's board set, not a course box.
        ("3D Printer Electronics Kit", "printers-3d"),
        # "kit" alone is never enough.
        ("O-Ring Service Kit NBR-70 (30 Sizes)", None),
        # A soldering iron's starter bundle is not a teaching kit.
        ("Soldering Starter Kit 60W", "soldering"),
        ("Solder Iron Starter Kit", "soldering"),
        ("Solder Starter Kit 60W", "soldering"),
        # Neither "for kids" nor a bare "stem" makes a kit.
        ("Wired Headphones for Kids", None),
        ("Valve Stem Seal Set", None),
    ],
)
def test_kit_alone_does_not_make_a_teaching_kit(title, expected):
    assert get_profile("electronics").resolve_category_slug(None, title) == expected


def test_photography_is_its_own_department():
    """Studio lights and tripods are not electronics accessories. Filled by
    crosswalk only: inference runs under a supplier's default domain, and no
    supplier defaults to photography, so it carries no keyword rules."""
    photography = get_profile("photography")
    assert photography.slug == "photography"
    leaves = {slug for slug, _en, _ar, parent in photography.taxonomy if parent}
    assert leaves == {"photo-lights", "tripods", "camera-bags", "camera-accessories"}
    assert photography.category_rules == []
    electronics = {slug for slug, *_ in get_profile("electronics").taxonomy}
    assert {"cameras", "kits"} <= electronics


def test_electronics_ranks_its_identifier_first():
    assert get_profile("electronics").search_attributes[0] == "part_number"


async def test_listing_takes_domain_from_its_category(other_domain):
    """A category is authoritative: its domain wins, not the supplier's."""
    await run_source("t-widget", OneItemAdapter("t-widget", TEST_DOMAIN, "Blue Widget 5mm"))

    listing = await _only_listing("t-widget")
    assert listing.domain == TEST_DOMAIN
    async with SessionLocal() as s:
        category = (
            await s.execute(select(Category).where(Category.id == listing.category_id))
        ).scalar_one()
    assert (category.domain, category.slug) == (TEST_DOMAIN, "widgets")


async def test_uncategorized_listing_falls_back_to_supplier_domain(other_domain):
    """With nothing to inherit from, the supplier default applies."""
    await run_source("t-unknown", OneItemAdapter("t-unknown", TEST_DOMAIN, "Nothing matches this"))

    listing = await _only_listing("t-unknown")
    assert listing.category_id is None
    assert listing.domain == TEST_DOMAIN


async def test_same_slug_can_exist_in_two_domains(other_domain):
    """Slugs are unique per domain: electronics 'tools' and the test vertical's coexist."""
    await run_source("t-spanner", OneItemAdapter("t-spanner", TEST_DOMAIN, "Ratchet spanner"))

    async with SessionLocal() as s:
        rows = (await s.execute(select(Category).where(Category.slug == "tools"))).scalars().all()
    assert {c.domain for c in rows} == {"electronics", TEST_DOMAIN}


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # Safety Masr's, filed under "work site safety" beside window film.
        ("Lock Out Cable Lockout CBL41", "lockout-tagout"),
        ("Lockout LT03", "lockout-tagout"),
        ("Lock Out Padlock AH12", "lockout-tagout"),
        # A plain padlock is security:locks, never guessed as lockout gear.
        ("Combination Padlock 4 Digit", None),
        ("3M Window Film", None),
        # "lock out" is free at its end; "outdoor" is not lockout gear.
        ("Door Lock Outdoor Waterproof", None),
        ("Price Tag Outdoor", None),
    ],
)
def test_safety_infers_lockout_from_the_title(title, expected):
    assert get_profile("safety").resolve_category_slug(["work site safety"], title) == expected


# Drones & RC. Every title below is a real listing, from the live catalogue
# (2026-12-08) or the 2026-11-26 production copy.
@pytest.mark.parametrize(
    "title",
    [
        # Propellers, by name or by size code.
        "1Pair 1045 10×4.5 Inch CW Propeller CCW Prop For RC Multicopter F450 Quadcopter Black",
        "Foxeer DalProp Cyclone Triblade T5045C Pro Propeller 2 Pair CW+CCW-Crystal Black (MR1502)",
        "Propeller 55mm Pair (CW/CCW) Compatible for Coreless Motor",
        "Propellers 12x3.8 (CW/CCW) (2pcs)",
        "Plastic propeller 8045, length 8″",
        "Plastic Propeller 4 Blades 56mm",
        "T200 Thruster Propeller CCW",
        # ESCs, though they name the motor and connectors they are for.
        "ESC (Speed Controller for Brushless Motor) 30A",
        "Simonk ESC (Speed Controller for Brushless Motor) 30A with T-Type Connector + Motor Connectors",
        "Emax BLHeli Series 30A ESC with Oneshot (Original)",
        "ESC 40A Brushless Speed Controller",
        "Standard 30A BLDC ESC Electronic Speed Controller",
        "Hobbyking HK-30A ESC 2-3S 25-30A",
        "ESC Skywalker 40A V2 UBEC 3-4S",
        "New Rain 160A Waterproof Brushed ESC",
        # Flight controllers and the boards beside them, ahead of dev boards,
        # GPS and power supplies.
        "Pixhawk PX4 2.4.8 32 bit ARM Flight Controller Kit + Holybro Power Module PM07-V2.4",
        "Ublox NEO-7M Flight Controller GPS Module",
        "APM Power Module GM V1.0",
        "PDB-XT60 with BEC 5V and 12V",
        # Radios and RC models.
        "LDARC CT01 Transmitter 8CH Remote Controller with CR1800 8CH Receiver Telemetry for RC Car",
        "LDARC CR1800 2.4GHz 8CH Two-Way O2 Protocol RC Receiver for RC Car",
        "SCX10 II RC Car 313mm Wheelbase Chassis Frame w/Tries for 1/10 AXIAL",
    ],
)
def test_drone_and_rc_parts(title):
    assert get_profile("electronics").resolve_category_slug(None, title) == "drones-rc"


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # The leaf's boundary: a motor or battery made for drones is still one.
        (
            "A2212 1000 KV 13T BLDC Brushless DC Motor for Drone (Pre-Soldered Bullet Connectors)",
            "motors",
        ),
        ("A2212 Brushless Motor 1400KV", "motors"),
        ("Turnigy LD2816A Brushless Outrunner 1350KV 100W", "motors"),
        ("Lithium Polymer Battery 11.1 V 3300 mAH 35C", "batteries"),
        ("TB48S Intelligent Flight Battery for DJI Matrice 600 22.8V 5700mAh", "batteries"),
        # A motor sold with its propellers is the motor.
        ("Coreless Motor 720 with Propeller 55mm (2 Motor + 2 Propeller )", "motors"),
        ("720Mini Coreless Motor, 3.7Vdc, 7x20mm + Propellers Pair (CW – CC)", "motors"),
        (
            "2pcs DC3.7-4.2V 716 7*16MM Micro DIY Helicopter Coreless DC Motor With Propeller",
            "motors",
        ),
        # Fan blades are not propellers; nor is a coupler for one.
        ("Three Blade Plastic Propeller Fan Blade 50mm", "fans-cooling"),
        ("Propeller 3 Blade Plastic 90mm Red | 3-Blade Fan for Small DC Motors", "fans-cooling"),
        ("Coupler For ROV Propeller", "mechanical"),
        # "ESC" that is not a speed controller.
        ("MEAN WELL Power Supply ESC-240-13.5 +13.5VDC 16A", "power-supplies"),
        ("B-G431B-ESC1Discovery kit with STM32G431CB MCU Motor Controller/Driver", "dev-boards"),
        ("Multi Servo Tester 3CH – ESC", "servos"),
        ("T Type plug connector for ESC male +female", "connectors"),
        # A brushless motor controller that is not an RC ESC.
        ("BLDC Brushless Motor Speed Controller DC 5–36V – 15A With Box", "motors"),
    ],
)
def test_the_drone_leafs_boundary(title, expected):
    assert get_profile("electronics").resolve_category_slug(None, title) == expected


@pytest.mark.parametrize(
    "title",
    [
        "Hager ESC Silent Modular Contactor 25–63 A 230V AC | DIN Rail Hum-Free",
        "T200 Thruster with ESC 2-6S",
        "PWM DC Motor Speed Regulator Controller Switch DC (6V-90V) 15A",
        "S500 Gaming Laptop Cooling Pad Stand – 5x Blue Led Fans",
        "Power Supply SMPS 12V 42A With Fan (S-500-12)",
        "Four-axis Flight Control Sensor Electronic Compass Atmospheric Pressure Module",
        "RF Transmitter Receiver Module 433MHz Wireless Link Kit For Arduino",
        "LM1871N Radio Control Receiver/Decoder DIP-18",
        "HyperX Cloud Flight Wireless Gaming Headset",
        "Piher Prop Extendable From 95 To 175 Cm",
        "MQ-5 Methane LPG Liquid Propane Gas Sensor Module",
        "Magnetic Bit 10mm × 45mm, Ceta Form, BT/1045",
        "King Tony - 45 PC. Power Bit Set - 1045MR",
        "Bluetooth Remote Controlled RC Kit",
        "RC Snubber Module Board",
        # Not from the catalogue, which has no boat screw yet: the veto it pins.
        "Brass Boat Propeller 3 Blade",
    ],
)
def test_what_only_looks_like_a_drone_part(title):
    assert get_profile("electronics").resolve_category_slug(None, title) != "drones-rc"


def test_a_mixed_brushless_motor_tag_leaves_motor_and_esc_to_their_titles():
    """Two shops' brushless-motor tags hold ESCs beside the motors. Read as a
    category the tag said "motor" for both; skipped, each title decides."""
    electronics = get_profile("electronics")
    for tag in ("Brushless Motor", "DC Brushless Motors"):
        assert (
            electronics.resolve_category_slug(
                [tag, "Robotics"], "ESC (Speed Controller for Brushless Motor) 30A with Bare Wires"
            )
            == "drones-rc"
        )
        assert (
            electronics.resolve_category_slug([tag], "Brushless Motor 2200KV with Accessories")
            == "motors"
        )
    # A type tag that names drone parts still files by its name.
    assert electronics.resolve_category_slug(["Propellers"], "Nylon 42mm Pair") == "drones-rc"
    # A tag that only says "drone" does not: it holds motors and chargers too.
    assert electronics.resolve_category_slug(["Drone Parts"], "A2212 Brushless Motor") == "motors"


def test_drones_rc_is_a_motors_and_actuators_leaf():
    electronics = get_profile("electronics")
    node = next(n for n in electronics.taxonomy if n[0] == "drones-rc")
    assert node[1:] == ("Drones & RC", "الدرونز والتحكّم عن بُعد", "electromechanical")
    assert "drones-rc" in electronics.leaf_slugs()

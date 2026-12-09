"""The electronics vertical — makhzan's first domain.

Everything here was previously module-level constants in taxonomy.py and
grouping.py. It is unchanged; it just lives behind a profile now so other
verticals can supply their own without forking the pipeline.
"""

from __future__ import annotations

from makhzan_schemas.domains.base import DomainProfile, register_profile
from makhzan_schemas.identifiers import (
    Identifier,
    hyphenated_model_code,
    miniature_bearing,
)
from makhzan_schemas.part_number import extract_part_number


def _part_number(title: str) -> Identifier | None:
    """The component-family and generic MPN extractor, as it always was."""
    found = extract_part_number(title)
    return Identifier(found) if found else None


#: In order: an MPN (LM358, ESP32-WROOM-32, DT830B); a miniature bearing that states
#: its seal, which is digit-led (608ZZ, 623-2RS) and so invisible to the MPN rules; then a
#: hobby-market model code written with a hyphen (DT-830, DSO-153, KY-032), which
#: is family-checked because such a code sometimes names a range (FC-26 male and
#: female) or a printer whose parts are named after it (CR-10).
_IDENTIFIER_RULES = (_part_number, miniature_bearing, hyphenated_model_code)

# --- Taxonomy tree: (slug, name_en, name_ar, parent_slug) ------------------- #
# Parents are browse groups; leaves are what the resolver assigns.
TAXONOMY: list[tuple[str, str, str, str | None]] = [
    # Groups
    ("components", "Components", "المكوّنات", None),
    ("boards-modules", "Boards & Modules", "اللوحات والوحدات", None),
    ("power", "Power", "الطاقة", None),
    ("electromechanical", "Motors & Actuators", "المحرّكات والمشغّلات", None),
    ("printing-cnc", "3D Printing & CNC", "الطباعة ثلاثية الأبعاد و CNC", None),
    ("tools", "Tools & Equipment", "الأدوات والمعدات", None),
    ("prototyping", "Prototyping", "النماذج الأولية", None),
    ("other", "Accessories & Other", "إكسسوارات وأخرى", None),
    # Components
    ("resistors", "Resistors", "المقاومات", "components"),
    ("potentiometers", "Potentiometers", "المقاومات المتغيّرة", "components"),
    ("capacitors", "Capacitors", "المكثّفات", "components"),
    ("inductors", "Inductors & Transformers", "الملفّات والمحوّلات", "components"),
    ("transistors", "Transistors & MOSFETs", "الترانزستورات", "components"),
    ("diodes", "Diodes", "الثنائيات", "components"),
    ("ics", "Integrated Circuits", "الدوائر المتكاملة", "components"),
    ("regulators", "Voltage Regulators", "منظّمات الجهد", "components"),
    ("leds", "LEDs & Optoelectronics", "الليدات والضوئيات", "components"),
    ("crystals", "Crystals & Oscillators", "البلّورات والمذبذبات", "components"),
    ("connectors", "Connectors & Sockets", "الموصّلات والمقابس", "components"),
    ("switches-relays", "Switches & Relays", "المفاتيح والريليهات", "components"),
    ("fuses", "Fuses & Protection", "المصهرات والحماية", "components"),
    ("audio", "Audio", "الصوت", "components"),
    # Boards & modules
    ("dev-boards", "Microcontrollers & Dev Boards", "المتحكّمات ولوحات التطوير", "boards-modules"),
    ("sensors", "Sensors", "الحسّاسات", "boards-modules"),
    ("wireless", "Communication & Wireless", "الاتصالات واللاسلكي", "boards-modules"),
    ("displays", "Displays", "الشاشات", "boards-modules"),
    ("modules", "Modules", "الوحدات", "boards-modules"),
    ("cameras", "Cameras & Imaging", "الكاميرات والتصوير", "boards-modules"),
    # Power
    ("power-supplies", "Power Supplies & Converters", "مصادر الطاقة والمحوّلات", "power"),
    ("batteries", "Batteries & Chargers", "البطاريات والشواحن", "power"),
    ("solar", "Solar", "الطاقة الشمسية", "power"),
    ("fans-cooling", "Fans & Cooling", "المراوح والتبريد", "power"),
    # Electromechanical
    ("motors", "Motors", "المحرّكات", "electromechanical"),
    ("servos", "Servos & Actuators", "السيرفو والمشغّلات", "electromechanical"),
    # Parts made for drones and RC models: propellers, ESCs, flight controllers,
    # frames, RC transmitters and receivers, drone kits. Brushless motors stay in
    # Motors and LiPo packs in Batteries & Chargers: they are general part types,
    # bought for robots, e-bikes and tools as much as for drones.
    ("drones-rc", "Drones & RC", "الدرونز والتحكّم عن بُعد", "electromechanical"),
    # Printing / CNC
    ("printers-3d", "3D Printers", "الطابعات ثلاثية الأبعاد", "printing-cnc"),
    ("filament", "Filament & Resin", "الخامات والراتنج", "printing-cnc"),
    ("printer-parts", "Printer & CNC Parts", "قطع الطابعات و CNC", "printing-cnc"),
    ("mechanical", "Mechanical Parts", "الأجزاء الميكانيكية", "printing-cnc"),
    # Tools
    ("soldering", "Soldering", "أدوات اللحام", "tools"),
    ("hand-tools", "Hand & Repair Tools", "أدوات اليد والإصلاح", "tools"),
    ("measurement", "Measurement & Test", "القياس والاختبار", "tools"),
    # Prototyping
    ("prototyping-supplies", "Breadboards & Wires", "لوحات التجارب والأسلاك", "prototyping"),
    ("kits", "Educational & Robot Kits", "الأطقم التعليمية والروبوتات", "prototyping"),
    # Other
    ("accessories", "Accessories", "إكسسوارات", "other"),
]

#: Vetoes for both camera rules: a title naming something *for* a camera, or
#: compatible with one, whatever stands between ("Battery for Canon Camera",
#: "Tripod for Smartphones and Mirrorless Cameras", "Hard Case for Dash Cam").
#: "a ... b" allows up to four words between (`base.MAX_GAP_WORDS`).
#:
#: Accepted ambiguities, pinned by tests so a change to them is deliberate:
#: - "for ... camera" cannot tell an accessory for a camera from a camera for
#:   a place: "Dash Cam for Car Front and Rear Camera" is not a camera by
#:   inference. "Camera with Power Adapter Cable" is, though it could be a cable.
#: - Without "with", an accessory word after the camera wins: "Dome Camera
#:   Ceiling Mount" and "Bullet Camera Metal Bracket" are not cameras by
#:   inference, while "Dome Camera with Ceiling Mount" is.
#: All of these matter only on an inference miss; a crosswalk decides first.
_FOR_A_CAMERA = [
    "!for ... camera",
    r"!for ... cam\b",
    "!for ... webcam",
    "!for ... dslr",
    "!for ... gopro",
    "!compatible with ... camera",
]

# --- Resolver rules: (leaf_slug, [keywords]) — ORDER = priority, specific first #
# Keywords match at a left word boundary (so "led" doesn't fire inside
# "assembled") against normalized (decoded, lowercased) text. Trailing text is
# free, so "resistor" matches "resistors" — unless the keyword ends in "\b",
# which makes it a whole word: "pla\b" is PLA, not "plate" or "plastic".
#
# A leaf may appear twice when part of its vocabulary must outrank another leaf
# and part must not (see 3D printers below).
CATEGORY_RULES: list[tuple[str, list[str]]] = [
    # Kits name their parts ("Educational Robot Kit with LED Eyes", "Solar Robot
    # Kit", "Arduino Learning Kit"), so the phrases that say a listing *is* a kit
    # come first of all. A starter or learning kit is a kit whatever board it is
    # built on. Never bare "kit" (a mainboard kit, an O-ring service kit, a
    # developer kit), never bare "STEM" (a valve stem seal), and no "for kids"
    # (headphones for kids).
    (
        "kits",
        [
            "educational kit",
            "educational robot",
            "educational toy",
            "stem kit",
            "stem educat",
            "stem learning",
            "stem toy",
            "stem project",
            "stem programming",
            "stem robot",
            "stem electronics",
            "science toy",
            "learning kit",
            "robot kit",
            "robotic kit",
            "robotics kit",
            "robot arm kit",
            "robotic arm kit",
            "project kit",
            "lab kit",
            "logic kit",
            "digital logic design",
        ],
    ),
    # "Starter kit" is a kit too, a board bundle included (an ESP32 or Raspberry
    # Pi starter kit), except a soldering iron's starter bundle ("Soldering
    # Starter Kit", "Solder Iron Starter Kit"). Whole words, so a kit sold
    # "soldered", or with a "solderless" breadboard, is still a kit.
    ("kits", ["starter kit", r"!soldering\b", r"!solder\b"]),
    # Drone and RC parts, this early because their titles name what they plug
    # into: an ESC "for Brushless Motor" with "T-Type Connector", a flight
    # controller "with GPS" or on an STM32, a propeller "for Coreless Motor".
    # A motor or battery made for drones is still a motor or a battery (the
    # leaf's boundary), so none of these rules has a bare "drone",
    # "quadcopter" or "rc": "A2212 Brushless Motor for Drone" stays in Motors.
    # ESCs. Whole word, so not "B-G431B-ESC1" (an ST motor-control kit); not a
    # contactor ("Hager ESC Silent Modular Contactor"), a Mean Well supply
    # named ESC-240, a servo tester with an ESC mode, an underwater thruster
    # sold with its ESC, or a plug "for ESC". "Brushless" only beside "speed
    # controller": a "BLDC Brushless Motor Speed Controller" is an e-bike style
    # driver board, not an RC ESC.
    (
        "drones-rc",
        [
            r"esc\b",
            r"escs\b",
            "blheli",
            "simonk",
            "brushless speed controller",
            "speed controller for brushless",
            "electronic speed controller",
            "!contactor",
            "!power supply",
            "!mean well",
            "!meanwell",
            "!servo tester",
            "!thruster",
            "!for esc",
        ],
    ),
    # Flight controllers and the boards beside them (a power distribution
    # board, "PDB-XT60 with BEC"). "apm" as a word, never the APM32
    # microcontrollers; not "flight control" alone, which also names a
    # gyro/compass sensor board.
    (
        "drones-rc",
        [
            "flight controller",
            "flight control board",
            "pixhawk",
            "ardupilot",
            "betaflight",
            "naza",
            "kk2",
            r"apm\b",
            "cc3d",
            r"pdb\b",
        ],
    ),
    # Propellers, and the bare size codes a pair is sold under ("1045 CW CCW").
    # An ROV thruster's propeller counts ("T200 Thruster Propeller CCW"). Not a
    # fan blade ("Propeller Fan Blade 50mm", "3-Blade Fan for Small DC
    # Motors"), a boat or ship screw, a propeller coupler, or a motor sold with
    # its propellers ("Coreless Motor 720 with Propeller 55mm", "716 Coreless
    # Motor + Propellers Pair"), which stays a motor.
    (
        "drones-rc",
        [
            "propeller",
            r"prop\b",
            r"props\b",
            "1045 cw",
            "1045 ccw",
            "5045 cw",
            "5045 ccw",
            "8045 cw",
            "8045 ccw",
            r"!fan\b",
            "!fan blade",
            r"!boat\b",
            r"!ship\b",
            "!marine",
            "!coupler",
            "!with propeller",
            "!+ propeller",
            "!& propeller",
            "!extendable",
        ],
    ),
    # Frames, kits and radios. A battery, charger or motor "for" a quadcopter
    # or an RC car is still one of those.
    (
        "drones-rc",
        [
            "quadcopter frame",
            "drone frame",
            "multicopter frame",
            "hexacopter frame",
            "quadcopter kit",
            "drone kit",
            r"f450\b",
            r"f550\b",
            "s500 ... frame",
            "zmr250",
            "qav250",
            "flysky",
            "fly sky",
            "fs-i6",
            "frsky",
            "radiolink",
            "rc transmitter",
            "rc receiver",
            "rc car",
            "rc plane",
            "rc airplane",
            "rc helicopter",
            r"!battery\b",
            "!batteries",
            "!lipo",
            "!charger",
            "!motor",
        ],
    ),
    # A brushless motor names the connectors it comes with ("A2212 1000KV
    # Brushless Motor (Pre-Soldered Bullet Connectors)"), so it goes ahead of
    # connectors. Behind the drone rules: an ESC is "for Brushless Motor".
    ("motors", ["brushless motor", "brushless dc motor", "bldc motor", "brushless outrunner"]),
    ("resistors", ["resistor"]),
    ("potentiometers", ["potentiometer", "trimmer", "rheostat"]),
    ("capacitors", ["capacitor"]),
    ("inductors", ["inductor", "transformer", "choke"]),
    ("transistors", ["transistor", "mosfet", "bjt", "igbt"]),
    ("regulators", ["regulator", "ldo"]),
    ("crystals", ["crystal", "oscillator", "resonator"]),
    (
        "displays",
        ["lcd", "tft", "oled", "display", "screen", "lcm", "e-paper", "epaper", "nextion"],
    ),
    ("leds", ["led", "optocoupler", "photodiode", "seven segment", "7-segment"]),
    ("diodes", ["diode", "rectifier", "zener"]),
    ("ics", ["integrated circuit", "74 series", "74hc", "op-amp", "op amp", "opamp", "logic gate"]),
    ("audio", ["microphone", "speaker", "buzzer", "electret", "piezo", "mems mic"]),
    ("connectors", ["connector", "socket", "header", "terminal", "jst", "dupont", "screw block"]),
    (
        "switches-relays",
        ["switch", "relay", "push button", "tactile", "rocker", "keypad", "keyboard"],
    ),
    ("fuses", ["fuse", "varistor", "tvs"]),
    (
        "dev-boards",
        [
            "arduino",
            "esp32",
            "esp8266",
            "esp-",
            "raspberry",
            "microcontroller",
            "development board",
            "dev board",
            "devkit",
            "stm32",
            "nodemcu",
            "microbit",
            "pi pico",
            "rp2040",
            "fpga",
        ],
    ),
    # A thermal camera is a test instrument, and "thermal" alone filed it with
    # fans and heatsinks.
    ("measurement", ["thermal camera", "thermal imag"]),
    # Ahead of wireless: a "Wi-Fi Camera" or "WiFi Endoscope" is a camera that
    # happens to connect wirelessly. Behind dev boards: an ESP32-CAM is a board.
    # Being this early, it must not take what is merely *for* a camera: a camera
    # battery, a CCTV power adapter, a pan-tilt camera mount, a tripod screw or a
    # motorised slider. Its vetoes hand those to the leaves below. They are
    # phrases, closed on the right, because the single words are common in real
    # camera titles too: "PoE Camera Power over Ethernet", "Wall Mount IP
    # Camera", "Covert Camera", "Camera Module with Motorized Lens".
    #
    # A camera sold *with* an accessory says so, and is still a camera ("IP
    # Camera with Power Adapter", "USB Camera with 1.5m Cable") -- unless the
    # title is an accessory *for* a camera that has the thing: "Power Adapter
    # for Camera with 12V", "Tripod Screw for Camera with 1/4 Thread". Both
    # rules refuse the "for ... camera" shape; "Camera with Power Adapter Cable"
    # stays a camera, an ambiguity accepted.
    # The accessory vetoes this rule can carry without losing a camera sold with
    # the thing: a holder, a cleaning kit. Not a power adapter, cable, mount or
    # strap, which real cameras come with.
    (
        "cameras",
        [
            "camera with",
            "camera battery powered",
            "camera, battery powered",
            *_FOR_A_CAMERA,
            "!holder",
            "!cleaning kit",
        ],
    ),
    (
        "cameras",
        [
            "camera",
            "webcam",
            "endoscope",
            "borescope",
            "dashcam",
            "dash cam",
            "machine vision",
            *_FOR_A_CAMERA,
            # Both orders: "Camera Battery", "Sony Cameras Battery", and the
            # accessory named after the camera ("Camera Clip Mount", "Camera
            # Brackets 2 pcs", "Camera Pan Tilt Servo Mount"). Not "camera ...
            # battery": "Doorbell Camera Rechargeable Battery" is a camera.
            r"!camera battery\b",
            r"!cameras battery\b",
            r"!camera batteries\b",
            "!camera ... mount",
            "!camera ... bracket",
            "!camera ... holder",
            "!camera ... housing",
            r"!bracket\b",
            r"!brackets\b",
            "!quick release",
            r"!power bank\b",
            r"!charging cable\b",
            r"!charging dock\b",
            r"!speedlite\b",
            r"!camera flash\b",
            r"!backpack\b",
            "!cleaning kit",
            # Shop tags, as category strings: what a shop files under "Camera
            # Accessories" or (plural) "Camera Modules" stays in accessories or
            # modules, as it did before this rule.
            "!camera accessor",
            r"!camera modules\b",
            r"!battery charger\b",
            r"!charger\b",
            r"!power adapter\b",
            r"!power supply\b",
            r"!power supplies\b",
            r"!mounting bracket\b",
            r"!camera tripod\b",
            r"!tripod screw\b",
            r"!slider\b",
            r"!camera cable\b",
            r"!ribbon cable\b",
            r"!camera cover\b",
            r"!webcam cover\b",
            r"!lens cover\b",
            r"!lens cap\b",
            r"!flash trigger\b",
            r"!flash light\b",
            r"!light ring\b",
            r"!ring light\b",
            r"!fill light\b",
            r"!video light\b",
            r"!camera case\b",
            r"!carrying case\b",
            r"!camera stand\b",
            r"!bag\b",
            r"!bags\b",
            r"!strap\b",
            r"!straps\b",
            r"!cage\b",
        ],
    ),
    (
        "wireless",
        [
            "wireless",
            "bluetooth",
            "wifi",
            "wi-fi",
            "lora",
            "gsm",
            "gps",
            "gprs",
            "nrf",
            "zigbee",
            "rf module",
            "433mhz",
            "antenna",
            "4g",
            "3g",
            "sim800",
        ],
    ),
    ("sensors", ["sensor", "encoder"]),
    ("solar", ["solar"]),
    (
        "power-supplies",
        [
            "power supply",
            "converter",
            "buck",
            "boost",
            "smps",
            "adapter",
            "dc-dc",
            "dc dc",
            "psu",
            "step down",
            "step up",
            "inverter",
        ],
    ),
    (
        "batteries",
        ["battery", "batteries", "charger", "18650", "lipo", "li-ion", "li ion", "cell holder"],
    ),
    ("fans-cooling", ["fan", "cooling", "heatsink", "heat sink", "thermal"]),
    ("motors", ["motor"]),
    ("servos", ["servo", "actuator", "stepper", "solenoid"]),
    # Only the phrases that cannot describe anything but a printer go ahead of
    # filament, which has to beat "resin" in "Resin 3D Printer".
    (
        "printers-3d",
        ["resin printer", "resin 3d printer", "fdm printer", "sla printer", "printer combo"],
    ),
    # Ahead of plain "3d printer": reels are sold "for 3D Printer", and the tag
    # "3D Printer Filament" filed 61 listings as printers. The short names are
    # whole words — as prefixes, "pla" filed plates and plastic gears as filament.
    ("filament", ["filament", "resin", r"pla\b", r"abs\b", "petg", "tpu"]),
    ("soldering", ["solder", "flux", "desolder"]),
    (
        "hand-tools",
        [
            "hand tool",
            "repair tool",
            "screwdriver",
            "plier",
            "tweezer",
            "cutter",
            "wrench",
            "knife",
            "heat gun",
            "glue gun",
        ],
    ),
    (
        "printer-parts",
        [
            "3d printer part",
            "printer part",
            "for 3d printer",
            "cnc",
            "nozzle",
            "hotend",
            "extruder",
            "heat bed",
        ],
    ),
    # Last of the printing leaves: "Extrusion Nozzle for 3D Printer" and "PLA
    # Filament Roll for 3D Printer" name a printer only as what they fit.
    ("printers-3d", ["3d printer"]),
    # A course's parts box ("Electronics Kit – <faculty>"), but only once the
    # printers have spoken: "3D Printer Electronics Kit" is a printer's board set.
    ("kits", ["electronics kit", "electronic kit"]),
    (
        "mechanical",
        [
            "screw",
            "nut",
            "spacer",
            "standoff",
            "bolt",
            "bearing",
            "coupler",
            "coupling",
            "pulley",
            "timing belt",
            "gt2",
            "lead screw",
            "threaded rod",
            "bracket",
            "washer",
            "aluminum profile",
            "v-slot",
        ],
    ),
    (
        "measurement",
        [
            "multimeter",
            "oscilloscope",
            "uni-t",
            "unit-t",
            "measurement",
            "test equipment",
            "power meter",
            "lcr",
            "clamp meter",
            "tester",
            "logic analyzer",
        ],
    ),
    (
        "prototyping-supplies",
        [
            "breadboard",
            "jumper",
            "dupont wire",
            "perfboard",
            "protoboard",
            "pcb",
            "prototyping",
            "hook up wire",
        ],
    ),
    ("modules", ["module"]),
    ("accessories", ["accessor", "mobile", "computer"]),
]

_GENERIC = {
    "components",
    "component",
    "devices",
    "electronics",
    "products",
    "all products",
    "new",
    # Names two leaves at once, so it cannot say which a listing is. One shop's
    # tag of this name holds filament reels, printers, nozzles and bearings
    # alike; read as a category it filed all 94 under one leaf. The title can
    # tell them apart.
    "3d printer filament",
    # Likewise a tag that names a camera but holds a mixed bag: one shop's tag
    # of this name carries Wi-Fi cameras beside an RFID card copier, a CCTV
    # power supply and barcode and palm-vein modules. Read as a category it
    # filed them all as cameras; the cameras' own titles say "camera".
    "security camera",
    # Two shops' brushless-motor tags hold the ESCs that drive the motors as
    # well as the motors (one also a water pump and bullet connectors). Read
    # as a category, "motor" filed every ESC as a motor; the titles tell them
    # apart ("Brushless Motor 2200KV", "ESC (Speed Controller for Brushless
    # Motor) 30A"). Both shops map these tags to Motors (the owner's rule,
    # 2026-12-09: the crosswalk decides, so their ESCs stay under Motors until
    # per-listing overrides exist, issue #44). The names stay here for a shop
    # that leaves such a tag unmapped: its listings then go by their titles,
    # not by the word "motor".
    "brushless motor",
    "dc brushless motors",
}

# Generic descriptors that don't distinguish products — dropped from title signatures.
_NOISE = {
    "board",
    "module",
    "kit",
    "dev",
    "devkit",
    "development",
    "new",
    "original",
    "genuine",
    "pcs",
    "pc",
    "set",
    "pack",
    "with",
    "for",
    "the",
    "and",
    "mini",
    "pro",
    "plus",
    "max",
    "lite",
    "wifi",
    "bluetooth",
    "ble",
    "wireless",
    "usb",
    "type",
    "microcontroller",
    "chip",
    "ic",
    "breakout",
    "shield",
    "node",
    "nodemcu",
    "based",
    "compatible",
    "high",
    "quality",
    "egypt",
    "micro",
}


# A bare chip and the module built around it share a part number and, once
# "module", "board" and "ic" are stripped as noise, most of their words: a TP4056
# SOP-8 sat inside a six-shop charger-module product, and DS1302/DS1307 RTC ICs at
# 15 EGP inside their 50 EGP modules. Module wins when a title says both ("module
# with TP4056 IC" is a module); a package name alone ("4-DIP", "SOP-8") says chip.
#
# Accessories come first and are strict (see `accessory_forms`): "Ultrasonic Sensor
# Mounting Bracket For HC-SR04" shares two of its five words with "Ultrasonic
# Sensor HC-SR04", which clears the similarity threshold, and costs 15 EGP against
# 40 — inside the price band. Nothing else tells a bracket from the sensor.
#
# Two of those words also describe the part itself. "PCB Mount", "Panel Mount",
# "Surface Mount" and "DIN Rail Mount" say how a connector, switch or relay is
# fitted, not that the listing is a mount for it, so they vetoed real merges; a
# "servo mount" or "motor mount" is still an accessory. Likewise "ESP-01 with
# adapter" is the module, sold with its adapter.
_MOUNTING_STYLES = ("pcb", "panel", "surface", "rail", "chassis", "screw", "hole")
_NOT_A_MOUNT = "".join(f"(?<!{style}{sep})" for style in _MOUNTING_STYLES for sep in " -")
_FORM_MARKERS = (
    (
        "accessory",
        r"\b(?:brackets?|holders?|mounting|cases?|covers?|enclosure|housing|stand"
        r"|expansion|heat\s?sinks?)\b"
        rf"|{_NOT_A_MOUNT}\bmounts?\b"
        r"|(?<!with )(?<!with an )\badapters?\b",
    ),
    ("module", r"\b(?:modules?|boards?|shields?|kits?|breakout|devkit|development)\b"),
    (
        "chip",
        r"\b(?:ics?|chips?|smd|p?dip|soic|sop|[st]?ssop|msop|[lt]?qfp|qfn|sot-?\d+|to-?\d+)\b",
    ),
)


ELECTRONICS = register_profile(
    DomainProfile(
        slug="electronics",
        name_en="Electronics",
        name_ar="إلكترونيات",
        taxonomy=TAXONOMY,
        category_rules=CATEGORY_RULES,
        generic_categories=frozenset(_GENERIC),
        identifier_rules=_IDENTIFIER_RULES,
        shop_stated_identifiers=True,
        noise_tokens=frozenset(_NOISE),
        cluster_threshold=0.34,
        form_markers=_FORM_MARKERS,
        accessory_forms=frozenset({"accessory"}),
        # Electronics search is part-number driven, so the identifier ranks first.
        search_attributes=("part_number", "title_en", "title_ar", "brand"),
        identifier_label_en="Part number",
        identifier_label_ar="رقم القطعة",
    )
)

/**
 * Where old URLs went (see proxy.ts): those of the previous, bilingual site,
 * the "trades" that became "departments" in November 2026, and the categories
 * the tidy-up of December 2026 merged.
 *
 *   /en/x, /ar/x                        → /x
 *   /browse/{domain}[/{category}]       → /departments/{domain}[/{category}]
 *   /trades[/{domain}[/{category}]]     → /departments[/{domain}[/{category}]]
 *   /suppliers/{slug}                   → /shops/{slug}
 *   /departments/{domain}/{retired}     → /departments/{domain}/{survivor}
 *
 * each with or without the language prefix, resolved in one hop: every rule
 * is applied in a single pass, so /en/browse/x lands on /departments/x
 * directly, never by way of /trades/x, and /browse/garden/irrigation on the
 * category that holds it now.
 */

/**
 * The categories the tidy-up of December 2026 retired (docs/decisions/0005,
 * rule 9), each to the one that holds its products now: a merged leaf to the
 * sibling it joined, a dissolved group to the leaf every one of its products
 * went to. The survivors kept their slugs. Data migration 4c2d7a542167 moved
 * the listings the same way, and the private crosswalks map to the survivors.
 */
export const RETIRED_CATEGORIES: Readonly<Record<string, string>> = {
  // automotive
  "automotive:alignment": "automotive:battery-testers",
  "automotive:electrical-testers": "automotive:battery-testers",
  "automotive:body-shop": "automotive:oil-service",
  "automotive:vehicle-cleaning": "automotive:oil-service",
  "automotive:belts": "automotive:booster-cables",
  "automotive:car-care": "automotive:booster-cables",
  "automotive:tie-downs": "automotive:booster-cables",
  "automotive:vehicle-service": "automotive:oil-service", // group
  // chemicals
  "chemicals:oils-fluids": "chemicals:greases",
  "chemicals:construction-adhesives": "chemicals:industrial-adhesives",
  "chemicals:foams": "chemicals:silicone-sealants",
  "chemicals:sealants": "chemicals:silicone-sealants",
  "chemicals:lubricants": "chemicals:greases", // group
  "chemicals:sealants-fillers": "chemicals:silicone-sealants", // group
  // cleaning
  "cleaning:floor-machines": "cleaning:vacuum-cleaners",
  "cleaning:foam-machines": "cleaning:pressure-washers",
  // electrical
  "electrical:cable-management": "electrical:cables-wires",
  "electrical:motor-starters": "electrical:contactors",
  "electrical:capacitive-sensors": "electrical:inductive-sensors",
  "electrical:motion-sensors": "electrical:inductive-sensors",
  "electrical:photoelectric-sensors": "electrical:inductive-sensors",
  "electrical:process-sensors": "electrical:inductive-sensors",
  "electrical:sensor-accessories": "electrical:inductive-sensors",
  "electrical:terminal-blocks": "electrical:junctions",
  "electrical:process-switches": "electrical:limit-switches",
  "electrical:controllers": "electrical:plc",
  "electrical:signal-conditioning": "electrical:plc",
  "electrical:floor-boxes": "electrical:sockets-plugs",
  "electrical:industrial-sensors": "electrical:inductive-sensors", // group
  // garden
  "garden:cutting-garden": "garden:digging-tools",
  "garden:garden-power-other": "garden:mowers-trimmers",
  "garden:garden-hand-tools": "garden:digging-tools", // group
  "garden:irrigation": "garden:sprinklers", // group
  // machinery
  "machinery:concrete-mixers": "machinery:concrete-vibrators",
  "machinery:concrete-saws": "machinery:concrete-vibrators",
  "machinery:concrete-tools": "machinery:concrete-vibrators",
  "machinery:pump-controllers": "machinery:general-pumps",
  "machinery:engines-motors": "machinery:generators",
  "machinery:hydraulic-presses": "machinery:jacks",
  "machinery:pallet-trucks": "machinery:jacks",
  "machinery:lubrication-equipment": "machinery:hydraulic-components",
  "machinery:machine-connectors": "machinery:hydraulic-components",
  "machinery:concrete-equipment": "machinery:concrete-vibrators", // group
  "machinery:machinery-accessories": "machinery:hydraulic-components", // group
  // materials
  "materials:decorative-aggregates": "materials:epoxy-resins",
  "materials:polyester-resins": "materials:epoxy-resins",
  "materials:metal-stock": "materials:insulation",
  "materials:anti-vibration-pads": "materials:rubber-sheet",
  "materials:membranes": "materials:rubber-sheet",
  "materials:floor-mats": "materials:safety-flooring",
  "materials:sports-flooring": "materials:safety-flooring",
  "materials:rubber-plastics": "materials:rubber-sheet", // group
  "materials:flooring": "materials:safety-flooring", // group
  // photography
  "photography:camera-bags": "photography:camera-accessories",
  // piping
  "piping:strainers": "piping:flexible-joints",
  "piping:check-valves": "piping:globe-valves",
  "piping:gate-valves": "piping:globe-valves",
  // rigging
  "rigging:lever-hoists": "rigging:chain-hoists",
  "rigging:rack-jacks": "rigging:chain-hoists",
  "rigging:rope-hoists": "rigging:chain-hoists",
  "rigging:trolleys": "rigging:chain-hoists",
  "rigging:pulleys-blocks": "rigging:slings",
  "rigging:rigging-gear": "rigging:slings", // group
  // safety
  "safety:fire-cabinets": "safety:fire-extinguishers",
  "safety:fire-hoses": "safety:fire-extinguishers",
  "safety:knee-protection": "safety:workwear",
  // seals-bearings
  "seals-bearings:couplings": "seals-bearings:machine-spares",
  "seals-bearings:sight-glasses": "seals-bearings:machine-spares",
  "seals-bearings:auto-lubricators": "seals-bearings:oil-cups",
  "seals-bearings:gaskets": "seals-bearings:ptfe-stock",
  "seals-bearings:graphite-mica": "seals-bearings:ptfe-stock",
  "seals-bearings:sealing-tape": "seals-bearings:ptfe-stock",
  "seals-bearings:lubrication": "seals-bearings:oil-cups", // group
  "seals-bearings:sealing-materials": "seals-bearings:ptfe-stock", // group
  "seals-bearings:machine-fittings": "seals-bearings:machine-spares", // group
  // security
  "security:biometrics": "security:door-access",
  "security:locks": "security:door-access",
  // timber
  "timber:wood-fillers": "timber:wood-stains",
  "timber:wood-oils-waxes": "timber:wood-stains",
  // welding
  "welding:cutting-machines": "welding:welding-machines",
  "welding:cutting-torches": "welding:welding-torches",
  "welding:torch-heaters": "welding:welding-torches",
  "welding:torch-lighters": "welding:torch-parts",
  "welding:earth-clamps": "welding:electrodes",
  "welding:electrode-holders": "welding:electrodes",
  "welding:rod-heaters": "welding:electrodes",
  "welding:flashback-arrestors": "welding:gas-regulators",
  "welding:chipping-hammers": "welding:welding-magnets",
};

/** The category a ref names now: its survivor if it was retired, else itself. */
export function currentCategory(ref: string): string {
  return RETIRED_CATEGORIES[ref] ?? ref;
}

const LANG = /^\/(?:en|ar)(?=\/|$)/;
const CATEGORY_PAGE = /^\/departments\/([^/]+)\/([^/]+)\/?$/;

/** The new path for an old one, or null when the path is current. */
export function redirectTarget(pathname: string): string | null {
  let path = (pathname.replace(LANG, "") || "/")
    .replace(/^\/(?:browse|trades)(?=\/|$)/, "/departments")
    .replace(/^\/suppliers(?=\/|$)/, "/shops");
  const category = CATEGORY_PAGE.exec(path);
  if (category) {
    const survivor = RETIRED_CATEGORIES[`${category[1]}:${category[2]}`];
    if (survivor) path = `/departments/${survivor.replace(":", "/")}`;
  }
  return path === pathname ? null : path;
}

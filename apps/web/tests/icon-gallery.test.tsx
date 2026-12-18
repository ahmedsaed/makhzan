/**
 * Builds the owner's contact sheet of every drawn icon. Not a test: it runs only
 * when GALLERY_OUT names a file, so the normal suite skips it.
 *
 *   GALLERY_OUT=../../ml/out/mockups/icons-all-departments.html \
 *     pnpm exec vitest run tests/icon-gallery.test.tsx
 */
import { writeFileSync } from "node:fs";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, it } from "vitest";

import { CATEGORY_ICONS, CategoryIcon } from "@/components/category-icons";
import { DepartmentIcon } from "@/components/department-icon";

const OUT = process.env.GALLERY_OUT;

/** Departments in sheet order, with the ones drawn so far. */
const SECTIONS: [string, string][] = [
  ["electrical", "Electrical"],
  ["tools", "Tools"],
  ["seals-bearings", "Seals & Bearings"],
  ["machinery", "Machinery"],
  ["chemicals", "Chemicals"],
  ["welding", "Welding"],
  ["materials", "Materials"],
  ["safety", "Safety"],
  ["automotive", "Automotive"],
  ["timber", "Timber"],
  ["piping", "Piping"],
  ["rigging", "Rigging"],
  ["security", "Security"],
  ["garden", "Garden"],
  ["cleaning", "Cleaning"],
  ["computer-hardware", "Computer Hardware"],
];

const TILES = [
  "electronics",
  "electrical",
  "tools",
  "seals-bearings",
  "automotive",
  "chemicals",
  "cleaning",
  "garden",
  "machinery",
  "materials",
  "piping",
  "rigging",
  "safety",
  "security",
  "timber",
  "welding",
  "photography",
  "computer-hardware",
];

/** Icons the artist is least sure of: said so on the sheet, with why. */
const WEAK: Record<string, string> = {
  "tools:pliers": "Two crossing lines; could pass for scissors or tongs.",
  "tools:precision-measure": "A beam and two jaws: reads as a ruler with legs.",
  "tools:tool-consumables": "A box with bars: reads as a battery or a barcode.",
  "tools:automotive-tools": "A wheel; says car, not car tools.",
  "tools:welding-tools": "A soldering iron: the category is soldering and pipe welding.",
  "tools:test-instruments": "A multimeter; close to the electronics one in spirit.",
  "tools:drills": "Chuck end-on; the pistol drill is the group's icon instead.",
  "tools:hand-tools": "A diagonal spanner; the group is bigger than one wrench.",
  "tools:wrenches": "Jaw round a nut: schematic, but unlike the group's spanner.",
  "tools:blades-discs": "A blade only; the cutting disc is the saw.",
  "electrical:overload-relays": "Resistor-like box; the zigzag carries it.",
  "electrical:stabilizers": "A transformer symbol standing for stabilizers and PF correction.",
  "electrical:control-signalling": "Mushroom button; the group also holds lamps.",
  "seals-bearings:gland-packing": "A stack of rings: abstract.",
  "seals-bearings:machine-spares": "A hex nut standing for any spare.",
  "seals-bearings:mechanical-seals": "Spring and two faces: right to an engineer, odd to others.",
  "seals-bearings:o-rings": "Two circles: near the gasket and the bearing.",
  "machinery:machine-tools": "A lathe bed and headstock; reads as abstract blocks.",
  "machinery:concrete-vibrators": "A poker head on a hose; the waves carry it.",
  "chemicals:paints": "A brush; the group's bucket carries the idea better.",
  "chemicals:industrial-adhesives": "Two bonded plates with dots for glue.",
  "chemicals:general-chemicals": "A beaker; stands for any chemical.",
  "welding:welding-accessories": "A wire brush; the group holds clamps, magnets and more.",
  "welding:welding-machines": "An arc on a plate rather than a machine.",
  "welding:electrodes": "A coated rod; close to a pencil.",
  "materials:rubber-sheet": "A slab in isometric; close to the group's stack of sheets.",
  "materials:safety-flooring": "A plate with ridges; reads as a tile.",
  "materials:insulation": "A wall with wavy fill; the loops say insulation to the trade only.",
  "safety:fire-protection":
    "A flame; the group is about fighting fire, and a flame alone does not say so.",
  "safety:workwear": "A shirt with bands; close to the vest.",
  "safety:fire-alarms": "A bell; evacuation gear is not shown.",
  "safety:gloves": "A glove cuff and four fingers; the thumb is hard to see small.",
  "automotive:vehicle-diagnostics": "A handheld scanner; looks like a calculator.",
  "automotive:vehicle-accessories": "A steering wheel standing for accessories and consumables.",
  "automotive:booster-cables": "Two clamps and a loop of cable.",
  "timber:hardwood": "Three boards; a stack of planks, not a tree.",
  "timber:pine": "A conifer; pine as the tree.",
  "timber:walnut": "A nut with its seam.",
  "timber:engineered-wood": "A slab with edge layers; close to rubber sheet in materials.",
  "piping:flange-gaskets": "Two flanges bolted round a gasket; reads as a clamp at small sizes.",
  "piping:line-fittings": "A bare tee outline standing for all fittings.",
  "piping:butterfly-valves": "A pipe section with a tilted disc and a lever.",
  "piping:ball-valves": "A ball between pipe stubs with an L-handle.",
  "piping:sheet-gaskets": "A sheet with a folded corner and a cut ring.",
  "piping:spiral-wound-gaskets": "A spiral; says spiral, and the gasket is a ring.",
  "rigging:chain-hoists": "Chain links only; the hoist body is not shown.",
  "security:access-control": "A keypad; card readers and locks are not shown.",
  "security:door-access": "A door with a knob; the electronics are not shown.",
  "security:intercoms": "A door station with a camera and speaker.",
  "security:security-cameras": "A wall-mounted bullet camera on its bracket.",
  "security:recorders": "A recorder box; close to a router or a set-top box.",
  "security:remote-controls": "A fob with signal arcs.",
  "security:cash-handling": "A banknote; the group holds counters and detectors too.",
  "garden:mowers-trimmers": "A string trimmer; the mower is the power group's icon.",
  "garden:sprinklers": "A sprinkler head with fanned spray.",
  "cleaning:cleaning-equipment": "A bucket standing for all equipment.",
  "cleaning:cleaning-accessories":
    "A squeegee-like head on a handle with bristles; reads as a brush.",
  "cleaning:pressure-washers": "A unit with a hose and spray dots; the dots are faint.",
  "cleaning:vacuum-cleaners": "A canister with hose and wand.",
  "cleaning:washer-accessories": "A nozzle with spray lines.",
  "piping:globe-valves": "A round body with a disc under a handwheel; see gate valves.",
  "electrical:disconnectors":
    "A rotary handle on a plate; a knife switch is the other common form.",
  "machinery:hydraulic-components":
    "A valve block with two cartridges and ports; obscure outside the trade.",
  "chemicals:rust-removers":
    "A bolt with flaking rust; may read as a plain bolt (a redraw read worse, so kept).",
  "chemicals:adhesive-tapes": "A strip with a torn end and a peel curl; no roll.",
  "safety:personal-protection": "A shield with a tick: a symbol where its siblings are objects.",
  "safety:head-protection": "A helmet in profile with a peak; still hard-hat-like.",
  "safety:welding-protection": "A leather apron; the welding mask is the department tile.",
  "computer-hardware:pc-components":
    "A board with socket, RAM slots and a PCIe slot; close to Motherboards.",
  "computer-hardware:motherboards": "A board with rear ports; close to the PC Components group.",
  "computer-hardware:processors":
    "A lidded square with a corner mark; no pins, unlike the electronics tile's chip.",
  "computer-hardware:memory": "A stick with chips and gold pins; close to electronics' modules.",
  "computer-hardware:case-fans":
    "A framed fan with screw holes; close to electronics' fans & cooling.",
  "computer-hardware:cpu-coolers": "A fin stack beside a side-on fan; reads as a heatsink.",
  "computer-hardware:power-supplies":
    "A box with a fan and a socket; electrical's power supply is a box with a diagonal.",
  "computer-hardware:storage": "A database cylinder: a symbol where its siblings are objects.",
  "computer-hardware:computers": "A laptop; close to the Laptops category.",
  "computer-hardware:laptops": "A laptop with a deck and touchpad; close to the Computers group.",
  "computer-hardware:displays":
    "A monitor on a stand; close to the department tile and to Monitors.",
  "computer-hardware:monitors": "A curved monitor, to stand apart from the Displays group.",
  "computer-hardware:monitor-accessories": "An arm clamped to a desk holding a monitor side-on.",
  "computer-hardware:flash-memory": "An SD card; flash drives are not shown.",
  "computer-hardware:network-switches":
    "A 1U box with a row of ports; close to security's recorders.",
  "computer-hardware:routers": "A box with two antennas; close to security's recorders.",
  "computer-hardware:network-adapters": "A card on its bracket; close to the graphics card.",
  "computer-hardware:cables-adapters": "A USB plug on a cable; adapters and hubs are not shown.",
  "computer-hardware:laptop-accessories": "A laptop sleeve; close to photography's camera bag.",
  "computer-hardware:pc-accessories": "A backpack standing for all accessories.",
  "rigging:hoists": "A body with a J hook; no chain.",
  "timber:oak":
    "Cathedral arches. Planks told apart by grain only; the grain is faint at 24 px, so a stranger will not tell the species apart.",
  "timber:teak":
    "Straight lines. Planks told apart by grain only; the grain is faint at 24 px, so a stranger will not tell the species apart.",
  "timber:mahogany":
    "Wavy ribbons. Planks told apart by grain only; the grain is faint at 24 px, so a stranger will not tell the species apart.",
  "timber:padauk":
    "Flecks and dashes. Planks told apart by grain only; the grain is faint at 24 px, so a stranger will not tell the species apart.",
  "timber:wenge":
    "Slanted streaks. Planks told apart by grain only; the grain is faint at 24 px, so a stranger will not tell the species apart.",
};

/** Icons redrawn in the second pass, marked on the sheet. */
const REDRAWN = new Set([
  "piping:globe-valves",
  "piping:flexible-joints",
  "electrical:circuit-breakers",
  "electrical:disconnectors",
  "machinery:hydraulic-components",
  "chemicals:adhesive-tapes",
  "safety:personal-protection",
  "safety:head-protection",
  "safety:welding-protection",
  "rigging:hoists",
  "timber:oak",
  "timber:teak",
  "timber:mahogany",
  "timber:padauk",
  "timber:wenge",
]);

function cell(ref: string, label: string): string {
  const weak = WEAK[ref];
  const svg = renderToStaticMarkup(<CategoryIcon iconRef={ref} />);
  return `<figure class="cell${weak ? " weak" : ""}${REDRAWN.has(ref) ? " redrawn" : ""}">
    <div class="sizes"><span class="s24">${svg}</span><span class="s48">${svg}</span></div>
    <figcaption><b>${label}</b>${REDRAWN.has(ref) ? "<strong>redrawn</strong>" : ""}<code>${ref}</code>${
      weak ? `<em>weak: ${weak}</em>` : ""
    }</figcaption></figure>`;
}

describe.skipIf(!OUT)("icon gallery", () => {
  it("writes the contact sheet", () => {
    const tiles = TILES.map((d) => {
      const svg = renderToStaticMarkup(<DepartmentIcon domain={d} />);
      return `<figure class="cell"><div class="sizes"><span class="s24">${svg}</span><span class="s48">${svg}</span></div><figcaption><b>${d}</b></figcaption></figure>`;
    }).join("");
    const sections = SECTIONS.map(([domain, name]) => {
      const entries = Object.entries(CATEGORY_ICONS).filter(([ref]) =>
        ref.startsWith(`${domain}:`),
      );
      const groups = entries.filter(([, g]) => g.kind === "group");
      const cats = entries.filter(([, g]) => g.kind === "category");
      const weak = entries.filter(([ref]) => WEAK[ref]).length;
      return `<section><h2>${name} <small>${groups.length} groups, ${cats.length} categories${
        weak ? `, ${weak} marked weak` : ""
      }</small></h2>
      <h3>Groups (objects)</h3><div class="grid">${groups.map(([r, g]) => cell(r, g.label)).join("")}</div>
      <h3>Categories (symbols)</h3><div class="grid">${cats.map(([r, g]) => cell(r, g.label)).join("")}</div></section>`;
    }).join("\n");
    const html = `<!doctype html><html lang="en" data-theme="dark"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Category icons, all departments</title>
<style>
:root{--ground:#f6f6f3;--surface:#fff;--ink:#15171c;--ink-2:#4a4f5a;--ink-3:#6b7080;--line:#e3e3de;--warn:#9a3412;color-scheme:light}
:root[data-theme=dark]{--ground:#121316;--surface:#1b1d21;--ink:#ececea;--ink-2:#b5b8bf;--ink-3:#9095a0;--line:#2c2f35;--warn:#fdba8c;color-scheme:dark}
*{box-sizing:border-box}body{margin:0;background:var(--ground);color:var(--ink);font:15px/1.5 system-ui,sans-serif}
.page{max-width:1200px;margin:0 auto;padding:20px 16px 64px}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}
h1{font-size:24px;margin:0 0 4px}p{color:var(--ink-2);margin:0;max-width:70ch}
button{font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:8px 14px;min-height:44px}
section{margin-top:36px}h2{font-size:21px;margin:0}h2 small{font-size:13px;color:var(--ink-3);font-weight:400;margin-left:8px}
h3{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--ink-3);margin:18px 0 8px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px}
.cell{margin:0;background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:10px;display:flex;flex-direction:column;gap:8px;min-width:0}
.cell.weak{border-color:var(--warn)}
.sizes{display:flex;align-items:flex-end;gap:14px;color:var(--ink-2)}
.s24 svg{width:24px;height:24px;display:block}.s48 svg{width:48px;height:48px;display:block}
figcaption{display:flex;flex-direction:column;gap:2px;font-size:12.5px;line-height:1.3}
figcaption code{font-size:11px;color:var(--ink-3);overflow-wrap:anywhere}
figcaption strong{font-size:10.5px;color:#7dd3a8;text-transform:uppercase;letter-spacing:.04em}
.cell.redrawn{box-shadow:inset 3px 0 0 #7dd3a8}
figcaption em{font-style:normal;color:var(--warn);font-size:11.5px}
</style></head><body><div class="page">
<header><div><h1>Category icons, all departments</h1>
<p>Every department&#39;s icons and every department tile. Each icon at 24 px and 48 px. Orange-bordered cells are the ones I think are weak, with why; a green edge and the word redrawn mark the second drawing pass.</p></div>
<button id="t" type="button">Light</button></header>
<section><h2>Department tiles <small>${TILES.length}</small></h2><div class="grid">${tiles}</div></section>
${sections}
</div><script>
var r=document.documentElement,b=document.getElementById('t');
b.onclick=function(){var d=r.getAttribute('data-theme')==='dark';r.setAttribute('data-theme',d?'light':'dark');b.textContent=d?'Dark':'Light'};
</script></body></html>`;
    writeFileSync(OUT!, html);
  });
});

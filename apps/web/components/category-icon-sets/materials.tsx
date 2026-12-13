import type { Glyph } from "./types";

/** Materials: sheets, resins, flooring and building stock, drawn as the stuff or its commonest form. */
export const MATERIALS_ICONS: Record<string, Glyph> = {
  "materials:resins-casting": {
    label: "Resins, Rubber & Casting",
    kind: "group",
    body: (
      <>
        <path d="M5 6.5h9.5v13a1.5 1.5 0 0 1-1.5 1.5H6.5A1.5 1.5 0 0 1 5 19.5z" />
        <path d="M5 9.5H3v7h2M14.5 8.5h3l2.5-3" />
        <path d="M20 11c-1 1.5-1.5 2.25-1.5 3a1.5 1.5 0 0 0 3 0c0-.75-.5-1.5-1.5-3z" />
      </>
    ),
  },
  "materials:building-materials": {
    label: "Building Materials & Flooring",
    kind: "group",
    body: (
      <>
        <rect x="3" y="6.5" width="18" height="11" rx="1" />
        <rect x="6.5" y="10" width="4" height="4" />
        <rect x="13.5" y="10" width="4" height="4" />
      </>
    ),
  },
  // Rubber & plastics
  "materials:rubber-sheet": {
    label: "Rubber Sheet & Membranes",
    kind: "category",
    body: (
      <>
        <path d="M3 10 12 5.5l9 4.5-9 4.5z" />
        <path d="M3 10v3.5l9 4.5 9-4.5V10M12 14.5V18" />
      </>
    ),
  },
  // Resins
  "materials:epoxy-resins": {
    label: "Resins & Decorative Stone",
    kind: "category",
    body: (
      <>
        <rect x="4.5" y="8.5" width="6" height="12" rx="1" />
        <rect x="13.5" y="8.5" width="6" height="12" rx="1" />
        <path d="M7.5 8.5V4M16.5 8.5V4M4.5 17h6M13.5 17h6" />
      </>
    ),
  },
  "materials:casting-pigments": {
    label: "Pigments & Colourants",
    kind: "category",
    body: (
      <>
        <path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.5 0 2-1 1.5-2.2-.5-1.3.2-2.3 1.5-2.3H17a3.5 3.5 0 0 0 3.5-3.5C20.5 7 16.8 3.5 12 3.5z" />
        <path d="M7.5 11h0M10 7.5h0M15 7.5h0" />
      </>
    ),
  },
  "materials:safety-flooring": {
    label: "Flooring & Mats",
    kind: "category",
    body: (
      <>
        <rect x="3" y="3" width="18" height="18" rx="1.5" />
        <path d="M6.5 9.5l3-3M14.5 9.5l3-3M6.5 17.5l3-3M14.5 17.5l3-3" />
      </>
    ),
  },
  // Building
  "materials:insulation": {
    label: "Insulation & Metal Stock",
    kind: "category",
    body: (
      <>
        <rect x="3.5" y="4.5" width="17" height="15" rx="1" />
        <path d="M7 9.5q1.25-2.25 2.5 0t2.5 0 2.5 0 2.5 0M7 14.5q1.25-2.25 2.5 0t2.5 0 2.5 0 2.5 0" />
      </>
    ),
  },
  "materials:parking-supplies": {
    label: "Parking & Traffic",
    kind: "category",
    body: (
      <>
        <path d="M10 3.5h4L17.5 18h-11z" />
        <path d="M3.5 18v3h17v-3M8.2 11h7.6" />
      </>
    ),
  },
};

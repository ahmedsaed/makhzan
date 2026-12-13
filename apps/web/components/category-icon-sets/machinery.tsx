import { OTHER_BODY } from "./shared";
import type { Glyph } from "./types";

/** Machinery: pumps, engines, lifting and concrete gear. Objects for groups, a part or symbol for each category. */
export const MACHINERY_ICONS: Record<string, Glyph> = {
  // Groups
  "machinery:pumps": {
    label: "Pumps",
    kind: "group",
    body: (
      <>
        <circle cx="11" cy="13" r="5.5" />
        <circle cx="11" cy="13" r="1.5" />
        <path d="M11 7.5V3h6" />
        <path d="M2.5 13h3M11 18.5V21M6.5 21h9" />
      </>
    ),
  },
  "machinery:power-equipment": {
    label: "Power Equipment",
    kind: "group",
    body: (
      <>
        <path d="M3 21V8a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v13" />
        <path d="M3 21h18M3 11.5h18" />
        <path d="M12.75 13.5 10.5 17h3l-2.25 3.5" />
      </>
    ),
  },
  "machinery:lifting-handling": {
    label: "Site & Handling Equipment",
    kind: "group",
    body: (
      <>
        <rect x="3" y="9.5" width="9" height="6.5" rx="1.5" />
        <path d="M5 9.5V5.5h6V9.5" />
        <path d="M15 3v15.5M15 17h6.5" />
        <circle cx="6.5" cy="19" r="2" />
        <circle cx="12" cy="19" r="1.5" />
      </>
    ),
  },
  // Pumps
  "machinery:surface-pumps": {
    label: "Surface Pumps",
    kind: "category",
    body: (
      <>
        <rect x="3" y="8.5" width="8" height="8" rx="1.5" />
        <circle cx="16" cy="12.5" r="4" />
        <path d="M16 8.5V3.5M3 20h18" />
      </>
    ),
  },
  "machinery:submersible-pumps": {
    label: "Submersible Pumps",
    kind: "category",
    body: (
      <>
        <rect x="7.5" y="8" width="9" height="11.5" rx="2.5" />
        <path d="M12 8V2.5M10 16h4" />
        <path d="M2.5 12q1-1.25 2 0t2 0M17.5 12q1-1.25 2 0t2 0" />
      </>
    ),
  },
  "machinery:general-pumps": {
    label: "Other Pumps & Pump Controllers",
    kind: "category",
    body: OTHER_BODY,
  },
  // Power
  "machinery:generators": {
    label: "Generators & Engines",
    kind: "category",
    body: (
      <>
        <circle cx="12" cy="12" r="8" />
        <path d="M7.5 12q2.25-4.5 4.5 0t4.5 0" />
        <path d="M12 4V0.5M12 20v3.5" />
      </>
    ),
  },
  "machinery:air-compressors": {
    label: "Air Compressors",
    kind: "category",
    body: (
      <>
        <rect x="2.5" y="10" width="17" height="7" rx="3.5" />
        <rect x="7" y="4.5" width="7" height="5.5" rx="1" />
        <path d="M19.5 13.5h3M6 17v3.5M16 17v3.5" />
      </>
    ),
  },
  "machinery:machine-tools": {
    label: "Machine Tools & CNC",
    kind: "category",
    body: (
      <>
        <rect x="3" y="15" width="18" height="5" rx="1" />
        <rect x="3" y="5" width="6" height="10" rx="1" />
        <path d="M9 10h7.5M19.5 5.5V15" />
      </>
    ),
  },
  // Lifting
  "machinery:jacks": {
    label: "Jacks, Presses & Pallet Trucks",
    kind: "category",
    body: (
      <>
        <rect x="7" y="18" width="10" height="3.5" rx="1" />
        <rect x="8.5" y="9.5" width="7" height="8.5" rx="1" />
        <path d="M12 9.5V5M9.5 5h5M15.5 15l6-4" />
      </>
    ),
  },
  "machinery:concrete-vibrators": {
    label: "Concrete Equipment",
    kind: "category",
    body: (
      <>
        <rect x="10" y="12" width="4" height="9.5" rx="2" />
        <path d="M12 12V8.5c0-3.5-6-2.5-6-6" />
        <path d="M17 15q1.5 1.5 0 3M19.75 13.5q3 4 0 7" />
      </>
    ),
  },
  "machinery:hydraulic-components": {
    label: "Hydraulics & Machine Accessories",
    kind: "category",
    body: (
      <>
        <rect x="4" y="6" width="16" height="12" rx="1.5" />
        <circle cx="9" cy="12" r="2.25" />
        <circle cx="15" cy="12" r="2.25" />
        <path d="M0.5 9H4M0.5 15H4M20 9h3.5M20 15h3.5" />
      </>
    ),
  },
};

import type { Glyph } from "./types";

/** Rigging: hoists and the things that hang from them. */
export const RIGGING_ICONS: Record<string, Glyph> = {
  // Groups
  "rigging:hoists": {
    label: "Hoists & Rigging Gear",
    kind: "group",
    body: (
      <>
        <rect x="8" y="2.5" width="8" height="6.5" rx="1.5" />
        <path d="M12 9v8a4 4 0 0 1-8 0v-2.5" />
      </>
    ),
  },
  // Hoists
  "rigging:chain-hoists": {
    label: "Hoists & Trolleys",
    kind: "category",
    body: (
      <>
        <rect x="8.5" y="2.5" width="7" height="8" rx="3.5" />
        <rect x="10.5" y="7.5" width="3" height="9" rx="1.5" />
        <rect x="8.5" y="13.5" width="7" height="8" rx="3.5" />
      </>
    ),
  },
  // Gear
  "rigging:slings": {
    label: "Slings & Pulley Blocks",
    kind: "category",
    body: (
      <>
        <circle cx="12" cy="4.5" r="2" />
        <path d="M10.75 6 6 15M13.25 6 18 15" />
        <rect x="4" y="15" width="16" height="6" rx="1" />
      </>
    ),
  },
};

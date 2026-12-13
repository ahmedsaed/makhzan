import type { Glyph } from "./types";

/** Garden: hand tools, mowers and watering. */
export const GARDEN_ICONS: Record<string, Glyph> = {
  "garden:garden-power-equipment": {
    label: "Garden Equipment",
    kind: "group",
    body: (
      <>
        <rect x="4" y="11.5" width="12" height="5" rx="1.5" />
        <path d="M14 11.5 19.5 4H22" />
        <circle cx="7" cy="19.25" r="1.75" />
        <circle cx="14" cy="19.25" r="1.75" />
      </>
    ),
  },
  // Tools
  "garden:digging-tools": {
    label: "Garden Hand Tools",
    kind: "category",
    body: (
      <>
        <path d="M8 11.5h8l-.75 6L12 21l-3.25-3.5z" />
        <path d="M12 3v8.5M9 3h6" />
      </>
    ),
  },
  "garden:mowers-trimmers": {
    label: "Mowers, Trimmers & Garden Machines",
    kind: "category",
    body: (
      <>
        <path d="M19.5 3.5 9.5 16" />
        <ellipse cx="8" cy="18.5" rx="3.5" ry="1.75" />
        <path d="M3 18.5h1.5M11.5 18.5H13" />
      </>
    ),
  },
  "garden:sprinklers": {
    label: "Sprinklers & Watering",
    kind: "category",
    body: (
      <>
        <path d="M10 21v-6h4v6M12 15v-3.5" />
        <path d="M12 11 6 5M12 11V3.5M12 11l6-6" />
        <path d="M3.5 8.5h0M20.5 8.5h0" />
      </>
    ),
  },
};

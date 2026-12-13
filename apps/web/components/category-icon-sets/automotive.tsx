import type { Glyph } from "./types";

/** Automotive: workshop equipment and vehicle consumables. */
export const AUTOMOTIVE_ICONS: Record<string, Glyph> = {
  // Groups
  "automotive:vehicle-diagnostics": {
    label: "Workshop & Diagnostics",
    kind: "group",
    body: (
      <>
        <rect x="6" y="3" width="12" height="18" rx="2" />
        <rect x="8.5" y="5.5" width="7" height="5" rx="0.5" />
        <path d="M9 14h0M12 14h0M15 14h0M9 17.5h0M12 17.5h0M15 17.5h0" />
      </>
    ),
  },
  "automotive:vehicle-accessories": {
    label: "Accessories & Consumables",
    kind: "group",
    body: (
      <>
        <circle cx="12" cy="12" r="8.5" />
        <circle cx="12" cy="12" r="2.5" />
        <path d="M3.5 12H9.5M14.5 12h6M12 14.5V20.5" />
      </>
    ),
  },
  // Diagnostics
  "automotive:battery-testers": {
    label: "Testers & Diagnostics",
    kind: "category",
    body: (
      <>
        <rect x="3" y="9" width="18" height="11" rx="1.5" />
        <path d="M7 9V6.5h2V9M15 9V6.5h2V9" />
        <path d="M7.5 14.5h3M9 13v3M14 14.5h3" />
      </>
    ),
  },
  "automotive:oil-service": {
    label: "Servicing Equipment",
    kind: "category",
    body: (
      <>
        <path d="M3.5 15h17l-2 5h-13z" />
        <path d="M12 3c-1.5 2-2.5 3-2.5 4.5a2.5 2.5 0 0 0 5 0c0-1.5-1-2.5-2.5-4.5z" />
        <path d="M12 11.5V13" />
      </>
    ),
  },
  // Accessories
  "automotive:booster-cables": {
    label: "Car Accessories",
    kind: "category",
    body: (
      <>
        <path d="M3 4.5h6.5l2 2.5-2 2.5H3z" />
        <path d="M3 14.5h6.5l2 2.5-2 2.5H3z" />
        <path d="M11.5 7h3a4.5 4.5 0 0 1 0 10h-3" />
      </>
    ),
  },
  "automotive:vehicle-filters": {
    label: "Vehicle Filters",
    kind: "category",
    body: (
      <>
        <rect x="6" y="5" width="12" height="15" rx="2" />
        <path d="M9 3h6v2H9zM9 9v7M12 9v7M15 9v7" />
      </>
    ),
  },
  "automotive:wiper-blades": {
    label: "Wiper Blades",
    kind: "category",
    body: (
      <>
        <path d="M3 19.5a12 12 0 0 1 18 0" />
        <path d="M12 19.5 6 8.5" />
        <path d="M4.5 9.5 7.5 7.5" />
      </>
    ),
  },
};

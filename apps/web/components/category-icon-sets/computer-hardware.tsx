import type { Glyph } from "./types";

/**
 * Computer hardware: PC parts and peripherals have no schematic symbols, so the
 * categories are the things themselves (a graphics card with its fans, a RAM
 * stick, a router with its antennas), as Photography's are.
 */
export const COMPUTER_HARDWARE_ICONS: Record<string, Glyph> = {
  // ------------------------------------------------------------------ groups
  "computer-hardware:pc-components": {
    label: "PC Components",
    kind: "group",
    body: (
      <>
        <rect x="3" y="3" width="18" height="18" rx="1.5" />
        <rect x="6" y="6" width="6" height="6" rx="0.5" />
        <path d="M15.5 5.5v7M18.5 5.5v7M6 16h12" />
      </>
    ),
  },
  "computer-hardware:storage": {
    label: "Storage",
    kind: "group",
    body: (
      <>
        <ellipse cx="12" cy="6" rx="7" ry="2.5" />
        <path d="M5 6v12a7 2.5 0 0 0 14 0V6" />
        <path d="M5 12a7 2.5 0 0 0 14 0" />
      </>
    ),
  },
  "computer-hardware:computers": {
    label: "Computers",
    kind: "group",
    body: (
      <>
        <rect x="4" y="5" width="16" height="11" rx="1.5" />
        <path d="M2.5 18.5h19v1a1.5 1.5 0 0 1-1.5 1.5H4a1.5 1.5 0 0 1-1.5-1.5z" />
      </>
    ),
  },
  "computer-hardware:displays": {
    label: "Monitors & Displays",
    kind: "group",
    body: (
      <>
        <rect x="3" y="3.5" width="18" height="12.5" rx="1.5" />
        <path d="M12 16v3.5M8 19.5h8" />
      </>
    ),
  },
  "computer-hardware:peripherals": {
    label: "Peripherals",
    kind: "group",
    body: (
      <>
        <rect x="2.5" y="8" width="12.5" height="8" rx="1.5" />
        <path d="M5.5 11h0M8.5 11h0M11.5 11h0M6.5 13.5h5" />
        <rect x="17" y="8" width="4.5" height="8" rx="2.25" />
        <path d="M19.25 8v2.5" />
      </>
    ),
  },
  "computer-hardware:networking": {
    label: "Networking",
    kind: "group",
    body: (
      <>
        <rect x="9" y="3" width="6" height="5" rx="1" />
        <rect x="3" y="16" width="6" height="5" rx="1" />
        <rect x="15" y="16" width="6" height="5" rx="1" />
        <path d="M12 8v4M6 16v-4h12v4" />
      </>
    ),
  },
  "computer-hardware:pc-accessories": {
    label: "Accessories",
    kind: "group",
    body: (
      <>
        <rect x="5" y="6" width="14" height="15.5" rx="3" />
        <path d="M9.5 6V4.5a2.5 2.5 0 0 1 5 0V6" />
        <rect x="8" y="13" width="8" height="5.5" rx="1" />
      </>
    ),
  },

  // ----------------------------------------------------------- PC components
  "computer-hardware:processors": {
    label: "Processors",
    kind: "category",
    body: (
      <>
        <rect x="3" y="3" width="18" height="18" rx="1.5" />
        <rect x="6.5" y="6.5" width="11" height="11" rx="1" />
        <path d="M9 9h2.5L9 11.5z" />
      </>
    ),
  },
  "computer-hardware:motherboards": {
    label: "Motherboards",
    kind: "category",
    body: (
      <>
        <rect x="5" y="3" width="16" height="18" rx="1.5" />
        <path d="M2 6.5h3M2 9.5h3" />
        <rect x="8.5" y="6" width="5" height="5" rx="0.5" />
        <path d="M17.5 5.5v6M8.5 15h9M8.5 18h6" />
      </>
    ),
  },
  "computer-hardware:memory": {
    label: "Memory (RAM)",
    kind: "category",
    body: (
      <>
        <rect x="2" y="6" width="20" height="9" rx="1" />
        <rect x="4.5" y="8.5" width="3" height="4" rx="0.5" />
        <rect x="10.5" y="8.5" width="3" height="4" rx="0.5" />
        <rect x="16.5" y="8.5" width="3" height="4" rx="0.5" />
        <path d="M4.5 15v2.5M7 15v2.5M9.5 15v2.5M14.5 15v2.5M17 15v2.5M19.5 15v2.5" />
      </>
    ),
  },
  "computer-hardware:graphics-cards": {
    label: "Graphics Cards",
    kind: "category",
    body: (
      <>
        <rect x="2.5" y="5" width="19" height="11" rx="1.5" />
        <circle cx="7.5" cy="10.5" r="3.5" />
        <circle cx="16.5" cy="10.5" r="3.5" />
        <path d="M7.5 10.5h0M16.5 10.5h0M5 16v2.5h9V16" />
      </>
    ),
  },
  "computer-hardware:power-supplies": {
    label: "Power Supplies",
    kind: "category",
    body: (
      <>
        <rect x="2.5" y="4" width="19" height="16" rx="1.5" />
        <circle cx="9" cy="12" r="5" />
        <circle cx="9" cy="12" r="1.5" />
        <rect x="16" y="7" width="3" height="4" rx="0.5" />
        <path d="M17.5 14.5V17" />
      </>
    ),
  },
  "computer-hardware:pc-cases": {
    label: "PC Cases",
    kind: "category",
    body: (
      <>
        <rect x="6" y="2.5" width="12" height="19" rx="1.5" />
        <path d="M9 6h6M12 9h0" />
        <circle cx="12" cy="15" r="3" />
      </>
    ),
  },
  "computer-hardware:cpu-coolers": {
    label: "CPU Coolers",
    kind: "category",
    body: (
      <>
        <rect x="3" y="4" width="4" height="13" rx="1" />
        <path d="M9 4h11M9 6.5h11M9 9h11M9 11.5h11M9 14h11M9 16.5h11" />
        <path d="M12 16.5V19M17 16.5V19" />
        <rect x="9" y="19" width="11" height="2.5" rx="0.5" />
      </>
    ),
  },
  "computer-hardware:case-fans": {
    label: "Case Fans",
    kind: "category",
    body: (
      <>
        <rect x="3" y="3" width="18" height="18" rx="2" />
        <circle cx="12" cy="12" r="7" />
        <circle cx="12" cy="12" r="2" />
        <path d="M12 10Q12 7 14.5 6.5M14 12Q17 12 17.5 14.5M12 14Q12 17 9.5 17.5M10 12Q7 12 6.5 9.5" />
        <path d="M5.5 5.5h0M18.5 5.5h0M5.5 18.5h0M18.5 18.5h0" />
      </>
    ),
  },
  "computer-hardware:thermal-compound": {
    label: "Thermal Paste & Pads",
    kind: "category",
    body: (
      <>
        <path d="M12 5.5V3M10 3h4M7.5 5.5h9" />
        <rect x="9" y="5.5" width="6" height="11" rx="1" />
        <path d="M9 9h2M9 12h2" />
        <path d="M10.5 16.5l.75 3.5h1.5l.75-3.5M12 22.5h0" />
      </>
    ),
  },

  // ----------------------------------------------------------------- storage
  "computer-hardware:ssds": {
    label: "SSDs",
    kind: "category",
    body: (
      <>
        <rect x="3" y="4" width="18" height="16" rx="1.5" />
        <rect x="6" y="7" width="12" height="6" rx="0.5" />
        <path d="M7 20v-2.5h4V20M13 20v-2.5h4V20" />
      </>
    ),
  },
  "computer-hardware:hard-drives": {
    label: "Hard Drives",
    kind: "category",
    body: (
      <>
        <rect x="4" y="2.5" width="16" height="19" rx="1.5" />
        <circle cx="12" cy="10" r="5" />
        <path d="M12 10h0M16 18 12.75 11.5" />
        <circle cx="16" cy="18" r="1" />
      </>
    ),
  },
  "computer-hardware:external-storage": {
    label: "External Storage",
    kind: "category",
    body: (
      <>
        <rect x="6" y="2.5" width="12" height="16" rx="2.5" />
        <path d="M9.5 6h5M12 15h0" />
        <path d="M12 18.5V20a2 2 0 0 0 2 2h8" />
      </>
    ),
  },
  "computer-hardware:flash-memory": {
    label: "Flash Drives & Memory Cards",
    kind: "category",
    body: (
      <>
        <path d="M6.5 2.5H15l3.5 3.5v15.5h-12z" />
        <path d="M9.5 5v3M12 5v3M6.5 12H8" />
      </>
    ),
  },

  // --------------------------------------------------------------- computers
  "computer-hardware:laptops": {
    label: "Laptops",
    kind: "category",
    body: (
      <>
        <rect x="4.5" y="4" width="15" height="10" rx="1" />
        <path d="M4.5 14 2.5 19h19l-2-5" />
        <path d="M10.5 16.5h3" />
      </>
    ),
  },
  "computer-hardware:desktops": {
    label: "Desktops",
    kind: "category",
    body: (
      <>
        <rect x="2.5" y="4" width="12" height="10" rx="1.5" />
        <path d="M8.5 14v3.5M6 17.5h5" />
        <rect x="16.5" y="3" width="5" height="18" rx="1" />
        <path d="M18.25 6.5h1.5M19 17.5h0" />
      </>
    ),
  },

  // ---------------------------------------------------------------- displays
  "computer-hardware:monitors": {
    label: "Monitors",
    kind: "category",
    body: (
      <>
        <path d="M3 5q9-2 18 0v10q-9-2-18 0z" />
        <path d="M12 14v5M8 19h8" />
      </>
    ),
  },
  "computer-hardware:monitor-accessories": {
    label: "Monitor Arms & Accessories",
    kind: "category",
    body: (
      <>
        <path d="M3 21h6M6 21v-4.5L10 10l6-1.5M16 8.5h2" />
        <circle cx="10" cy="10" r="1" />
        <rect x="18" y="2.5" width="2.5" height="12" rx="1" />
      </>
    ),
  },

  // ------------------------------------------------------------- peripherals
  "computer-hardware:keyboards": {
    label: "Keyboards",
    kind: "category",
    body: (
      <>
        <rect x="2" y="7" width="20" height="10" rx="1.5" />
        <path d="M5 10h0M8.5 10h0M12 10h0M15.5 10h0M19 10h0M6.75 12.5h0M10.25 12.5h0M13.75 12.5h0M17.25 12.5h0M8 14.5h8" />
        <path d="M12 7V2" />
      </>
    ),
  },
  "computer-hardware:keyboard-parts": {
    label: "Keyboard Parts & Accessories",
    kind: "category",
    body: (
      <>
        <rect x="2.5" y="3" width="19" height="18" rx="3" />
        <rect x="6" y="5" width="12" height="11.5" rx="2" />
        <path d="M9.8 13.2 12 8l2.2 5.2M10.6 11.5h2.8" />
        <path d="M3.4 20.1 6.6 15.9M20.6 20.1l-3.2-4.2" />
      </>
    ),
  },
  "computer-hardware:mice": {
    label: "Mice",
    kind: "category",
    body: (
      <>
        <rect x="7" y="5" width="10" height="16" rx="5" />
        <path d="M12 2v8M7 10h10" />
      </>
    ),
  },
  "computer-hardware:mouse-pads": {
    label: "Mouse Pads",
    kind: "category",
    body: (
      <>
        <rect x="2.5" y="6" width="19" height="13" rx="2" />
        <rect x="12.5" y="9" width="5" height="7.5" rx="2.5" />
        <path d="M15 9v2.5" />
      </>
    ),
  },
  "computer-hardware:headsets": {
    label: "Headsets & Earphones",
    kind: "category",
    body: (
      <>
        <path d="M5 13a7 7 0 0 1 14 0" />
        <rect x="3" y="13" width="4" height="7" rx="1.5" />
        <rect x="17" y="13" width="4" height="7" rx="1.5" />
        <path d="M7 18.5q2 3 5.5 3" />
      </>
    ),
  },
  "computer-hardware:speakers": {
    label: "Speakers",
    kind: "category",
    body: (
      <>
        <rect x="6" y="2.5" width="12" height="19" rx="1.5" />
        <circle cx="12" cy="8" r="2" />
        <circle cx="12" cy="15.5" r="3.5" />
      </>
    ),
  },
  "computer-hardware:microphones": {
    label: "Microphones",
    kind: "category",
    body: (
      <>
        <rect x="8.5" y="2.5" width="7" height="11" rx="3.5" />
        <path d="M10.5 6h3M10.5 8.5h3" />
        <path d="M6 10.5a6 6 0 0 0 12 0M12 16.5V21M8 21h8" />
      </>
    ),
  },
  "computer-hardware:webcams-streaming": {
    label: "Webcams & Streaming",
    kind: "category",
    body: (
      <>
        <rect x="4" y="5" width="16" height="9" rx="4.5" />
        <circle cx="12" cy="9.5" r="2.5" />
        <path d="M17 9.5h0M10 14v4M14 14v4M3.5 21.5V18h17v3.5" />
      </>
    ),
  },
  "computer-hardware:gamepads": {
    label: "Gamepads & Controllers",
    kind: "category",
    body: (
      <>
        <path d="M7.5 7.5h9a4 4 0 0 1 3.9 3.1l1 4.9a2.5 2.5 0 0 1-4.2 2.3L15 16H9l-2.2 1.8a2.5 2.5 0 0 1-4.2-2.3l1-4.9A4 4 0 0 1 7.5 7.5z" />
        <path d="M7.5 10.5v3M6 12h3M15.5 11h0M17.5 13h0" />
      </>
    ),
  },
  "computer-hardware:graphic-tablets": {
    label: "Graphic Tablets",
    kind: "category",
    body: (
      <>
        <rect x="2.5" y="9.5" width="16" height="11" rx="1.5" />
        <path d="M5 12.5v5" />
        <path d="M13 10l6-6a1.41 1.41 0 0 1 2 2l-6 6-3 1z" />
      </>
    ),
  },

  // -------------------------------------------------------------- networking
  "computer-hardware:routers": {
    label: "Routers & Access Points",
    kind: "category",
    body: (
      <>
        <rect x="3" y="12" width="18" height="7" rx="1.5" />
        <path d="M6.5 12V4M17.5 12V4" />
        <path d="M7 15.5h0M10 15.5h0M13 15.5h0" />
        <path d="M9.5 7.5a3.5 3.5 0 0 1 5 0M12 9.5h0" />
      </>
    ),
  },
  "computer-hardware:network-switches": {
    label: "Switches",
    kind: "category",
    body: (
      <>
        <rect x="2" y="8" width="20" height="8" rx="1" />
        <path d="M4.5 10.5h2V13h-2zM8.5 10.5h2V13h-2zM12.5 10.5h2V13h-2zM16.5 10.5h2V13h-2z" />
      </>
    ),
  },
  "computer-hardware:network-adapters": {
    label: "Network Adapters",
    kind: "category",
    body: (
      <>
        <path d="M3 3h2.5M3 3v17" />
        <rect x="5" y="6" width="15" height="9" rx="1" />
        <rect x="11" y="8.5" width="4" height="4" rx="0.5" />
        <path d="M10 15v2.5h7V15" />
      </>
    ),
  },
  "computer-hardware:network-cables": {
    label: "Network Cables",
    kind: "category",
    body: (
      <>
        <rect x="7" y="3" width="10" height="11" rx="1" />
        <path d="M9.5 5.5v3M12 5.5v3M14.5 5.5v3" />
        <path d="M9 14v3h6v-3M12 17v7" />
      </>
    ),
  },

  // ------------------------------------------------------------- accessories
  "computer-hardware:cables-adapters": {
    label: "Cables, Adapters & Hubs",
    kind: "category",
    body: (
      <>
        <rect x="8" y="2.5" width="8" height="6" rx="0.5" />
        <path d="M10 5.5h1M13 5.5h1" />
        <rect x="7" y="8.5" width="10" height="8" rx="1.5" />
        <path d="M12 16.5V24" />
      </>
    ),
  },
  "computer-hardware:laptop-accessories": {
    label: "Laptop Accessories",
    kind: "category",
    body: (
      <>
        <rect x="2.5" y="7" width="19" height="13" rx="2" />
        <path d="M8.5 7V4.5h7V7" />
        <path d="M5 10h14M16 10v2.5" />
      </>
    ),
  },
};

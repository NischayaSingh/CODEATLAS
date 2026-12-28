import React from "react";

// One drawing style for every icon: a 24-unit grid, drawn in line.
const paths = {
  explore: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z M15.5 8.5l-2 5-5 2 2-5Z",
  trace:
    "M6 20a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z M18 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z M8 18h7a3 3 0 0 0 3-3V8",
  impact:
    "M12 13.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z M12 17.5a5.5 5.5 0 1 0 0-11 5.5 5.5 0 0 0 0 11Z M12 21.5a9.5 9.5 0 1 0 0-19 9.5 9.5 0 0 0 0 19Z",
  history: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z M12 7v5l3 2",
  modernize: "M12 3l9 5-9 5-9-5Z M3 12.5l9 5 9-5 M3 17l9 5 9-5",
  trust: "M12 3l8 3v5c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6Z M9 12l2 2 4-4",
  refresh:
    "M20 11a8 8 0 0 0-14.3-4L4 9 M4 4v5h5 M4 13a8 8 0 0 0 14.3 4L20 15 M20 20v-5h-5",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14Z M20 20l-4-4",
  plus: "M12 5v14 M5 12h14",
  sun: "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z M12 2v2 M12 20v2 M4.9 4.9l1.4 1.4 M17.7 17.7l1.4 1.4 M2 12h2 M20 12h2 M4.9 19.1l1.4-1.4 M17.7 6.3l1.4-1.4",
  moon: "M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5Z",
  help: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z M9.5 9.5a2.5 2.5 0 1 1 3.6 2.2c-.7.4-1.1.9-1.1 1.6v.2 M12 17h.01",
  link: "M10 14a4 4 0 0 0 5.7 0l3-3A4 4 0 0 0 13 5.3l-1 1 M14 10a4 4 0 0 0-5.7 0l-3 3A4 4 0 0 0 11 18.7l1-1",
  download: "M12 4v11 M7 11l5 5 5-5 M5 20h14",
  upload: "M12 16V5 M7 9l5-5 5 5 M5 20h14",
  spark:
    "M11 4l1.7 4.8 4.8 1.7-4.8 1.7L11 17l-1.7-4.8-4.8-1.7 4.8-1.7Z M18.5 15v4 M16.5 17h4",
  folder:
    "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z",
  file: "M7 3h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z M14 3v5h5",
  flag: "M6 21V4 M6 4h11l-2 4 2 4H6",
  tour: "M9 4l6 2 5-2v14l-5 2-6-2-5 2V6Z M9 4v14 M15 6v14",
  close: "M6 6l12 12 M18 6L6 18",
  check: "M5 12l5 5 9-10",
  send: "M5 12h14 M13 6l6 6-6 6",
  plane: "M21 3L3 10.5l6.5 3 3 6.5Z M21 3L9.5 13.5",
  alert: "M12 4l9 16H3Z M12 10v4 M12 17h.01",
  panel: "M4 5h16v14H4Z M9 5v14",
  trash: "M4 7h16 M9 7V4h6v3 M6 7l1 13h10l1-13 M10 11v5 M14 11v5",
  more: "M5 12h.01 M12 12h.01 M19 12h.01",
  code: "M9 8l-4 4 4 4 M15 8l4 4-4 4",
  cube: "M12 3l8 4.5v9L12 21l-8-4.5v-9Z M4 7.5l8 4.5 8-4.5 M12 12v9",
  widen: "M14 5h5v5 M19 5l-6 6 M10 19H5v-5 M5 19l6-6",
  people:
    "M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z M3.5 20v-2a4.5 4.5 0 0 1 4.5-4.5h2a4.5 4.5 0 0 1 4.5 4.5v2 M16 5.3a3 3 0 0 1 0 5.4 M17 13.8a4.5 4.5 0 0 1 3.5 4.2v2",
  share:
    "M17 8a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z M7 14.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z M17 21a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z M9.3 10.9l5.4-3.6 M9.3 13.1l5.4 3.6",
  chevron: "M6 9l6 6 6-6",
  pause: "M8.5 5v14 M15.5 5v14",
  play: "M8 5l11 7-11 7Z",
  mark: "M12 5a7 7 0 1 0 0 14 7 7 0 0 0 0-14Z M12 2v6 M12 16v6 M2 12h6 M16 12h6",
} as const;

export type IconName = keyof typeof paths;

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg
      className="icon"
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={name === "more" ? 2.6 : 1.7}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={paths[name]} />
    </svg>
  );
}

/** The shortcut as this computer writes it. */
export const shortcut = (key: string) =>
  (/Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl ") + key;

import React from "react";

// Windows asks for less motion when "Animation effects" is off, which battery savers
// and remote desktops also do, and macOS when "Reduce motion" is on.
const asks = matchMedia("(prefers-reduced-motion: reduce)");
const KEY = "codeatlas.motion";

function wasPaused() {
  try {
    return localStorage.getItem(KEY) === "off";
  } catch {
    return false;
  }
}

/** `paused`: the reader stopped everything that moves by itself.
 *  `less`: the computer asks for less motion, so the camera does not travel by
 *  itself, while planes and people, which are small, still move. */
let motion = { paused: wasPaused(), less: asks.matches };
const listeners = new Set<() => void>();
function change(next: Partial<typeof motion>) {
  motion = { ...motion, ...next };
  listeners.forEach((tell) => tell());
}
asks.addEventListener("change", () => change({ less: asks.matches }));

export const useMotion = () =>
  React.useSyncExternalStore(
    (tell) => {
      listeners.add(tell);
      return () => {
        listeners.delete(tell);
      };
    },
    () => motion,
  );

export function pauseMotion(paused: boolean) {
  try {
    localStorage.setItem(KEY, paused ? "off" : "on");
  } catch {
    /* The choice then lasts until the page is closed. */
  }
  change({ paused });
}

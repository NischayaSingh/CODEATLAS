import React from "react";

/** How much of the height it takes, in percent: at first, at least and at most. */
const USUAL = 36;
const LEAST = 12;
const MOST = 80;
/** Pulled down further than this, it goes away. */
const GONE = 6;
const KEY = "codeatlas.impact.map";

const clamp = (n: number) => Math.max(LEAST, Math.min(MOST, n));

/** What was chosen last time, so that it need not be set again for each project. */
function kept() {
  try {
    const [share, shown] = (localStorage.getItem(KEY) ?? "").split(" ");
    return { share: clamp(Number(share) || USUAL), shown: shown !== "off" };
  } catch {
    return { share: USUAL, shown: true };
  }
}

/** The part below the editor. The reader sets how much room it takes from the code, by
 *  pulling its upper edge, and can put it away. */
export default function LowerPanel({
  title,
  className = "",
  children,
}: {
  title: string;
  className?: string;
  children: React.ReactNode;
}) {
  const [now, set] = React.useState(kept);
  const { share, shown } = now;
  React.useEffect(() => {
    try {
      localStorage.setItem(KEY, Math.round(share) + (shown ? "" : " off"));
    } catch {
      // Without storage it is as high as usual the next time.
    }
  }, [share, shown]);
  const show = (shown: boolean) => set((last) => ({ ...last, shown }));
  return (
    <>
      <div className={"lower-bar" + (shown ? "" : " closed")}>
        <div
          className="lower-grip"
          role="separator"
          tabIndex={0}
          title="Drag to resize. Double-click for the usual height"
          aria-label={"Resize “" + title + "”"}
          aria-orientation="horizontal"
          aria-valuemin={0}
          aria-valuemax={MOST}
          aria-valuenow={shown ? Math.round(share) : 0}
          onPointerDown={(e) => {
            e.preventDefault();
            e.currentTarget.focus();
            e.currentTarget.setPointerCapture(e.pointerId);
          }}
          onPointerMove={(e) => {
            if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
            const box = e.currentTarget
              .closest(".bench-left")!
              .getBoundingClientRect();
            const at = (100 * (box.bottom - e.clientY)) / box.height;
            set((last) =>
              at < GONE
                ? { ...last, shown: false }
                : { share: clamp(at), shown: true },
            );
          }}
          onDoubleClick={() => set({ share: USUAL, shown: true })}
          onKeyDown={(e) => {
            const to = {
              ArrowUp: shown ? share + 4 : LEAST,
              ArrowDown: share - 4,
              Home: 0,
              End: MOST,
            }[e.key];
            if (to === undefined) return;
            e.preventDefault();
            set((last) =>
              to < LEAST
                ? { ...last, shown: false }
                : { share: clamp(to), shown: true },
            );
          }}
        />
        {!shown && <b>{title}</b>}
        <button aria-expanded={shown} onClick={() => show(!shown)}>
          {shown ? "Hide" : "Show"}
        </button>
      </div>
      {shown && (
        <div
          className={"lower-panel " + className}
          style={{ "--lower": share + "%" } as React.CSSProperties}
        >
          {children}
        </div>
      )}
    </>
  );
}

import React from "react";
import { createPortal } from "react-dom";
import { glyph, iconImages } from "./AtlasVisuals";
import type { Node } from "../../lib/client";

export function AtlasGroup({
  items,
  scope,
  inline,
  called = (n) => n.name,
  choose,
}: {
  items: Node[];
  scope: string;
  inline: boolean;
  /** What a node is called on the map. */
  called?: (node: Node) => string;
  choose: (node: Node) => void;
}) {
  const [open, setOpen] = React.useState(false),
    [query, search] = React.useState("");
  const anchor = React.useRef<HTMLButtonElement>(null),
    panel = React.useRef<HTMLDivElement>(null);
  const kind = items.every((n) => n.kind === items[0]?.kind)
    ? items[0]?.kind
    : "item";
  const title =
    items.length +
    " more " +
    kind +
    (items.length === 1 ? "" : "s") +
    " in " +
    scope +
    " — click to expand";
  React.useLayoutEffect(() => {
    if (!open) return;
    function place() {
      if (!anchor.current || !panel.current || inline) return;
      const r = anchor.current.getBoundingClientRect(),
        el = panel.current;
      el.style.left =
        Math.max(4, Math.min(innerWidth - el.offsetWidth - 4, r.left)) + "px";
      el.style.top =
        Math.max(4, Math.min(innerHeight - el.offsetHeight - 4, r.bottom + 4)) +
        "px";
    }
    function dismiss(e: PointerEvent) {
      if (
        !panel.current?.contains(e.target as Element) &&
        !anchor.current?.contains(e.target as Element)
      )
        setOpen(false);
    }
    function escape(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setOpen(false);
        anchor.current?.focus();
      }
    }
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("keydown", escape);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("keydown", escape);
    };
  }, [open, inline]);
  const list = (
    <div
      ref={panel}
      className={"atlas-group-list " + (inline ? "inline" : "floating")}
      aria-label={title}
    >
      <input
        aria-label="Search group"
        placeholder="Search items"
        value={query}
        onChange={(e) => search(e.target.value)}
      />
      {items
        .filter((n) =>
          (n.qualname + " " + n.name)
            .toLowerCase()
            .includes(query.toLowerCase()),
        )
        .map((n) => {
          const icon = glyph(n);
          return (
            <button
              key={n.id}
              title={n.qualname}
              onClick={() => {
                setOpen(false);
                choose(n);
              }}
            >
              {icon ? (
                <img
                  src={iconImages[icon].url}
                  width={14}
                  height={14}
                  alt={n.kind}
                />
              ) : (
                <b title={n.kind}>{n.kind === "function" ? "ƒ" : "◇"}</b>
              )}
              {called(n)} <small>{n.metrics?.sloc ?? 0} lines</small>
            </button>
          );
        })}
    </div>
  );
  return (
    <>
      <button
        ref={anchor}
        className="atlas-group-trigger"
        title={title}
        aria-expanded={open}
        onClick={() => {
          search("");
          setOpen(true);
        }}
      >
        +{items.length} more
      </button>
      {open && (inline ? list : createPortal(list, document.body))}
    </>
  );
}

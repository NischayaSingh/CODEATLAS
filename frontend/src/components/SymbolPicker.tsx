import React from "react";
import type { Atlas, Node } from "../lib/client";
import "../views/directions/path-view.css";

const HIDDEN = ["domain", "package"];
const STORES = ["table", "datafile", "common_block"];

function rank(n: Node, found: string) {
  const name = n.name.toLowerCase();
  const near = name === found ? 0 : name.startsWith(found) ? 1 : 2;
  return (name.includes(found) ? near : 3) + (n.layer === "test" ? 10 : 0);
}

/** Type to find a symbol. Only the best few matches are ever in the page. */
export default function SymbolPicker({
  label,
  value,
  graph,
  onPick,
}: {
  label: string;
  value: string;
  graph: Atlas;
  onPick: (id: string) => void;
}) {
  const [query, setQuery] = React.useState<string>();
  const chosen = graph.nodes.find((n) => n.id === value);
  const found = (query ?? "").trim().toLowerCase();
  const matches: Node[] = found
    ? graph.nodes
        .filter(
          (n) =>
            !HIDDEN.includes(n.kind) &&
            !(n.is_external && !STORES.includes(n.kind)) &&
            (n.qualname || n.name).toLowerCase().includes(found),
        )
        // The closest name first, and the code itself before its tests.
        .sort(
          (a, b) =>
            rank(a, found) - rank(b, found) || a.name.length - b.name.length,
        )
        .slice(0, 8)
    : [];
  const input = React.useRef<HTMLInputElement>(null);
  function take(id: string) {
    setQuery(undefined);
    input.current?.blur();
    onPick(id);
  }
  return (
    <label className="picker">
      {label}
      <input
        ref={input}
        type="search"
        aria-label={label}
        placeholder="Type a function, endpoint or table…"
        value={query ?? chosen?.name ?? ""}
        onFocus={(e) => e.target.select()}
        onChange={(e) => setQuery(e.target.value)}
        onBlur={() => setTimeout(() => setQuery(undefined), 150)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && matches[0]) take(matches[0].id);
          if (e.key === "Escape") setQuery(undefined);
        }}
      />
      {matches.length > 0 && (
        <span className="picker-matches">
          {matches.map((n) => (
            <button
              type="button"
              key={n.id}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => take(n.id)}
            >
              <b>{n.name}</b>
              <small>
                {n.kind.replace("_", " ")} {n.path && "· " + n.path}
              </small>
            </button>
          ))}
        </span>
      )}
    </label>
  );
}

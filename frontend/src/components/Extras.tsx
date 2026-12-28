import React, { useState } from "react";
import { currentDiagram, download, exportDrawing } from "../lib/diagramExport";
import { Icon } from "./Icons";
export function ExportMenu({ repo, level }: { repo: string; level: number }) {
  const [error, fail] = useState("");
  const menu = React.useRef<HTMLDetailsElement>(null);
  async function save(fmt: string) {
    try {
      fail("");
      // Vector formats export the diagram currently on screen, as drawn.
      const drawing = currentDiagram();
      if (drawing && (fmt === "svg" || fmt === "png" || fmt === "html")) {
        await exportDrawing(drawing, fmt);
        return;
      }
      if (fmt === "png") {
        const { toPng } = await import("html-to-image");
        const section = document.querySelector("main section") as HTMLElement;
        const url = await toPng(section, {
          backgroundColor: getComputedStyle(document.body)
            .getPropertyValue("--bg")
            .trim(),
        });
        download(await (await fetch(url)).blob(), "codeatlas.png");
        return;
      }
      const r = await fetch("/api/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo, level, format: fmt }),
      });
      if (!r.ok) throw Error("Export failed");
      download(
        await r.blob(),
        "codeatlas." + (fmt === "mermaid" ? "mmd" : fmt),
      );
    } catch (e) {
      fail(String(e));
    }
  }
  return (
    <>
      <details
        className="export-menu"
        ref={menu}
        onBlur={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget))
            e.currentTarget.open = false;
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.currentTarget.open = false;
            e.currentTarget.querySelector("summary")?.focus();
          }
        }}
      >
        <summary>
          <Icon name="download" size={16} />
          Export
        </summary>
        <div className="export-options">
          <small>SVG, PNG and HTML save the diagram on screen.</small>
          {["html", "svg", "png", "mermaid", "json", "md"].map((fmt) => (
            <button
              key={fmt}
              disabled={!repo}
              onClick={() => {
                if (menu.current) {
                  menu.current.open = false;
                  menu.current.querySelector("summary")?.focus();
                }
                void save(fmt);
              }}
            >
              {fmt === "mermaid" ? "Mermaid" : fmt.toUpperCase()}
            </button>
          ))}
        </div>
      </details>
      {error && <span role="alert">{error}</span>}
    </>
  );
}

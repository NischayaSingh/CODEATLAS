import React from "react";
import { createRoot } from "react-dom/client";
import MapView from "./src/views/atlas/Map";
import { api } from "./src/lib/client";
import "./src/styles/style.css";
const status = document.querySelector("output")!;
async function run() {
  const all = await api.GET("/repos");
  const repo = all.data?.find((r) => r.name === "django")?.id;
  if (!repo) throw Error("Run make demo before the benchmark.");
  const { data } = await api.GET("/repos/{repo}/graph", {
    params: { path: { repo } },
  });
  if (!data) throw Error("Graph unavailable");
  const degree = new Map<string, number>();
  for (const e of data.edges)
    for (const id of [e.src, e.dst]) degree.set(id, (degree.get(id) ?? 0) + 1);
  const nodes = data.nodes
    .sort((a, b) => (degree.get(b.id) ?? 0) - (degree.get(a.id) ?? 0))
    .slice(0, 10000);
  const keep = new Set(nodes.map((n) => n.id));
  const edges = data.edges
    .filter((e) => keep.has(e.src) && keep.has(e.dst))
    .slice(0, 30000);
  const label = nodes.length + " nodes · " + edges.length + " edges";
  status.textContent = label + " · warming up";
  createRoot(document.getElementById("bench")!).render(
    <MapView
      data={{ nodes, edges }}
      level={3}
      selected=""
      highlighted={[]}
      values={{}}
      onSelect={() => {}}
      onLevel={() => {}}
    />,
  );
  const canvas = await new Promise<HTMLCanvasElement>((resolve) => {
    function wait() {
      const el = document.querySelector("canvas");
      if (el) resolve(el);
      else requestAnimationFrame(wait);
    }
    wait();
  });
  await new Promise((r) => setTimeout(r, 2500));
  const start = performance.now();
  let frames = 0;
  function pointer(type: string, t: number) {
    canvas.dispatchEvent(
      new PointerEvent(type, {
        pointerId: 1,
        pointerType: "mouse",
        isPrimary: true,
        bubbles: true,
        button: 0,
        buttons: type === "pointerup" ? 0 : 1,
        clientX: 300 + Math.sin(t / 500) * 150,
        clientY: 250 + Math.sin(t / 400) * 70,
      }),
    );
  }
  pointer("pointerdown", 0);
  function frame(now: number) {
    frames++;
    const t = now - start;
    pointer("pointermove", t);
    canvas.dispatchEvent(
      new WheelEvent("wheel", {
        bubbles: true,
        cancelable: true,
        ctrlKey: true,
        deltaY: -2 * Math.cos(t / 500),
      }),
    );
    if (t < 4000) requestAnimationFrame(frame);
    else {
      pointer("pointerup", t);
      status.textContent =
        label +
        " · " +
        ((frames * 1000) / t).toFixed(1) +
        " animation frames/s during a 4 s pan + zoom";
    }
  }
  requestAnimationFrame(frame);
}
run().catch((e) => (status.textContent = String(e)));

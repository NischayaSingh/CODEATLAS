import { clampPan, fitScale } from "./atlasViewport";
import { createPortal } from "react-dom";
import React, { useRef, useEffect, useState } from "react";
type State = {
  x: number;
  y: number;
  scale: number;
  panX: number;
  panY: number;
  level: number;
  selected: string;
  presenting: boolean;
};
export function Camera({
  repo,
  level,
  selected,
  follow,
  children,
  skyline,
  toolbar,
  center,
  territory,
  reduced,
  extent,
  size,
  onRecenter,
  onZoomOut,
  onCamera,
  functionFit,
}: {
  repo?: string;
  level: number;
  selected: string;
  follow?: (level: number, id: string) => void;
  children: React.ReactNode;
  skyline: boolean;
  center?: [number, number];
  territory?: { w: number; h: number };
  reduced: boolean;
  extent: number[];
  size: number[];
  onRecenter: () => void;
  onZoomOut: () => void;
  onCamera: (value: { scale: number; x: number; y: number }) => void;
  functionFit: boolean;
  toolbar?: HTMLElement | null;
}) {
  const surface = useRef<HTMLDivElement>(null),
    socket = useRef<WebSocket>(),
    drag = useRef<number[]>(),
    scale = useRef(1),
    pos = useRef([0, 0]),
    cursor = useRef([0, 0]),
    last = useRef(0);
  const [role, setRole] = useState("Solo"),
    [peers, setPeers] = useState<Record<string, State>>({});
  const geometry = useRef({ extent, size });
  geometry.current = { extent, size };
  const minimum = () => {
    const { extent: e, size: v } = geometry.current;
    return e[0] && e[1] && v[0] && v[1]
      ? Math.min(1, fitScale(v[0], v[1], { w: e[0], h: e[1] }))
      : 1;
  };
  const animation = useRef(0);
  const apply = (x: number, y: number) => {
    const { extent, size } = geometry.current;
    scale.current = Math.min(8, Math.max(minimum(), scale.current));
    x = clampPan(x, size[0], extent[0] * scale.current);
    y = clampPan(y, size[1], extent[1] * scale.current);
    pos.current = [x, y];
    onCamera({ x, y, scale: scale.current });
  };
  const send = () => {
    const el = surface.current;
    if (!el || socket.current?.readyState !== 1) return;
    socket.current.send(
      JSON.stringify({
        x: cursor.current[0],
        y: cursor.current[1],
        scale: scale.current,
        panX: pos.current[0] / el.clientWidth,
        panY: pos.current[1] / el.clientHeight,
        level,
        selected,
        presenting: role === "Present",
      }),
    );
  };
  const latest = useRef({ send, follow });
  latest.current = { send, follow };
  useEffect(() => {
    setPeers({});
    if (!repo || role === "Solo") return;
    const ws = new WebSocket(
      (location.protocol === "https:" ? "wss://" : "ws://") +
        location.host +
        "/api/ws/room/" +
        repo,
    );
    socket.current = ws;
    ws.onopen = () => latest.current.send();
    ws.onmessage = (e) => {
      const { user, state } = JSON.parse(e.data);
      setPeers((old) => {
        const next = { ...old };
        if (state) next[user] = state;
        else delete next[user];
        return next;
      });
      const el = surface.current;
      if (role === "Follow" && state?.presenting && el) {
        scale.current = state.scale;
        apply(state.panX * el.clientWidth, state.panY * el.clientHeight);
        latest.current.follow?.(state.level, state.selected);
      }
    };
    const timer = setInterval(() => latest.current.send(), 2000);
    return () => {
      clearInterval(timer);
      ws.close();
    };
  }, [role, repo]);
  useEffect(() => {
    latest.current.send();
  }, [selected, level]);
  const recentered = useRef(false);
  const lastSelection = useRef("");
  const beforeSelection = useRef<{ scale: number; x: number; y: number }>();
  const fitBase = useRef(1);
  const lastRepo = useRef(repo);
  React.useLayoutEffect(() => {
    const el = surface.current!;
    cancelAnimationFrame(animation.current);
    const frame = requestAnimationFrame(() => {
      const container = el.parentElement!;
      if (
        container.clientWidth !== size[0] ||
        container.clientHeight !== size[1]
      )
        return;
      if (lastRepo.current !== repo) beforeSelection.current = undefined;
      if (!selected && beforeSelection.current) {
        const saved = beforeSelection.current;
        beforeSelection.current = undefined;
        lastSelection.current = "";
        scale.current = saved.scale;
        apply(saved.x, saved.y);
        latest.current.send();
        return;
      }
      if (selected && !beforeSelection.current)
        beforeSelection.current = {
          scale: scale.current,
          x: pos.current[0],
          y: pos.current[1],
        };
      if (lastSelection.current !== selected || lastRepo.current !== repo) {
        recentered.current = false;
        fitBase.current = scale.current;
      }
      if (lastRepo.current !== repo || skyline) scale.current = 1;
      lastRepo.current = repo;
      lastSelection.current = selected;
      if (role === "Follow") return;
      el.style.transition = "";
      if (
        !skyline &&
        !recentered.current &&
        center &&
        territory &&
        territory.w > 0 &&
        territory.h > 0
      ) {
        const [cx, cy] = center,
          z = scale.current;
        const comfortable =
          Math.abs(cx * z + pos.current[0]) + (territory.w * z) / 2 <=
            size[0] / 2 - 12 &&
          Math.abs(cy * z + pos.current[1]) + (territory.h * z) / 2 <=
            size[1] / 2 - 12 &&
          territory.w * z >= 68 &&
          territory.h * z >= 24;
        if (comfortable) return;
        const goal = Math.max(
          minimum(),
          Math.min(
            functionFit ? 4 : 8,
            fitBase.current * 1.3,
            fitScale(container.clientWidth, container.clientHeight, territory),
          ),
        );
        const start = performance.now(),
          from = scale.current,
          [px, py] = pos.current;
        const tick = (now: number) => {
          const t = reduced ? 1 : Math.min(1, (now - start) / 250),
            k = 1 - (1 - t) ** 3;
          scale.current = from + (goal - from) * k;
          apply(
            px + (-center[0] * goal - px) * k,
            py + (-center[1] * goal - py) * k,
          );
          if (t < 1) animation.current = requestAnimationFrame(tick);
          else latest.current.send();
        };
        tick(start);
      } else apply(pos.current[0], pos.current[1]);
      latest.current.send();
    });
    return () => {
      cancelAnimationFrame(frame);
      cancelAnimationFrame(animation.current);
    };
  }, [
    size,
    center?.[0],
    center?.[1],
    territory?.w,
    territory?.h,
    functionFit,
    extent[0],
    extent[1],
    selected,
    repo,
    skyline,
    reduced,
    role,
  ]);
  function recenter() {
    cancelAnimationFrame(animation.current);
    recentered.current = true;
    if (surface.current) surface.current.style.transition = "";
    scale.current = minimum();
    apply(0, 0);
    onRecenter();
    send();
  }
  useEffect(() => {
    const el = surface.current!;
    const wheel = (e: WheelEvent) => {
      if (skyline || (e.target as Element).closest(".atlas-group-list")) return;
      el.style.transition = reduced ? "" : "transform 100ms ease-out";
      e.preventDefault();
      e.stopPropagation();
      if (role === "Follow") return;
      cancelAnimationFrame(animation.current);
      scale.current = Math.min(
        8,
        Math.max(
          minimum(),
          scale.current *
            Math.max(1 / 2.5, Math.min(2.5, Math.exp(-e.deltaY * 0.003))),
        ),
      );
      apply(pos.current[0], pos.current[1]);
      latest.current.send();
    };
    let distance = 0,
      pinchStart = 1;
    const pinch = (e: TouchEvent) => {
      if (skyline || role === "Follow" || e.touches.length !== 2) {
        distance = 0;
        return;
      }
      e.preventDefault();
      drag.current = undefined;
      cancelAnimationFrame(animation.current);
      const [a, b] = Array.from(e.touches),
        d = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
      if (!distance) pinchStart = scale.current;
      if (distance && d) {
        scale.current = Math.max(
          pinchStart / 2.5,
          Math.min(pinchStart * 2.5, (scale.current * d) / distance),
        );
        apply(...(pos.current as [number, number]));
        latest.current.send();
      }
      distance = d;
    };
    const end = () => {
      distance = 0;
    };
    el.addEventListener("touchmove", pinch, { passive: false });
    el.addEventListener("touchend", end);
    el.addEventListener("touchcancel", end);
    el.addEventListener("wheel", wheel, { passive: false });
    return () => {
      el.removeEventListener("wheel", wheel);
      el.removeEventListener("touchmove", pinch);
      el.removeEventListener("touchend", end);
      el.removeEventListener("touchcancel", end);
    };
  }, [role, skyline]);
  return (
    <>
      <div
        ref={surface}
        style={{
          position: "absolute",
          inset: 0,
          willChange: "transform",
          touchAction: "none",
        }}
        onPointerDownCapture={(e) => {
          if ((e.target as Element).closest("button,input,.atlas-group-list"))
            return;
          cancelAnimationFrame(animation.current);
          e.currentTarget.style.transition = "";
          if (!skyline && role !== "Follow" && e.button === 0) {
            drag.current = [
              e.clientX - pos.current[0],
              e.clientY - pos.current[1],
            ];
            if (e.isTrusted)
              (e.target as Element).setPointerCapture(e.pointerId);
          }
        }}
        onPointerMoveCapture={(e) => {
          const rect = e.currentTarget.parentElement!.getBoundingClientRect();
          if (drag.current && e.buttons) {
            const [x, y] = drag.current;
            apply(e.clientX - x, e.clientY - y);
            e.stopPropagation();
          }
          if (role !== "Solo" && performance.now() - last.current > 40) {
            last.current = performance.now();
            cursor.current = [
              Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width)),
              Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height)),
            ];
            send();
          }
        }}
        onPointerUpCapture={() => {
          drag.current = undefined;
          send();
        }}
        onPointerCancel={() => (drag.current = undefined)}
      >
        {children}
      </div>
      {repo &&
        toolbar &&
        createPortal(
          <div className="room">
            {createPortal(
              <select
                aria-label="War-Room"
                value={role}
                onChange={(e) => setRole(e.target.value)}
              >
                <option value="Solo">War-Room · off</option>
                <option>Join</option>
                <option>Present</option>
                <option>Follow</option>
              </select>,
              document.getElementById("atlas-live-room") ?? toolbar,
            )}
            <button aria-label="Recenter" title="Recenter" onClick={recenter}>
              ⌖
            </button>
            <button
              aria-label="Zoom out"
              title="Zoom out"
              onClick={() => {
                recenter();
                onZoomOut();
              }}
            >
              −
            </button>
          </div>,
          toolbar,
        )}
      {!toolbar && (
        <div className="atlas-recenter">
          <button onClick={recenter}>Recenter</button>
          <button
            aria-label="Zoom out"
            title="Zoom out"
            onClick={() => {
              recenter();
              onZoomOut();
            }}
          >
            −
          </button>
        </div>
      )}
      {Object.entries(peers).map(([id, s]) => (
        <span
          className="peer"
          key={id}
          style={{ left: s.x * 100 + "%", top: s.y * 100 + "%" }}
        >
          ➤ {s.presenting ? "Presenter" : id.slice(0, 4)}
        </span>
      ))}
    </>
  );
}

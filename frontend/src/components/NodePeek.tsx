import { AnswerText } from "./AnswerText";
import React from "react";
import { createPortal } from "react-dom";
import type { Node } from "../lib/client";
import { glyph, iconImages } from "../views/atlas/AtlasVisuals";
import "./node-peek.css";

type Target = {
  id: string;
  x: number;
  y: number;
  menu: boolean;
  left?: number;
  canvas?: HTMLElement;
};
export type PeekAction =
  | "Open code"
  | "What could break?"
  | "Directions from here"
  | "Explain"
  | "Export selection"
  | "Trace process"
  | "Show dependencies";
export function useNodePeek(repo: string, view: string) {
  const [target, show] = React.useState<Target | null>(null);
  const current = React.useRef<Target | null>(null);
  const pending = React.useRef<Target | null>(null);
  const pinned = React.useRef(false);
  const overCard = React.useRef(false);
  const opening = React.useRef<ReturnType<typeof setTimeout>>();
  const closing = React.useRef<ReturnType<typeof setTimeout>>();
  function cancelClose() {
    clearTimeout(closing.current);
    closing.current = undefined;
  }
  function close() {
    clearTimeout(opening.current);
    cancelClose();
    pending.current = current.current = null;
    pinned.current = overCard.current = false;
    show(null);
  }
  React.useEffect(() => {
    close();
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    const outside = (event: PointerEvent) => {
      if (!(
        event.target instanceof Element && event.target.closest(".node-peek")
      ))
        close();
    };
    window.addEventListener("keydown", escape);
    document.addEventListener("pointerdown", outside, true);
    return () => {
      clearTimeout(opening.current);
      cancelClose();
      window.removeEventListener("keydown", escape);
      document.removeEventListener("pointerdown", outside, true);
    };
  }, [repo, view]);
  function pin(id: string, x: number, y: number, menu = false) {
    close();
    pinned.current = true;
    current.current = { id, x, y, menu };
    show(current.current);
  }
  function leave() {
    if (pinned.current || overCard.current) return;
    if (view === "Atlas") {
      close();
      return;
    }
    clearTimeout(opening.current);
    pending.current = null;
    if (current.current && closing.current === undefined)
      closing.current = setTimeout(close, 250);
  }
  function enter(
    id: string,
    x: number,
    y: number,
    menu = false,
    left?: number,
    canvas?: HTMLElement,
  ) {
    if (menu) {
      pin(id, x, y, true);
      return;
    }
    if (pinned.current || overCard.current) return;
    cancelClose();
    if (current.current?.id === id) return;
    if (pending.current?.id === id) {
      pending.current.x = x;
      pending.current.y = y;
      return;
    }
    close();
    pending.current = { id, x, y, menu: false, left, canvas };
    opening.current = setTimeout(() => {
      current.current = pending.current;
      pending.current = null;
      show(current.current);
    }, 300);
  }
  function hold() {
    overCard.current = true;
    cancelClose();
  }
  function leaveCard() {
    overCard.current = false;
    leave();
  }
  function pinCard() {
    hold();
    if (view !== "Atlas") pinned.current = true;
  }
  return { target, enter, leave, close, hold, leaveCard, pin, pinCard };
}
export type PeekController = ReturnType<typeof useNodePeek>;

export function NodePeek({
  peek,
  node,
  repo,
  act,
  findCitation,
  selectCitation,
}: {
  peek: PeekController;
  node?: Node;
  repo: string;
  findCitation: (id: string) => Node | undefined;
  selectCitation: (id: string) => void;
  act: (action: PeekAction, node: Node) => void;
}) {
  const target = peek.target;
  const ref = React.useRef<HTMLDivElement>(null);
  const [summary, setSummary] = React.useState("");
  const [status, setStatus] = React.useState<
    "loading" | "empty" | "ready" | "error"
  >("loading");
  const request = React.useRef<AbortController>();
  async function loadSummary(generate = false) {
    request.current?.abort();
    if (!target || target.menu) return;
    const controller = new AbortController();
    request.current = controller;
    setStatus("loading");
    try {
      const endpoint = generate ? "explain" : "cached-explanation";
      const response = await fetch(
        "/api/ai/" +
          endpoint +
          "/" +
          encodeURIComponent(target.id) +
          "?" +
          new URLSearchParams({ repo }),
        { signal: controller.signal },
      );
      if (!response.ok) throw Error();
      const answer = await response.json();
      if (controller.signal.aborted) return;
      const line = answer?.answer_md?.trim().split(/\r?\n/)[0];
      setSummary(line ?? "");
      setStatus(line ? "ready" : "empty");
    } catch {
      if (!controller.signal.aborted) setStatus("error");
    }
  }
  React.useLayoutEffect(() => {
    setSummary("");
    void loadSummary();
    return () => request.current?.abort();
  }, [target, repo]);
  React.useLayoutEffect(() => {
    const el = ref.current;
    if (!target || !el) return;
    const place = () => {
      const rect = target.canvas?.getBoundingClientRect();
      const left = Math.max(0, rect?.left ?? 0),
        top = Math.max(0, rect?.top ?? 0);
      const right = Math.min(
        document.documentElement.clientWidth,
        rect?.right ?? Infinity,
      );
      const bottom = Math.min(window.innerHeight, rect?.bottom ?? Infinity);
      el.style.maxWidth = Math.max(0, right - left - 8) + "px";
      el.style.maxHeight = Math.max(0, bottom - top - 8) + "px";
      const x =
        target.x + el.offsetWidth > right
          ? (target.left ?? target.x) - el.offsetWidth + 4
          : target.x - 4;
      const y =
        target.y + el.offsetHeight > bottom
          ? target.y - el.offsetHeight + 4
          : target.y - 4;
      el.style.left =
        Math.max(left + 4, Math.min(right - el.offsetWidth - 4, x)) + "px";
      el.style.top =
        Math.max(top + 4, Math.min(bottom - el.offsetHeight - 4, y)) + "px";
    };
    place();
    const resize = new ResizeObserver(place);
    resize.observe(el);
    if (target.canvas) resize.observe(target.canvas);
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    return () => {
      resize.disconnect();
      window.removeEventListener("scroll", place, true);
      window.removeEventListener("resize", place);
    };
  }, [target, node]);
  if (!target || !node) return null;
  const icon = glyph(node);
  const actions: PeekAction[] = [
    "Open code",
    "What could break?",
    "Directions from here",
  ];
  if (target.menu) actions.push("Explain", "Export selection");
  return createPortal(
    <div
      ref={ref}
      className="node-peek"
      role="group"
      aria-label={target.menu ? "Node actions" : "Node preview"}
      onPointerEnter={peek.hold}
      onPointerDownCapture={peek.pinCard}
      onPointerLeave={peek.leaveCard}
      onContextMenu={(e) => e.preventDefault()}
    >
      <strong>
        {icon ? (
          <img src={iconImages[icon].url} alt={node.kind} />
        ) : (
          <span title={node.kind}>
            {(
              {
                function: "ƒ",
                method: "ƒ",
                file: "▧",
                module: "▦",
                domain: "⬡",
              } as Record<string, string>
            )[node.kind] ?? "◇"}
          </span>
        )}{" "}
        {node.name}
      </strong>
      {!target.menu && (
        <>
          {status === "ready" ? (
            <p>
              <AnswerText
                text={summary}
                find={findCitation}
                pick={(key) => {
                  selectCitation(key);
                  peek.close();
                }}
              />
            </p>
          ) : (
            <div className="peek-summary">
              <small>
                {status === "loading"
                  ? "Loading summary…"
                  : status === "error"
                    ? "Summary unavailable"
                    : "No summary yet"}
              </small>
              {status !== "loading" && (
                <button onClick={() => void loadSummary(true)}>Generate</button>
              )}
            </div>
          )}
          <small>
            Used by {node.metrics?.fan_in ?? 0} · Uses{" "}
            {node.metrics?.fan_out ?? 0}
          </small>
        </>
      )}
      <div>
        {actions.map((action) => (
          <button
            key={action}
            disabled={action === "Open code" && !node.path}
            onClick={() => {
              act(action, node);
              peek.close();
            }}
          >
            {action}
          </button>
        ))}
      </div>
    </div>,
    document.body,
  );
}

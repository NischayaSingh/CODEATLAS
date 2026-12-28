import { AnswerText, AnswerLines } from "./AnswerText";
import { Icon } from "./Icons";
import React, { useState } from "react";
import type { components } from "../api/schema";
import { OfferCopilot } from "./Account";
import type { Atlas } from "../lib/client";
import "./copilot.css";
type Answer = components["schemas"]["Answer"];
type Hop = { from: string; to: string; text: string };
function routeHops(a: Answer, graph?: Atlas): Hop[] {
  const path = a.highlighted_path ?? [];
  const workflow = a.tool_trace.includes("get_exec_path");
  if (path.length < 2 && !workflow) return [];
  const lines = a.answer_md.split("\n");
  const pairs = lines.flatMap((text) => {
    const ids = Array.from(
      text.matchAll(/\[\[node:(.*?)\]\](?!\])/g),
      (m) => m[1],
    );
    return ids.length === 2 ? [{ from: ids[0], to: ids[1], text }] : [];
  });
  if (path.length < 2) return pairs;
  return path.slice(1).map((to, i) => {
    const from = path[i];
    const cited = pairs.find((h) => h.from === from && h.to === to);
    if (cited) return cited;
    const edge = graph?.edges.find((e) => e.src === from && e.dst === to);
    const relation =
      edge?.kind.toLowerCase().replaceAll("_", " ") ?? "leads to";
    return { from, to, text: `[[node:${from}]] ${relation} [[node:${to}]].` };
  });
}
const suggestions = [
  ["Overview", "What does this project do?"],
  ["Transaction workflow", "Explain the transaction workflow"],
  ["API to database", "How does data flow from API to database?"],
  ["Business rules", "What are the business rules?"],
  ["Riskiest code", "What is the riskiest code to change?"],
  ["Data stores", "Which tables are there and who writes them?"],
  ["Entry points", "List the entry points"],
];
// These only mean something once a piece of code is selected.
const aboutSelection = [
  ["Change impact", "Which modules are affected if this changes?"],
  ["Missing tests", "Which tests are missing for this?"],
  ["Who uses this?", "Who calls this selection?"],
  ["Dependencies", "Explain dependencies of this selection"],
];
const icons: Record<string, string> = {
  endpoint: "⇥",
  table: "▤",
  database: "▤",
  function: "ƒ",
  method: "ƒ",
  external_api: "☁",
  module: "▦",
  file: "▧",
  program: "▣",
  paragraph: "¶",
};
export default function Copilot({
  repo,
  selection,
  pick,
  highlight,
  graph,
  open,
  onClose,
  explainRequest,
  consumeExplain,
  context,
  clearContext,
  playHop,
}: {
  context?: { summary: string; selection: string };
  clearContext: () => void;
  graph?: Atlas;
  explainRequest?: { id: string; question?: string };
  consumeExplain: () => void;
  open: boolean;
  onClose: () => void;
  playHop: (from: string, to: string) => void;
  repo: string;
  selection: string;
  pick: (id: string) => void;
  highlight: (ids: string[]) => void;
}) {
  React.useLayoutEffect(() => {
    if (!open) return;
    const panel = document.getElementById("copilot-panel")!;
    const workspace = document.querySelector(".workspace-shell")!;
    const statusBar = document.querySelector("footer.status")!;
    function position() {
      const viewport = window.innerHeight;
      const bounds = panel.getBoundingClientRect();
      const map = workspace
        .querySelector(".atlas-frame .map")
        ?.getBoundingClientRect();
      const controls = workspace
        .querySelector(".atlas-controls")
        ?.getBoundingClientRect();
      let bottom =
        Math.min(viewport, statusBar.getBoundingClientRect().top) - 8;
      let top = 8;
      const limit = (map?.height ?? viewport) * 0.7;
      if (
        controls &&
        bounds.left < controls.right &&
        bounds.right > controls.left &&
        controls.top < bottom &&
        controls.bottom > top
      ) {
        // On a scrolled page the free space may be below the controls.
        if (controls.top - top >= Math.min(limit, bottom - controls.bottom))
          bottom = controls.top - 8;
        else top = controls.bottom + 8;
      }
      panel.style.bottom = Math.max(0, viewport - bottom) + "px";
      panel.style.maxHeight = Math.max(0, Math.min(limit, bottom - top)) + "px";
    }
    const sizes = new ResizeObserver(position);
    function observe() {
      sizes.disconnect();
      for (const element of [
        workspace,
        statusBar,
        ...Array.from(
          workspace.querySelectorAll(
            ".atlas-frame, .atlas-controls, .atlas-frame .map",
          ),
        ),
      ])
        sizes.observe(element);
      position();
    }
    observe();
    const changes = new MutationObserver(observe);
    changes.observe(workspace, { childList: true, subtree: true });
    window.addEventListener("scroll", position, true);
    window.addEventListener("resize", position);
    return () => {
      sizes.disconnect();
      changes.disconnect();
      window.removeEventListener("scroll", position, true);
      window.removeEventListener("resize", position);
    };
  }, [open]);
  const [a, answer] = useState<Answer>(),
    [partial, stream] = useState(""),
    [status, message] = useState("");
  const [step, setStep] = useState<number | null>(null);
  // The question being typed, and the one the answer below belongs to.
  const [draft, setDraft] = useState(""),
    [asked, setAsked] = useState("");
  const hops = React.useMemo(() => (a ? routeHops(a, graph) : []), [a, graph]);
  const nodes = React.useMemo(
    () => new Map(graph?.nodes.map((n) => [n.id, n])),
    [graph],
  );
  const callback = React.useRef(playHop);
  callback.current = playHop;
  React.useEffect(() => {
    if (step === null) return;
    const hop = hops[step];
    if (!open || !hop) {
      setStep(null);
      return;
    }
    callback.current(hop.from, hop.to);
    const timer = window.setTimeout(
      () => setStep(step + 1 < hops.length ? step + 1 : null),
      1200,
    );
    return () => window.clearTimeout(timer);
  }, [step, hops, open]);
  function inline(text: string) {
    return <AnswerText text={text} find={(id) => nodes.get(id)} pick={pick} />;
  }
  React.useEffect(() => {
    if (explainRequest) {
      consumeExplain();
      void send(
        explainRequest.question ?? "Explain selection",
        explainRequest.id || context?.selection,
        !!explainRequest.question,
      );
    }
  }, [explainRequest]);
  const requestNumber = React.useRef(0);
  async function send(
    query: string,
    target = selection || context?.selection,
    useContext = true,
  ) {
    const current = ++requestNumber.current;
    setStep(null);
    setAsked(query);
    answer(undefined);
    stream("");
    message("Consulting graph…");
    try {
      const res = await fetch("/api/ai/ask?stream=true", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          repo,
          selection: target,
          question:
            context && useContext
              ? (query + "\nView context: " + context.summary).slice(0, 4000)
              : query,
        }),
      });
      if (!res.ok || !res.body) throw Error("Copilot unavailable");
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buf = "";
      while (true) {
        const r = await reader.read();
        if (current !== requestNumber.current) {
          await reader.cancel();
          return;
        }
        if (r.done) break;
        buf += r.value;
        const blocks = buf.split("\n\n");
        buf = blocks.pop()!;
        for (const block of blocks) {
          const [event, data] = block.split("\n");
          const obj = JSON.parse(data.slice(6));
          if (event === "event: result") {
            answer(obj);
            highlight(obj.evidence_node_ids);
          } else stream((v) => v + obj);
        }
      }
      message("");
    } catch (e) {
      if (current === requestNumber.current) message(String(e));
    }
  }
  return (
    <div className="chat">
      <div className="copilot-heading">
        <h3>
          <Icon name="spark" size={17} />
          Ask AI
        </h3>
        <button
          type="button"
          aria-label="Close Copilot"
          title="Close"
          onClick={onClose}
        >
          <Icon name="close" size={16} />
        </button>
      </div>
      <form
        className="copilot-ask"
        onSubmit={(e) => {
          e.preventDefault();
          const question = draft.trim();
          if (!question || !repo) return;
          setDraft("");
          void send(question);
        }}
      >
        <input
          aria-label="Your question"
          placeholder={
            selection ? "Ask about the selection" : "Ask about this codebase"
          }
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        <button
          className="primary"
          aria-label="Ask"
          disabled={!repo || !draft.trim()}
        >
          <Icon name="send" size={16} />
        </button>
      </form>
      {context && (
        <div className="follow-context">
          <strong>Following up on this view</strong>
          <button aria-label="Clear view context" onClick={clearContext}>
            ×
          </button>
          <p>{inline(context.summary)}</p>
        </div>
      )}
      <div className="copilot-suggestions">
        {[
          ...(selection || context?.selection ? aboutSelection : []),
          ...suggestions,
        ].map(([label, query]) => (
          <button
            disabled={!repo || status.startsWith("Consulting")}
            key={query}
            title={query}
            onClick={() => send(query)}
          >
            {label}
          </button>
        ))}
      </div>
      {asked && <p className="copilot-asked">{asked.split("\n")[0]}</p>}
      {status && <p role="status">{status}</p>}
      {a ? (
        <div className="copilot-answer">
          <span className="answer-badge">
            {a.grounding === "grounded"
              ? "✓ Verified against source"
              : a.grounding === "partial"
                ? "Partly verified"
                : "No code cited"}{" "}
            · {a.mode}
            {a.cached ? " · cached" : ""}
          </span>
          <AnswerLines
            lines={a.answer_md
              .split("\n")
              .filter(
                (line) => line.trim() && !hops.some((h) => h.text === line),
              )}
            find={(id) => nodes.get(id)}
            pick={pick}
          />
          {hops.length > 0 && (
            <>
              <h4>Call path</h4>
              <ol className="hop-list">
                {hops.map((hop, i) => {
                  const kind = nodes.get(hop.to)?.kind ?? hop.to.split(":")[0];
                  return (
                    <li key={i} aria-current={step === i ? "step" : undefined}>
                      <span className="hop-number">{i + 1}</span>
                      <span className="hop-kind" aria-label={kind} title={kind}>
                        {icons[kind] ?? "◇"}
                      </span>
                      <span>{inline(hop.text)}</span>
                    </li>
                  );
                })}
              </ol>
              <button onClick={() => setStep(step === null ? 0 : null)}>
                {step === null ? "Play on map" : "Stop playback"}
              </button>
            </>
          )}
          <details>
            <summary>Show work</summary>
            {a.tool_trace.join(" → ")}
          </details>
        </div>
      ) : (
        <p>{inline(partial)}</p>
      )}
      <OfferCopilot />
    </div>
  );
}

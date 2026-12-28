import { AnswerText, AnswerLines } from "./AnswerText";
import { Icon } from "./Icons";
import React, { useState } from "react";
import type { components } from "../api/schema";
import { askName, useModel } from "../lib/assistant";
import { OfferCopilot } from "./Account";
import type { Atlas } from "../lib/client";
import "./copilot.css";
type Answer = components["schemas"]["Answer"];
// What stands behind an answer. Only a statement read from the code gets a tick.
const BADGES: Record<string, string> = {
  grounded: "✓ Read from the code",
  names: "Found by name only, not an answer",
  partial: "Partly checked against the code",
  ungrounded: "No code cited",
};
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
  ["What is this about?", "What does this project do?"],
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
  const [a, answer] = useState<Answer>(),
    [partial, stream] = useState(""),
    [status, message] = useState("");
  const model = useModel();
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
  const last = React.useRef<Parameters<typeof send>>();
  // Whoever turns a model on beside an answer of the rules wants that one from it.
  React.useEffect(() => {
    if (model && open && a && a.mode !== "model" && last.current)
      void send(...last.current);
  }, [model]);
  async function send(
    query: string,
    target = selection || context?.selection,
    useContext = true,
  ) {
    const current = ++requestNumber.current;
    last.current = [query, target, useContext];
    setStep(null);
    setAsked(query);
    answer(undefined);
    stream("");
    message(`Reading the code${model && " with " + model}…`);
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
      if (!res.ok || !res.body)
        throw Error("The question could not be answered. Try again.");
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
  const chosen = nodes.get(selection || context?.selection || "");
  const group = (title: string, questions: string[][]) => (
    <>
      <h4>{title}</h4>
      <div className="copilot-suggestions">
        {questions.map(([label, query]) => (
          <button
            disabled={!repo || status.startsWith("Reading")}
            key={query}
            title={query}
            onClick={() => send(query)}
          >
            {label}
          </button>
        ))}
      </div>
    </>
  );
  const ideas = (
    <>
      {chosen && group("About " + chosen.name, aboutSelection)}
      {group("About the project", suggestions)}
    </>
  );
  return (
    <div className="chat">
      <div className="copilot-top">
        <div className="copilot-heading">
          <h3>
            <Icon name="spark" size={17} />
            {askName(model)}
          </h3>
          <button
            type="button"
            aria-label="Close the answers"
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
              chosen ? "Ask about " + chosen.name : "Ask about this project"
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
        {model && (
          <p className="copilot-sent">
            Your question and the code it is about are sent to {model}.
          </p>
        )}
        <OfferCopilot />
      </div>
      <div className="copilot-body">
        {context && (
          <div className="follow-context">
            <strong>Following up on this view</strong>
            <button aria-label="Clear view context" onClick={clearContext}>
              ×
            </button>
            <p>{inline(context.summary)}</p>
          </div>
        )}
        {!asked && ideas}
        {asked && <p className="copilot-asked">{asked.split("\n")[0]}</p>}
        {status && <p role="status">{status}</p>}
        {a ? (
          <div className="copilot-answer">
            <span className="answer-badge" data-grounding={a.grounding}>
              {BADGES[a.grounding] ?? BADGES.ungrounded} ·{" "}
              {a.mode === "model"
                ? model || "AI model"
                : "by rules, no AI model"}
            </span>
            {a.note && <p className="answer-note">{a.note}</p>}
            <AnswerLines
              lines={a.answer_md
                .split("\n")
                .filter((line) => !hops.some((h) => h.text === line))}
              find={(id) => nodes.get(id)}
              pick={pick}
            />
            {hops.length > 0 && (
              <>
                <h4>Call path</h4>
                <ol className="hop-list">
                  {hops.map((hop, i) => {
                    const kind =
                      nodes.get(hop.to)?.kind ?? hop.to.split(":")[0];
                    return (
                      <li
                        key={i}
                        aria-current={step === i ? "step" : undefined}
                      >
                        <span className="hop-number">{i + 1}</span>
                        <span
                          className="hop-kind"
                          aria-label={kind}
                          title={kind}
                        >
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
          partial && <p>{inline(partial)}</p>
        )}
        {asked && (
          <details className="copilot-more">
            <summary>Other questions</summary>
            {ideas}
          </details>
        )}
      </div>
    </div>
  );
}

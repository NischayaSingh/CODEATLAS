import React, { useState } from "react";
import type { components } from "./api/schema";
type Answer = components["schemas"]["Answer"];
export default function Copilot({
  repo,
  selection,
  pick,
  highlight,
}: {
  repo: string;
  selection: string;
  pick: (id: string) => void;
  highlight: (ids: string[]) => void;
}) {
  const [q, question] = useState(""),
    [a, answer] = useState<Answer>(),
    [partial, stream] = useState(""),
    [status, message] = useState("");
  async function send(query: string) {
    question(query);
    answer(undefined);
    stream("");
    message("Consulting graph…");
    try {
      const res = await fetch("/api/ai/ask?stream=true", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo, selection, question: query }),
      });
      if (!res.ok || !res.body) throw Error("Copilot unavailable");
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buf = "";
      while (true) {
        const r = await reader.read();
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
      message(String(e));
    }
  }
  return (
    <div className="chat">
      <h3>Copilot</h3>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          send(q);
        }}
      >
        <textarea
          aria-label="Ask the graph"
          value={q}
          onChange={(e) => question(e.target.value)}
        />
        <button
          disabled={!repo || !q.trim() || status.startsWith("Consulting")}
        >
          Ask the graph
        </button>
      </form>
      {[
        "Explain the transaction workflow",
        "Which modules are affected if this changes?",
        "How does data flow from API to database?",
        "Explain dependencies of this selection",
      ].map((s) => (
        <button key={s} onClick={() => send(s)}>
          {s}
        </button>
      ))}
      <p>{status}</p>
      {a ? (
        <>
          <h4>
            {a.grounding} · {a.cached ? "cached" : a.mode}
          </h4>
          <div>
            {a.answer_md.split(/(\[\[node:.*?\]\])/g).map((v, i) =>
              v.startsWith("[[node:") ? (
                <button key={i} onClick={() => pick(v.slice(7, -2))}>
                  {v.slice(7, -2).split("#").pop()}
                </button>
              ) : (
                v
              ),
            )}
          </div>
          <details>
            <summary>Show work</summary>
            {a.tool_trace.join(" → ")}
          </details>
        </>
      ) : (
        <p>{partial}</p>
      )}
    </div>
  );
}

import React from "react";
import { blocks } from "../lib/answer";
import type { Node } from "../lib/client";

export function AnswerText({
  text,
  find,
  pick,
}: {
  text: string;
  find: (id: string) => Node | undefined;
  pick: (id: string) => void;
}) {
  // A streamed citation may end mid-token. Wait for its closing brackets.
  const complete = text
    .replace(/\[\[node:(?:(?!\]\]).)*\]?$/g, "")
    .replace(/\[\[(?:n(?:o(?:d(?:e)?)?)?)?$/, "");
  return (
    <>
      {/* A name may itself end in a bracket, as in list[str]. */}
      {complete.split(/(\[\[node:.+?\]\](?!\]))/g).map((part, i) => {
        if (!part.startsWith("[[node:")) return part;
        const id = part.slice(7, -2);
        const n = find(id);
        const name = n?.name || id.split("#").pop() || "Symbol";
        const label = /^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s/i.test(name)
          ? name
          : name
              .split(/[./\\]/)
              .filter(Boolean)
              .at(-1) || name;
        return (
          <button
            type="button"
            key={i}
            className="answer-node"
            title={n?.qualname || name}
            onClick={() => pick(id)}
          >
            {n?.kind === "file" ? name.split("/").pop() : label}
          </button>
        );
      })}
    </>
  );
}

/** Headings, steps, bullets, bold and code: the only markup answers use. Empty lines
 *  only separate, except in code. */
export function AnswerLines({
  lines,
  find,
  pick,
}: {
  lines: string[];
  find: (id: string) => Node | undefined;
  pick: (id: string) => void;
}) {
  const inline = (text: string) =>
    // Citations are matched too, so that nothing inside one reads as markup.
    text
      .split(/(`[^`]+`|\*\*.+?\*\*(?!\*)|\[\[node:.+?\]\](?!\]))/g)
      .map((part, i) => {
        if (/^`.+`$/.test(part))
          return <code key={i}>{part.slice(1, -1)}</code>;
        const bold = /^\*\*.+\*\*$/.test(part);
        const content = (
          <AnswerText
            key={i}
            text={bold ? part.slice(2, -2) : part}
            find={find}
            pick={pick}
          />
        );
        return bold ? <strong key={i}>{content}</strong> : content;
      });
  return (
    <>
      {blocks(lines).map((block, i) => {
        if ("code" in block)
          return (
            <pre key={i}>
              <code>
                <AnswerText text={block.code} find={find} pick={pick} />
              </code>
            </pre>
          );
        const { line } = block;
        if (line.startsWith("## "))
          return <h4 key={i}>{inline(line.slice(3))}</h4>;
        const item = line.match(/^(\d+\.|-) (.*)$/);
        if (!item) return <p key={i}>{inline(line)}</p>;
        return (
          <p key={i} className="answer-item">
            <span aria-hidden="true">{item[1] === "-" ? "•" : item[1]}</span>
            <span>{inline(item[2])}</span>
          </p>
        );
      })}
    </>
  );
}

import React from "react";
import type { components } from "../../api/schema";
import { Told } from "./Mend";

export type NewTest = components["schemas"]["NewTest"];

/** Something to put elsewhere, with the button that copies it. */
function Copied({ text, what }: { text: string; what: string }) {
  const [said, setSaid] = React.useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setSaid("Copied");
    } catch {
      setSaid("Copying is blocked by the browser");
    }
    setTimeout(() => setSaid(""), 2200);
  }
  return (
    <figure className="to-copy">
      <pre>{text}</pre>
      <button onClick={copy} aria-live="polite">
        {said || `Copy the ${what}`}
      </button>
    </figure>
  );
}

/** A test that the AI wrote, and what to do with it. Nobody has run it. */
export default function Written({ of }: { of: NewTest }) {
  const { install, run, path = "", code = "", assumes = [] } = of;
  if (of.status === "checker")
    return (
      <div className="new-test" role="status">
        <p>
          <b>TypeScript itself is the test here.</b> Your edit changes only
          types. They are gone when the code runs, so no written test can notice
          it. The type check can.
        </p>
        <ol>
          {install && (
            <li>
              From the top folder of the project, install TypeScript
              <Copied text={install} what="command" />
            </li>
          )}
          <li>
            Run the type check from the top folder of the project
            <Copied text={run ?? ""} what="command" />
          </li>
        </ol>
        <p>
          Run it on the original code and on your edit. An error that only your
          edit has names the line that no longer fits.
        </p>
        <p className="fine">
          CodeAtlas worked this out without AI, and did not run it.
        </p>
      </div>
    );
  if (of.status !== "answered")
    return (
      <div className="new-test" role="status">
        <p>
          {of.note || "The AI wrote no test."}
          {!!of.rejected?.length && " What was wrong with it:"}
        </p>
        {!!of.rejected?.length && (
          <ul className="plain">
            {[...new Set(of.rejected)].map((r) => (
              <li key={r}>{r}.</li>
            ))}
          </ul>
        )}
        <p>Try again, or write it by hand from the input above.</p>
      </div>
    );
  return (
    <div className="new-test" role="status">
      <p>
        <b>The test, not run yet.</b> <Told text={of.shows ?? ""} />
      </p>
      <ol>
        <li>
          Read it, and save it as a new file <code>{path}</code>
          <Copied text={code} what="test" />
        </li>
        {install && (
          <li>
            In the top folder of the project, install what it does not have yet
            <Copied text={install} what="command" />
          </li>
        )}
        <li>
          Run it from the top folder of the project
          <Copied text={run ?? ""} what="command" />
        </li>
      </ol>
      <p>
        It should pass with the original code and fail with your edit. If you
        meant the change, correct what the test expects.
      </p>
      {assumes.length > 0 && (
        <>
          <p>The AI could not see this, and took it for granted:</p>
          <ul className="plain">
            {assumes.map((a, i) => (
              <li key={i}>
                <Told text={a} />
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="fine">
        CodeAtlas checked that it can be parsed, that what it imports is there,
        and that it loads the file you edited
        {of.reaches
          ? " and gets to the edited code"
          : ". No way to the edited code itself was found, so make sure that it gets there"}
        . The commands are from CodeAtlas, not from the AI. By <b>{of.model}</b>
        {of.answered_by && ` (${of.answered_by})`} in {of.seconds} s
        {of.requests! > 1 && ", at the second try"}.
      </p>
    </div>
  );
}

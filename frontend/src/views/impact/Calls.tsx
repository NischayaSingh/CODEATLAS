import React from "react";
import { api } from "../../lib/client";
import type { components } from "../../api/schema";
import { Evidence, type Go } from "./Findings";

const VERDICTS: Record<string, string> = {
  fits: "Fits",
  broken: "Does not fit",
  unsure: "Not known",
};

/** Before any edit: whether the calls into this file fit what it asks for. */
export default function Calls({
  repo,
  path,
  go,
}: {
  repo: string;
  path: string;
  go: Go;
}) {
  const [found, setFound] = React.useState<
    components["schemas"]["Baseline"] | undefined
  >();
  React.useEffect(() => {
    let gone = false;
    setFound(undefined);
    api
      .GET("/drafts/baseline", { params: { query: { repo, path } } })
      .then(({ data }) => !gone && setFound(data))
      // It is only a help to begin with, so nothing is said when it fails.
      .catch(() => {});
    return () => {
      gone = true;
    };
  }, [repo, path]);
  if (!found?.count) return null;
  return (
    <>
      <h4>As it is now: calls into {path.split("/").pop()}</h4>
      <ul className="findings">
        {found.calls.slice(0, 6).map((c) => (
          <li
            key={c.call.path + c.call.line + c.target.id}
            className={
              { fits: "good", broken: "bad", unsure: "unsure" }[c.verdict]
            }
          >
            <b>
              {c.caller.name} → {c.target.name}{" "}
              <i className="tag">{VERDICTS[c.verdict]}</i>
            </b>
            {c.why && <p>{c.why}.</p>}
            <Evidence of={c.call} go={go} />
          </li>
        ))}
      </ul>
      {found.count > 6 && <p className="fine">And {found.count - 6} more.</p>}
    </>
  );
}

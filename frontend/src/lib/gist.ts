import React from "react";
import type { components } from "../api/schema";
import { api } from "./client";

export type Gist = components["schemas"]["Gist"];

const kept = new Map<string, Promise<Gist | undefined>>();

/** What a project is about. Asked once for each reading of the project, as the panel, the
 *  tour and Insights all show it. Null when it could not be made. */
export function useGist(repo: string, revision: number) {
  const [found, setFound] = React.useState<{
    key: string;
    gist: Gist | null;
  }>();
  const key = repo + " " + revision;
  React.useEffect(() => {
    if (!repo) return;
    let live = true;
    if (!kept.has(key)) {
      if (kept.size > 12) kept.clear();
      kept.set(
        key,
        api
          .GET("/repos/{repo}/gist", { params: { path: { repo } } })
          .then((r) => r.data)
          .catch(() => undefined),
      );
    }
    void kept.get(key)!.then((gist) => {
      if (!gist) kept.delete(key);
      if (live) setFound({ key, gist: gist ?? null });
    });
    return () => {
      live = false;
    };
  }, [repo, key]);
  return found?.key === key ? found.gist : undefined;
}

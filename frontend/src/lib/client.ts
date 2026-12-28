import createClient from "openapi-fetch";
import type { paths, components } from "../api/schema";
export const api = createClient<paths>({ baseUrl: "/api" });
export type Node = components["schemas"]["Node"];
export type Edge = components["schemas"]["Edge"];
export type Atlas = components["schemas"]["Atlas"];

/** Why the server did not hand out the text of a file, in plain words. */
export function refusal(error: unknown, status: number, instead = "") {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  if (typeof detail === "string") return detail;
  // Our own server always gives a reason. Without one, something before it refused.
  if (status !== 403) return `The code could not be loaded (${status}).`;
  return [
    "The server cannot hand out this file: a firewall in front of this site refuses requests for source code (403).",
    instead,
    "Whoever manages the site can " +
      (instead ? "also " : "") +
      "allow /api/source there.",
  ]
    .filter(Boolean)
    .join(" ");
}

import type { Atlas } from "./client";

/** A screen of a project, and what it shows there. */
export type Place = {
  view: string;
  /** Code to select, by its ID or its full name: the ID also holds the path, which
   *  differs between a sample and somebody's own copy of it. */
  at?: string;
  /** A guided example of AI Impact. */
  example?: string;
};

export const nodeAt = (graph: Atlas | undefined, at: string) =>
  at
    ? (graph?.nodes.find((n) => n.id === at) ??
      graph?.nodes.find((n) => n.qualname === at))
    : undefined;

/** Who uses CodeAtlas and for what. Each one opens a sample where it can be seen. */
export const SITUATIONS: {
  sample: string;
  who: string;
  title: string;
  text: string;
  action: string;
  place: Place;
}[] = [
  {
    sample: "sample-carddemo",
    who: "Banks and insurers with COBOL",
    title: "Change a rule in an old system",
    text: "Interest has to be worked out differently. See which batch job runs that code, which file it writes and which tests are missing.",
    action: "See it in a COBOL system",
    place: { view: "Impact", at: "CBACT04C.1300-COMPUTE-INTEREST" },
  },
  {
    sample: "sample-shop",
    who: "Developers and reviewers",
    title: "Check an edit before it goes live",
    text: "Someone changes one character in a payment rule. The code still runs and no call breaks. Find out who can no longer pay.",
    action: "Try it with AI Impact",
    place: { view: "AI Impact", example: "Payment limit, one character" },
  },
  {
    sample: "sample-healthchecks",
    who: "People new to a project",
    title: "Take over code you did not write",
    text: "The people who wrote it have left. Start with what it does, its main parts and where to begin reading.",
    action: "Open the summary",
    place: { view: "Insights" },
  },
  {
    sample: "sample-carddemo",
    who: "Teams that replace old software",
    title: "Move off a mainframe in steps",
    text: "Pick a part of the system. See what it shares with the rest, what can move first and what has to wait.",
    action: "See the plan",
    place: { view: "Modernize" },
  },
];

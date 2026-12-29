/** What can be said while an edited file cannot be parsed. Kept apart from the screens,
 *  so that a missing answer is never taken for a good one: "0 files" and "not known"
 *  look alike in the numbers that arrive, and must not on the screen. */
export type Diagnostic = {
  path: string;
  line: number;
  /** From 1, or 0 where the parser does not say. */
  column?: number;
  text: string;
  parser: string;
  source?: string;
  /** False if only CodeAtlas could not follow the file. */
  certain?: boolean;
  earlier?: boolean;
};
export type Syntax = {
  revision?: number;
  errors?: Diagnostic[];
  unchecked?: { path: string; why: string }[];
  headline?: string;
};

/** What was found out about the draft on the screen. An answer about another revision
 *  is no answer about this one, in neither direction. */
export const about = <T extends { revision?: number }>(
  found: T | undefined,
  tick: number,
) => (found?.revision === tick ? found : undefined);

/** The errors that a parser confirms. */
export const confirmed = (syntax?: Syntax) =>
  (syntax?.errors ?? []).filter((e) => e.certain !== false);

/** Edited files in which a syntax error could go unnoticed, and why. */
export const unverified = (syntax?: Syntax) => [
  ...(syntax?.unchecked ?? []),
  ...(syntax?.errors ?? [])
    .filter((e) => e.certain === false)
    .map((e) => ({ path: e.path, why: e.text })),
];

/** Files that stop when they are loaded. The others import what is missing within a
 *  function, and fail when they get there. */
export const atOnce = <T extends { late?: boolean }>(held: T[]) =>
  held.filter((h) => !h.late);

export const base = (path: string) => path.split("/").pop()!;
export function names(paths: string[]) {
  const all = [...new Set(paths.map(base))];
  const shown =
    all.length > 3 ? [...all.slice(0, 2), `${all.length - 2} more`] : all;
  return shown.length < 2
    ? (shown[0] ?? "")
    : shown.slice(0, -1).join(", ") + " and " + shown.at(-1);
}

/** Where the static preview stands. */
export type Status =
  | "none"
  | "checking"
  | "waiting"
  | "outdated"
  | "complete"
  | "incomplete"
  | "failed";
export function progress(now: {
  edited: number;
  auto: boolean;
  busy: boolean;
  failed: string;
  /** The answer about the draft on the screen, if there is one. */
  answer?: { complete: boolean };
  /** What the parsers say about the draft on the screen, if that is known. */
  syntax?: Syntax;
}): { status: Status; says: string } {
  const is = (status: Status, says: string) => ({ status, says });
  if (!now.edited) return is("none", "No edits yet");
  // Known before the analysis is, and true whatever becomes of that.
  if (now.syntax?.errors?.length) return is("incomplete", "Incomplete");
  if (now.busy) return is("checking", "Checking your edits…");
  if (now.failed)
    return is("failed", "Failed. Nothing is known about this edit");
  if (!now.answer)
    return now.auto
      ? is("waiting", "Waiting for you to pause…")
      : is("outdated", "Out of date");
  return now.answer.complete
    ? is("complete", "Up to date")
    : is("incomplete", "Up to date, but not everything could be checked");
}

type Measured = {
  measured?: "whole" | "part" | "none";
  covers?: string[];
  syntax?: Syntax;
  files: { path: string; estimate: number }[];
  reach: {
    downstream: number;
    total: number;
    edited: number;
    /** Those that break for certain. */
    certain?: number;
  };
  risk: { score: number; level: string };
  breaks: unknown[];
  unsettled: unknown[];
  complete: boolean;
  tests: unknown[];
  /** How many tests the project has at all. */
  project_tests?: number;
  report: { test_count: number };
  /** Files that cannot load while an edited one has a syntax error. */
  stopped?: { path: string; loads: string; late?: boolean }[];
};
export const scope = (a: Measured) => ({
  /** Whether a parser confirms every error, so that what needs these files stops. */
  sure:
    !!a.syntax?.errors?.length &&
    a.syntax.errors.every((e) => e.certain !== false),
  whole: (a.measured ?? "whole") === "whole",
  none: a.measured === "none",
  read: names(a.covers ?? []),
  unread: names((a.syntax?.errors ?? []).map((e) => e.path)),
});

const plural = (n: number, one: string) => n + " " + one + (n === 1 ? "" : "s");

/** The three numbers, or the words that take their place. */
export function numbers(a: Measured) {
  const { whole, none, sure, read, unread } = scope(a);
  const top = a.files[0];
  const held = atOnce(a.stopped ?? []);
  const level = a.risk.level === "None" ? "No effect found" : a.risk.level;
  const risk = {
    value: String(a.risk.score),
    note: whole
      ? level
      : sure
        ? "High until repaired"
        : level + ", provisional",
  };
  // What needs a file with a syntax error cannot load. That is known, and more than
  // nothing, whatever the edit will do once it is repaired.
  if (sure) {
    const all = new Set([...held, ...a.files].map((f) => f.path));
    const more = all.size - held.length;
    return {
      risk,
      reach: {
        value: held.length
          ? `${all.size} of ${a.reach.total}`
          : none
            ? "Itself"
            : String(all.size),
        note: held.length
          ? `${held.length} cannot load without ${unread}` +
            (more ? `, ${more} from ${read}` : "")
          : `No other file loads ${unread}`,
      },
      file: held.length
        ? { value: "100%", note: `${base(held[0].path)} cannot load` }
        : top
          ? {
              value: top.estimate + "%",
              note: `${base(top.path)}, from ${read}`,
            }
          : { value: "–", note: "Counted once it is repaired" },
    };
  }
  if (none)
    return {
      risk,
      reach: {
        value: "Unknown",
        note: `Not counted while ${unread} cannot be read`,
      },
      file: {
        value: "Unknown",
        note: "No score for an edit that cannot be read",
      },
    };
  if (!whole)
    return {
      risk,
      reach: {
        value: "Incomplete",
        note: `${a.reach.downstream} found so far, from ${read} only`,
      },
      file: {
        value: "Incomplete",
        note: top
          ? `So far ${top.estimate}%, ${base(top.path)}`
          : `None found so far, from ${read} only`,
      },
    };
  return {
    risk,
    reach: {
      value: `${a.reach.downstream} of ${a.reach.total}`,
      // A long way through other code is no proof that anything there fails.
      note: a.reach.certain
        ? a.reach.certain < a.reach.downstream
          ? `${a.reach.certain} for certain, ${a.reach.downstream - a.reach.certain} possibly`
          : "For certain"
        : `${plural(a.reach.edited, "edited file")}, counted apart`,
    },
    file: top
      ? { value: top.estimate + "%", note: base(top.path) }
      : { value: "–", note: "No other file affected" },
  };
}

/** What is said about uses that no longer fit, if none was found. */
export function fits(a: Measured) {
  const { whole, none, read, unread } = scope(a);
  if (none)
    return {
      title: "Which uses still fit is not known",
      says: `${unread} cannot be read, so no call to it or from it was checked.`,
    };
  if (!whole)
    return {
      title: "Not every use was checked",
      says: `Every call to ${read} that could be checked still fits. ${unread} cannot be read, so calls to it and from it were not checked.`,
    };
  return {
    title: "Nothing was found that no longer fits",
    says:
      a.unsettled.length || !a.complete
        ? "But not everything could be checked, see below."
        : "Every call to the edited code that could be checked still fits.",
  };
}

/** What is said about tests, if none has a way from the edit that could be followed. */
export function untested(a: Measured, quiet: boolean) {
  const { whole, none, read, unread } = scope(a);
  if (none)
    return `Which tests reach your draft is not known while ${unread} cannot be read.`;
  if (quiet && whole) return "None needed for this edit.";
  if (a.report.test_count)
    return `${plural(a.report.test_count, "test")} ${a.report.test_count === 1 ? "is" : "are"} linked with the edited code, but no way from the edit to one of them could be followed.`;
  if (a.project_tests === 0)
    return "This project has no tests yet, so there is none to run.";
  return whole
    ? "No existing test reaches this edit."
    : `No existing test was found that reaches the edits to ${read}.`;
}

/** What the summary at the top of AI Impact says. Kept apart from the screen, so that the
 *  cases that matter most can be checked: that nothing is called harmless while something
 *  is broken, and that a model that was not asked is not taken for one that saw nothing. */
import type { components } from "../api/schema";
import {
  atOnce,
  base,
  confirmed,
  fits,
  names,
  untested,
  type Syntax,
} from "./syntax";

type Schemas = components["schemas"];
type Analysis = Schemas["Analysis"];
type Detection = Schemas["Detection"];
type Detected = Schemas["Detected"];

/** A line of code to look at, and what is wrong there. */
export type Spot = {
  path: string;
  line: number;
  version?: string;
  says: string;
};
export type Said = {
  tone: "bad" | "good" | "unsure" | "wait";
  says: string;
};

const MOST = 4;
const plural = (n: number, one: string, many = one + "s") =>
  n + " " + (n === 1 ? one : many);

/** Whether the static analysis knows of something that does not work any more. */
export const isBroken = (a?: Analysis, syntax?: Syntax) =>
  confirmed(syntax).length > 0 ||
  (!!a &&
    a.breaks.length + (a.unloaded ?? []).length + (a.stopped ?? []).length > 0);

/** Where work enters: what cannot start any more, and what may fail on the way. */
export const entrances = (a: Pick<Analysis, "workflows">) => ({
  stuck: a.workflows.filter((w) => w.unloaded),
  near: a.workflows.filter((w) => !w.unloaded && w.broken && !w.changed),
});

/** Part 1. What is broken, from the code alone. */
export function broken(now: {
  /** The analysis of the draft on the screen. Nothing while there is none. */
  a?: Analysis;
  syntax?: Syntax;
  failed?: string;
  /** Whether the analysis waits for a button. */
  waits?: boolean;
}): Said & { spots: Spot[]; more: number } {
  const { a, syntax, failed, waits } = now;
  const wrong = confirmed(syntax);
  const spots: Spot[] = wrong.map((e) => ({
    path: e.path,
    line: e.line,
    says: `Syntax error: ${e.text}`,
  }));
  const says = wrong.length
    ? [`${names(wrong.map((e) => e.path))} cannot run: it has a syntax error.`]
    : [];
  const is = (tone: Said["tone"], text: string) => ({
    tone,
    says: text,
    spots: spots.slice(0, MOST),
    more: Math.max(0, spots.length - MOST),
  });
  if (!a) {
    if (wrong.length) return is("bad", says[0]);
    if (failed)
      return is(
        "unsure",
        "The static analysis failed, so what is broken is not known.",
      );
    return is(
      "wait",
      waits
        ? "Not checked yet. Press “Analyze changes”."
        : "Checking what your edit breaks…",
    );
  }
  const dead = [...(a.stopped ?? []), ...(a.unloaded ?? [])];
  const at = new Set<string>();
  for (const h of dead) {
    // The files that name what is gone come first. The others only need one of those.
    if (h.steps > 1 || h.late) continue;
    at.add(h.path + ":" + h.line);
    spots.push({
      path: h.path,
      line: h.line,
      version: a.covers?.includes(h.path) ? "draft" : "original",
      says: "Cannot load: " + (h.text || `it needs ${base(h.loads)}`),
    });
  }
  for (const b of a.breaks) {
    const key = b.path + ":" + b.line;
    if (at.has(key)) continue;
    at.add(key);
    const { path, line, version } = b;
    spots.push({ path, line, version, says: b.text + "." });
  }
  const held = atOnce(dead).map((h) => h.path);
  if (held.length)
    says.push(
      `${plural(held.length, "file")} cannot load any more: ${names(held)}.`,
    );
  if (a.breaks.length)
    says.push(
      `${plural(a.breaks.length, "use")} of the edited code ${a.breaks.length === 1 ? "does" : "do"} not fit any more` +
        (a.breaks.some((b) => b.sure) ? "." : ", likely but not certain."),
    );
  // What is in a file that cannot load never starts. What only leads to broken code
  // fails when it gets to that line, and that depends on the input.
  const { stuck, near } = entrances(a);
  if (stuck.length)
    says.push(
      stuck.length > 1
        ? `${stuck.length} routes, jobs or programs cannot start, such as ${stuck[0].entry.name}.`
        : `${stuck[0].entry.name} cannot start.`,
    );
  if (near.length)
    says.push(
      near.length > 1
        ? `${near.length} ${stuck.length ? "more" : "routes, jobs or programs"} lead to the broken code and may fail.`
        : `${near[0].entry.name} leads to the broken code and may fail.`,
    );
  if (isBroken(a, syntax)) return is("bad", says.join(" "));
  if (failed)
    return is(
      "unsure",
      "The static analysis failed, so what is broken is not known.",
    );
  const { title, says: why } = fits(a);
  const open = a.unsettled.length > 0 || !a.complete;
  return is(open ? "unsure" : "good", `${title}. ${why}`);
}

/** A file that feels the edit, and the line that ties it to that. */
export type Reached = Spot & { test: boolean };
export type Group = { title: string; bad: boolean; files: Reached[] };

/** Every other file that the edit gets to, each once and under the worst that is known. */
export function affected(a?: Analysis): {
  says: string;
  groups: Group[];
} {
  if (!a) return { says: "", groups: [] };
  const dead = [...(a.stopped ?? []), ...(a.unloaded ?? [])];
  const own = new Set([
    ...a.edits.map((e) => e.path),
    ...(a.syntax?.errors ?? []).map((e) => e.path),
  ]);
  const seen = new Set<string>();
  const group = (title: string, bad: boolean, files: Reached[]): Group => ({
    title,
    bad,
    files: files.filter(
      (f) => !own.has(f.path) && !seen.has(f.path) && seen.add(f.path),
    ),
  });
  const held = (late: boolean) =>
    dead
      .filter((h) => !!h.late === late)
      .sort((x, y) => x.steps - y.steps)
      .map((h) => ({
        path: h.path,
        line: h.line,
        version: "original",
        test: h.role === "test",
        says:
          h.steps > 1
            ? `It loads ${base(h.loads)}, which cannot load`
            : `It ${h.why || "loads " + base(h.loads)}`,
      }));
  const felt = (...relations: string[]) =>
    [...a.files, ...(a.importers ?? [])]
      .filter((f) => relations.includes(f.relation))
      .map((f) => {
        const last = f.trace.at(-1);
        return {
          path: f.path,
          line: last?.path === f.path ? last.line : 1,
          version: last?.path === f.path ? last.version : undefined,
          test: f.role === "test",
          says: f.why,
        };
      });
  const groups = [
    group("Cannot load any more", true, held(false)),
    group("Uses code that is gone or no longer fits", true, felt("broken")),
    group("Fails when it gets to this line", true, held(true)),
    group("Uses the edited code directly", false, felt("direct")),
    group("Reached through other files", false, felt("indirect")),
    group(
      "Loads the edited file, but no use of the edited code was found",
      false,
      felt("import"),
    ),
  ].filter((g) => g.files.length);
  const sure = groups.filter((g) => !/^Loads/.test(g.title));
  const all = sure.flatMap((g) => g.files);
  const tests = all.filter((f) => f.test).length;
  if (!all.length)
    return {
      says: a.complete
        ? "No other file was found that uses the code you edited."
        : "No other file was found that uses the code you edited, but not all of it could be checked.",
      groups,
    };
  return {
    says:
      `${plural(all.length, "other file")} ${all.length === 1 ? "is" : "are"} affected or may be` +
      (tests ? `, ${tests} of them ${tests === 1 ? "a test" : "tests"}.` : "."),
    groups,
  };
}

/** An input that behaves differently, as the model predicts it. */
export type Foreseen = Pick<
  Detected,
  "change" | "trigger" | "before" | "after"
> & { held: boolean };

/** The first finding in one breath, for whoever finds the rows above hard to read. */
export function inShort(answer?: Detection) {
  const f = answer?.findings?.[0];
  if (!f) return "";
  if (answer.in_short) return answer.in_short;
  const end = (text: string) => text.trim().replace(/[.\s]+$/, "") + ".";
  return `What makes the difference: ${end(f.trigger)} Before your edit: ${end(f.before)} Now: ${end(f.after)}`;
}

/** Part 2. What will go wrong, and for which input, by what the model says. */
export function predicted(now: {
  /** The model that is set up, empty for none, undefined until that is known. */
  model?: string;
  agreed: boolean;
  asking: boolean;
  failed?: string;
  /** The answer about the draft on the screen. */
  answer?: Detection;
  /** Whether there is an answer about an earlier draft. */
  outdated: boolean;
  /** Whether the static analysis knows of something that is broken. */
  broken: boolean;
}): Said & { findings: Foreseen[]; more: number } {
  const { model, answer, broken: bad } = now;
  const is = (tone: Said["tone"], says: string, found: Detected[] = []) => ({
    tone,
    says,
    findings: found.slice(0, 2).map((f) => ({
      change: f.change,
      trigger: f.trigger,
      before: f.before,
      after: f.after,
      held: !f.doubts.length,
    })),
    more: Math.max(0, found.length - 2),
  });
  const go = bad ? " Go by what is broken above." : "";
  if (now.asking) return is("wait", "The AI is reading your edit…");
  if (now.failed)
    return is(
      "unsure",
      `The AI did not answer. ${now.failed} That says nothing about your edit.${go}`,
    );
  if (!answer) {
    if (model === undefined) return is("wait", "");
    if (!model)
      return is(
        "wait",
        "The AI was not asked: no AI model is set up here. The static analysis works without one.",
      );
    if (now.outdated)
      return is(
        "wait",
        "The AI was not asked about this draft. Its last answer is about an earlier one.",
      );
    return is(
      "wait",
      now.agreed
        ? "The AI was not asked yet."
        : "The AI was not asked yet. Agree to send the code first. Nothing has been sent.",
    );
  }
  const found = answer.findings ?? [];
  if (found.length)
    return is(
      "bad",
      `${plural(found.length, "change")} in behaviour. No test was run, so confirm ${found.length === 1 ? "it" : "them"} with one.`,
      found,
    );
  if (answer.status === "unclear")
    return is(
      "unsure",
      `The AI could not tell. ${bad ? go.trim() : "That does not mean that the edit is safe."}`,
    );
  if (answer.status === "rejected")
    return is(
      "unsure",
      `The AI answered, but nothing it said held up against the code, so it is not shown.${go || " That does not mean that the edit is safe."}`,
    );
  // Whatever a model makes of it: an edit that breaks something is no harmless edit.
  if (bad) return is("unsure", `The AI did not see what is broken.${go}`);
  return is(
    "good",
    `The AI expects no change in behaviour${answer.outside?.length ? " in this project" : ""}. That is its opinion and no proof: a test can tell.`,
  );
}

/** Whom to go by for this edit. The server decides it, from the kind of the edit and from
 *  what was measured for edits like it. */
export function preferred(
  a?: Analysis,
  answer?: Detection,
  model?: string,
): Schemas["Preferred"] | undefined {
  const of = answer?.versus?.prefer ?? a?.prefer ?? undefined;
  if (!of || of.side !== "model" || answer?.versus?.prefer) return of;
  // It says to ask the AI. That is no help once it was asked, or where there is none.
  if (answer)
    return {
      ...of,
      side: "neither",
      says: "Neither can tell for this edit.",
      why: "The AI has no answer that holds up, and the static analysis does not follow values. A test can tell.",
    };
  if (model === "")
    return {
      ...of,
      side: "neither",
      says: "Go by a test for this edit.",
      why: "Every known use still fits. Whether a result changes depends on values, which the static analysis does not follow, and no AI model is set up here.",
    };
  return of;
}

/** Part 3. How to test it. */
export function testing(a?: Analysis, answer?: Detection) {
  // What the code bears out goes before what is only a guess.
  const found = answer?.findings ?? [];
  const of = found.find((f) => !f.doubts.length) ?? found[0];
  const suggested = of?.recommended_test;
  /** The edited file that the test is about. */
  const about =
    of?.evidence?.find((e) => answer?.covers?.includes(e.path))?.path ?? "";
  if (!a) return { suggested, about, known: [], more: 0, says: "" };
  const dead = new Set(
    [...(a.unloaded ?? []), ...(a.stopped ?? [])]
      .filter((h) => !h.late)
      .map((h) => h.path),
  );
  const known = a.tests.slice(0, 3).map(({ place, guess, fails }) => ({
    name: place.name,
    path: place.path ?? "",
    line: place.line || 1,
    /** It fails before it begins, whatever it tests. */
    dead: dead.has(place.path ?? ""),
    /** It gets to what is broken, whatever it tests. */
    fails: !!fails,
    /** No way from it to the edit was found. Its file loads the edited one. */
    guess: !!guess,
  }));
  const quiet = a.edits.every((e) => e.quiet) && !isBroken(a, a.syntax);
  return {
    suggested,
    about,
    known,
    more: Math.max(
      0,
      Math.max(a.report.test_count, a.tests.length) - known.length,
    ),
    says: known.length ? "" : untested(a, quiet),
  };
}

/** Part 4. How to fix it. Only code that was checked is offered. */
export function fixing(
  fix: Schemas["Mending"] | undefined,
  bad: boolean,
): Said | undefined {
  if (!fix) return undefined;
  const ready = fix.repairs?.length ?? 0;
  const out = fix.rejected?.length ?? 0;
  // Not every language has a parser here that would notice a syntax error.
  const blind = new Set(fix.syntax?.unchecked?.map((u) => u.path));
  const read = !fix.repairs?.some((r) =>
    r.files.some((f) => blind.has(f.path)),
  );
  if (ready)
    return {
      tone: "good",
      says:
        `${plural(ready, "checked fix", "checked fixes")}. CodeAtlas tried ${ready === 1 ? "it" : "each"} on a copy: ${read ? "the code can be read, and " : ""}every known use fits${read ? "" : ", but its syntax could not be confirmed"}.` +
        (out
          ? ` ${plural(out, "suggestion")} did not pass and ${out === 1 ? "is" : "are"} not offered.`
          : ""),
    };
  if (out)
    return {
      tone: "unsure",
      says: "The AI suggested code, but it did not pass the checks, so it is not offered.",
    };
  return {
    tone: "unsure",
    says: bad
      ? "The AI wrote no fix, and something is still broken. Undo the edit, or repair the places above by hand."
      : "The AI has nothing to correct in this draft.",
  };
}

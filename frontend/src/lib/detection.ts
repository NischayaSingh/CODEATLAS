/** Where asking the language model stands, in words. Kept apart from the screen, so that
 *  what it says when nobody answers can be checked. */
export type Standing = {
  /** Whether the button can be pressed. */
  can: boolean;
  tone: "" | "busy" | "stale";
  says: string;
};

/** What is said while only some of the edited files can be parsed. */
export function partly(broken: number, edited: number) {
  const left = edited - broken;
  if (!broken || left <= 0) return "";
  return `Incomplete: ${broken} of ${edited} edited files cannot be parsed. The model is asked only about the other ${left === 1 ? "one" : left}.`;
}

export function standing(now: {
  /** The model that is set up, empty for none, undefined until that is known. */
  model?: string;
  /** How many files have edits. */
  edited: number;
  agreed: boolean;
  /** Which revision of the draft is on the screen. */
  tick: number;
  /** The revision that the model is reading, if it is. */
  asking?: number;
  /** The revision that the shown answer is about, if there is one. */
  answered?: number;
  /** Why there is no answer to the last question. */
  failed?: string;
  /** How many of the edited files a parser cannot read, as they are on the screen. */
  broken?: number;
}): Standing {
  const { broken = 0, ...rest } = now;
  const left = now.edited - broken;
  // There is no behaviour to predict in code that cannot run. It is repaired first.
  if (broken && left <= 0) return { can: false, tone: "", says: "" };
  const found = asked(rest);
  if (!broken) return found;
  const part = partly(broken, now.edited);
  return { ...found, says: (part + " " + found.says).trim() };
}

function asked(now: {
  model?: string;
  edited: number;
  agreed: boolean;
  tick: number;
  asking?: number;
  answered?: number;
  failed?: string;
}): Standing {
  const { model, edited, agreed, tick, asking, answered, failed } = now;
  const say = (says: string, tone: Standing["tone"] = "", can = false) => ({
    can,
    tone,
    says,
  });
  if (model === undefined) return say("");
  if (!model)
    return say(
      "AI detection is not available: no AI model is set up here. The static preview below works without one.",
      "stale",
    );
  const ready = edited > 0 && agreed;
  if (asking === tick)
    return say(`The model is reading draft revision ${tick}…`, "busy");
  if (asking !== undefined)
    return say(
      `The model is still reading draft revision ${asking}. You are at ${tick} by now, so ask again.`,
      "stale",
      ready,
    );
  if (!edited)
    return say(
      answered === undefined
        ? "Edit something first. The model compares your draft with the original."
        : `The draft is the original again, so there is nothing to ask. The answer below is about revision ${answered}.`,
      answered === undefined ? "" : "stale",
    );
  if (failed)
    return say(
      `AI detection is not available right now. ${failed} That says nothing about your edit. The static preview below works without AI.`,
      "stale",
      ready,
    );
  if (answered === undefined)
    return say(
      agreed ? "" : "Agree to send the code first. Nothing has been sent.",
      "",
      ready,
    );
  if (answered !== tick)
    return say(
      `Out of date: the answer below is about draft revision ${answered}, and you are at ${tick}.`,
      "stale",
      ready,
    );
  return say(`About draft revision ${answered}, the one you see.`, "", ready);
}

/** Where correcting the draft with AI stands. */
export function mending(now: {
  model?: string;
  edited: number;
  agreed: boolean;
  /** How many of the edited files a parser cannot read. */
  broken: number;
  tick: number;
  /** The revision that is being corrected, if one is. */
  asking?: number;
  /** Whether the shown answer is about this revision. */
  answered: boolean;
  failed?: string;
  /** The repair that was put into the editor to get to this revision. */
  used?: { title: string; tick: number };
}): Standing {
  const { model, edited, agreed, broken, tick, asking, failed, used } = now;
  const say = (says: string, tone: Standing["tone"] = "", can = false) => ({
    can,
    tone,
    says,
  });
  const ready = !!model && edited > 0 && agreed;
  if (used?.tick === tick)
    return say(
      edited
        ? `Your draft now has this repair: ${used.title}. Undo in the editor takes it back.`
        : `${used.title}: your draft is the original again, so nothing is left to check.`,
      "",
      ready,
    );
  if (asking === tick)
    return say(
      "The AI is comparing your edit with the original, and correcting the code…",
      "busy",
    );
  if (failed)
    return say(
      `The AI could not correct this. ${failed}` +
        (broken ? " The repair without AI below still works." : ""),
      "stale",
      ready,
    );
  if (!broken || model === undefined || now.answered) return say("", "", ready);
  if (!model)
    return say(
      "No AI model is set up here. The repair without AI below still works.",
      "stale",
    );
  return say(
    agreed
      ? "This code cannot run yet. Press “Fix with AI”: it says what your edit did, what that breaks, and how the code should read."
      : "This code cannot run yet, and the AI can correct it. Agree to send the code first. Nothing has been sent.",
    "",
    ready,
  );
}

/** Where asking the language model stands, in words. Kept apart from the screen, so that
 *  what it says when nobody answers can be checked. */
export type Standing = {
  /** Whether the button can be pressed. */
  can: boolean;
  tone: "" | "busy" | "stale";
  says: string;
};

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

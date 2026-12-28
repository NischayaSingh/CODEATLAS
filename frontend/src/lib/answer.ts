export type Block = { line: string } | { code: string };

const FENCE = /^\s*```/;

/** An answer as lines of text and blocks of code. A model puts code between two lines
 *  of three backticks, and those lines are not part of what it says. */
export function blocks(lines: string[]): Block[] {
  const found: Block[] = [];
  let code: string[] | undefined;
  const close = () => {
    const kept = code ?? [];
    code = undefined;
    if (!kept.some((l) => l.trim())) return;
    // Code inside a list is indented with it.
    const indent = Math.min(
      ...kept.filter((l) => l.trim()).map((l) => l.search(/\S/)),
    );
    found.push({
      code: kept
        .map((l) => l.slice(indent))
        .join("\n")
        .trimEnd(),
    });
  };
  for (const line of lines) {
    const whole = line.match(/^\s*```(.+?)```\s*$/);
    if (!code && whole) found.push({ code: whole[1].trim() });
    else if (FENCE.test(line)) {
      if (code) close();
      else code = [];
    } else if (code) code.push(line);
    else if (line.trim()) found.push({ line });
  }
  // The answer may have been cut off inside the code.
  close();
  return found;
}

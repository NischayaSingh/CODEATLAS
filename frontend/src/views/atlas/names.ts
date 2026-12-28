type Named = {
  id: string;
  kind: string;
  name: string;
  parent_id?: string | null;
  metrics?: { sloc?: number } | null;
};

const last = (path: string) => path.split("/").filter(Boolean).pop() ?? path;

/** What the areas and folders of a project are called on the map. A folder goes by its
 *  own name, not by the whole way to it. Of areas with one name, each also says which
 *  folder it mostly is. */
export function mapNames(nodes: Named[]) {
  const names = new Map<string, string>();
  const often = new Map<string, number>();
  const largest = new Map<string, Named>();
  for (const n of nodes) {
    if (n.kind === "domain") often.set(n.name, (often.get(n.name) ?? 0) + 1);
    if (n.kind !== "package") continue;
    names.set(n.id, last(n.name));
    const parent = n.parent_id ?? "";
    const size = (of?: Named) => of?.metrics?.sloc ?? 0;
    const now = largest.get(parent);
    if (!now || size(n) > size(now)) largest.set(parent, n);
  }
  for (const n of nodes) {
    if (n.kind !== "domain" || (often.get(n.name) ?? 0) < 2) continue;
    const folder = largest.get(n.id);
    const inside = folder ? last(folder.name) : "";
    if (inside && inside !== n.name) names.set(n.id, n.name + " · " + inside);
  }
  return names;
}

// Edits that are not saved anywhere yet. They live in this browser only: in memory
// while the page is open, so undo keeps working, and in its storage for a reload.
import { api } from "./client";
import { languageOf, monaco } from "./editor";
import { type Folder, fingerprint, plain } from "./folder";

const hosted = !!import.meta.env.VITE_HOSTED;

export type OpenFile = {
  path: string;
  /** The text the edits began from, and its fingerprint. */
  base: string;
  sha: string;
  original: monaco.editor.ITextModel;
  model: monaco.editor.ITextModel;
  /** Where the reader was in it. */
  view?: monaco.editor.ICodeEditorViewState | null;
  /** The project has another text for this file since the edits began. */
  outdated: boolean;
  /** The text in the reader's own folder, when they opened one. */
  disk?: string;
  /** Another program saved this, while there were edits here that are not saved. */
  clash?: string;
  /** The project's text is not known here, only that it is not this one. */
  ahead?: boolean;
};
/** The most files that are checked at once. */
export const MOST = 40;

/** Adding a GitHub project again gives it a new id, of which only the end differs. */
const owner = (repo: string) =>
  hosted && !repo.startsWith("v") ? repo.slice(0, 8) : repo;
const place = (repo: string, path = "") =>
  "codeatlas.draft:" + owner(repo) + ":" + path;

// The shop that comes with CodeAtlas is public, so its text comes with the page and
// the guided example needs nothing from the server but the analysis.
const SHOP = import.meta.glob<string>(
  "../../../backend/codeatlas/samples/shop/**/*.py",
  { query: "?raw", import: "default" },
);
/** The text of a file of the shop, if this is the shop and it was not edited. */
async function packed(repo: string, path: string) {
  const found = SHOP["../../../backend/codeatlas/samples/shop/" + path];
  if (!hosted || !found) return undefined;
  const [text, prints] = await Promise.all([found(), printsOf(repo)]);
  return (await fingerprint(plain(text))) === prints?.[path]
    ? plain(text)
    : undefined;
}
/** What the files of a project were like when it was read. */
const printed = new Map<string, Promise<Record<string, string> | undefined>>();
function printsOf(repo: string) {
  let found = printed.get(repo);
  if (!found) {
    found = api
      .GET("/repos/{repo}/fingerprints", { params: { path: { repo } } })
      .then((r) => r.data)
      .catch(() => undefined);
    printed.set(repo, found);
  }
  return found;
}

/** Reads a file of the project, or says in plain words why that failed. */
async function read(repo: string, path: string) {
  const known = await packed(repo, path);
  if (known !== undefined) return known;
  const { data, error, response } = await api.GET("/source", {
    params: { query: { repo, path } },
  });
  if (data) return data.text;
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  if (typeof detail === "string") throw Error(detail);
  // Our own server always gives a reason. Without one, something before it refused.
  throw Error(
    response.status === 403
      ? "The server cannot hand out this file: a firewall in front of this site " +
          "refuses requests for source code (403). Open the project's folder on " +
          "your computer to go on. Whoever manages the site can also allow " +
          "/api/source there."
      : `The code could not be loaded (${response.status}).`,
  );
}

export class Drafts {
  files = new Map<string, OpenFile>();
  /** Goes up with every edit, so a result can tell which text it is about. */
  tick = 0;
  /** Every mismatch that was found since the first edit, so that the server looks at it
   *  again and can say that it was repaired. */
  seen = new Map<string, { kind: string; caller: string; target: string }>();
  /** The browser refused to store the edits, so a reload would lose them. */
  unstored = false;
  private listeners = new Set<() => void>();
  private timers = new Map<string, ReturnType<typeof setTimeout>>();
  private opening = new Map<string, Promise<OpenFile>>();
  private snapshot = 0;
  /** The reader's own copy of the project. */
  folder?: Folder;
  /** What the project's files were like when it was read. */
  private prints: Record<string, string> = {};

  constructor(readonly repo: string) {}

  subscribe = (notify: () => void) => {
    this.listeners.add(notify);
    return () => void this.listeners.delete(notify);
  };
  version = () => this.snapshot;
  private tell() {
    this.snapshot++;
    this.listeners.forEach((l) => l());
  }

  edited = () => [...this.files.values()].filter((f) => this.differs(f));
  differs = (f: OpenFile) => !!f.ahead || f.model.getValue() !== f.base;
  /** Has edits that are only here: not in the project, nor in the reader's folder. */
  unsaved = (f: OpenFile) =>
    f.disk === undefined ? this.differs(f) : f.model.getValue() !== f.disk;

  /** Drafts that an earlier visit left in this browser. */
  stored() {
    const start = place(this.repo);
    try {
      return Object.keys(localStorage)
        .filter((k) => k.startsWith(start))
        .map((k) => k.slice(start.length))
        .sort();
    } catch {
      return [];
    }
  }

  open(path: string) {
    const known = this.files.get(path);
    if (known) return Promise.resolve(known);
    let opening = this.opening.get(path);
    if (!opening) {
      opening = this.fetch(path).finally(() => this.opening.delete(path));
      this.opening.set(path, opening);
    }
    return opening;
  }

  private async fetch(path: string) {
    let draft:
      { base: string; text: string; sha?: string; ahead?: boolean } | undefined;
    try {
      const kept = localStorage.getItem(place(this.repo, path));
      if (kept) draft = JSON.parse(kept);
    } catch {
      /* A draft that cannot be read is as good as none. */
    }
    const disk = this.folder?.has(path)
      ? await this.folder.read(path)
      : undefined;
    const print = this.prints[path];
    let now: string | undefined;
    let ahead = false;
    if (disk !== undefined && (await fingerprint(disk)) === print) now = disk;
    else
      try {
        now = await read(this.repo, path);
      } catch (e) {
        // A draft holds all that is needed to go on with it, and so does a file in
        // the reader's folder.
        if (draft) ahead = !!draft.ahead;
        else if (disk !== undefined) ahead = true;
        else throw e;
      }
    // The project's text was not known when these edits began. Now it is.
    if (draft?.ahead && now !== undefined)
      if ((await fingerprint(now)) === draft.sha) draft.base = now;
    const base = draft?.base ?? now ?? disk!;
    const language = languageOf(path);
    const file: OpenFile = {
      path,
      base,
      sha: ahead ? (draft?.sha ?? print ?? "") : await fingerprint(base),
      original: monaco.editor.createModel(base, language),
      model: monaco.editor.createModel(draft?.text ?? disk ?? base, language),
      outdated: now !== undefined && base !== now,
      disk,
      ahead,
    };
    // One end of line throughout, or a file from Windows would differ everywhere.
    for (const m of [file.original, file.model])
      m.setEOL(monaco.editor.EndOfLineSequence.LF);
    file.model.onDidChangeContent(() => {
      this.tick++;
      this.keepSoon(file);
      this.tell();
    });
    this.files.set(path, file);
    if (this.differs(file)) this.tick++;
    this.tell();
    return file;
  }

  /** Goes on with the files in the reader's folder. Says how many of them differ from
   *  the project already, and which one was changed last. */
  async link(folder: Folder) {
    // Asked anew: locally, a project can have been read again meanwhile.
    printed.delete(this.repo);
    const data = await printsOf(this.repo);
    if (!data)
      throw Error(
        "The project could not be compared with the folder. Try again.",
      );
    this.prints = data;
    this.folder = folder;
    const all = await folder.differing(data);
    for (const f of this.files.values())
      if (folder.has(f.path)) await this.meet(f, await folder.read(f.path));
    for (const path of all.slice(0, MOST)) await this.open(path);
    this.tell();
    return { count: all.length, last: all[0] };
  }

  unlink() {
    this.folder = undefined;
    for (const f of this.files.values()) {
      f.disk = f.clash = undefined;
      this.keep(f);
    }
    this.tell();
  }

  /** Takes over what another program has saved. Gives the files that changed here. */
  async follow() {
    const folder = this.folder;
    if (!folder) return [];
    const taken: string[] = [];
    for (const path of await folder.changed([...this.files.keys()])) {
      let text: string;
      try {
        text = await folder.read(path);
      } catch {
        continue;
      }
      if (folder !== this.folder) return [];
      const f = this.files.get(path);
      if (f) {
        if (await this.meet(f, text)) taken.push(path);
      } else if ((await fingerprint(text)) !== this.prints[path]) {
        await this.open(path);
        taken.push(path);
      }
    }
    return taken;
  }

  /** Brings an open file and its text in the folder together. Edits that are only
   *  here are never lost to those from outside. */
  private async meet(f: OpenFile, text: string) {
    const mine = f.model.getValue();
    const own = this.unsaved(f);
    if (own && mine !== text) {
      if (f.disk === undefined) f.disk = text;
      else if (text !== f.disk) f.clash = text;
      this.tell();
      return false;
    }
    f.disk = text;
    f.clash = undefined;
    // Back to what the project has, whose text is known from now on.
    if (f.ahead && (await fingerprint(text)) === f.sha) {
      f.ahead = false;
      f.base = text;
      f.original.setValue(text);
      this.tick++;
    }
    if (mine !== text) this.write(f, text);
    this.keep(f);
    this.tell();
    return mine !== text;
  }

  /** Ends a clash: with the edits here, or with the text from outside. */
  settle(f: OpenFile, mine: boolean) {
    if (f.clash === undefined) return;
    f.disk = f.clash;
    f.clash = undefined;
    if (!mine) this.write(f, f.disk);
    this.keep(f);
    this.tell();
  }

  /** Writes the edits to the reader's folder. Never over something newer there. */
  async writeOut() {
    const folder = this.folder!;
    const all = [...this.files.values()].filter(
      (f) => f.disk !== undefined && this.unsaved(f),
    );
    if (!(await folder.mayWrite()))
      throw Error("Not saved: the browser was not allowed to write there.");
    let written = 0;
    for (const f of all) {
      const there = await folder.read(f.path);
      if (there !== f.disk) {
        f.clash = there;
        continue;
      }
      const text = f.model.getValue();
      await folder.write(f.path, text);
      f.disk = text;
      this.keep(f);
      written++;
    }
    this.tell();
    return { written, held: all.length - written };
  }

  private keepSoon(file: OpenFile) {
    clearTimeout(this.timers.get(file.path));
    this.timers.set(
      file.path,
      setTimeout(() => this.keep(file), 300),
    );
  }
  private keep(file: OpenFile) {
    clearTimeout(this.timers.get(file.path));
    this.timers.delete(file.path);
    const key = place(this.repo, file.path);
    let unstored = false;
    try {
      // What is in the reader's folder is safe there.
      if (this.unsaved(file))
        localStorage.setItem(
          key,
          JSON.stringify({
            base: file.base,
            text: file.model.getValue(),
            sha: file.sha,
            ahead: file.ahead,
          }),
        );
      else localStorage.removeItem(key);
    } catch {
      unstored = true;
    }
    if (unstored !== this.unstored) {
      this.unstored = unstored;
      this.tell();
    }
  }
  /** Stores what a moment ago was still being typed. */
  keepAll = () => {
    for (const path of [...this.timers.keys()])
      this.keep(this.files.get(path)!);
  };

  /** Replaces text the way typing does, so that undo takes it back. */
  write(file: OpenFile, text: string) {
    file.model.pushStackElement();
    file.model.pushEditOperations(
      [],
      [{ range: file.model.getFullModelRange(), text }],
      () => null,
    );
    file.model.pushStackElement();
  }

  /** Back to the text the edits began from. Undo still brings them back. */
  async discard(file: OpenFile) {
    if (file.disk !== undefined) {
      file.disk = file.clash ?? file.disk;
      file.clash = undefined;
      this.write(file, file.disk);
      return this.keep(file);
    }
    if (!file.outdated) {
      this.write(file, file.base);
      return this.keep(file);
    }
    // The project moved on, so what comes back is its present text.
    const now = await read(this.repo, file.path);
    file.base = now;
    file.sha = await fingerprint(now);
    file.outdated = false;
    file.original.setValue(now);
    this.write(file, now);
    this.keep(file);
  }

  close(file: OpenFile) {
    this.keepAll();
    this.files.delete(file.path);
    file.model.dispose();
    file.original.dispose();
    this.tell();
  }

  /** What the server is asked about. */
  body = (page: string) => ({
    repo: this.repo,
    page,
    revision: this.tick,
    watch: [...this.seen.values()].slice(-200),
    files: this.edited()
      .slice(0, MOST)
      .map((f) => ({
        path: f.path,
        text: f.model.getValue(),
        base: f.sha,
      })),
  });
}

const kept = new Map<string, Drafts>();
/** The drafts of a project, the same ones each time its screen is opened. */
export function draftsOf(repo: string) {
  let found = kept.get(repo);
  if (!found) {
    found = new Drafts(repo);
    kept.set(repo, found);
    addEventListener("pagehide", found.keepAll);
  }
  return found;
}

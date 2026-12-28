// Edits that are not saved anywhere yet. They live in this browser only: in memory
// while the page is open, so undo keeps working, and in its storage for a reload.
import { api } from "./client";
import { languageOf, monaco } from "./editor";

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
};

/** Adding a GitHub project again gives it a new id, of which only the end differs. */
const owner = (repo: string) =>
  hosted && !repo.startsWith("v") ? repo.slice(0, 8) : repo;
const place = (repo: string, path = "") =>
  "codeatlas.draft:" + owner(repo) + ":" + path;

async function fingerprint(text: string) {
  const bytes = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(text),
  );
  return [...new Uint8Array(bytes)]
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

/** Reads a file of the project, or says in plain words why that failed. */
async function read(repo: string, path: string) {
  const { data, error, response } = await api.GET("/source", {
    params: { query: { repo, path } },
  });
  if (data) return data.text;
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  if (typeof detail === "string") throw Error(detail);
  // Our own server always gives a reason. Without one, something before it refused.
  throw Error(
    response.status === 403
      ? "The code could not be loaded: a firewall in front of this site refuses " +
          "requests for source code (403). Whoever manages the site can allow " +
          "/api/source there."
      : `The code could not be loaded (${response.status}).`,
  );
}

export class Drafts {
  files = new Map<string, OpenFile>();
  /** Goes up with every edit, so a result can tell which text it is about. */
  tick = 0;
  /** The browser refused to store the edits, so a reload would lose them. */
  unstored = false;
  private listeners = new Set<() => void>();
  private timers = new Map<string, ReturnType<typeof setTimeout>>();
  private opening = new Map<string, Promise<OpenFile>>();
  private snapshot = 0;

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
  differs = (f: OpenFile) => f.model.getValue() !== f.base;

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
    let draft: { base: string; text: string } | undefined;
    try {
      const kept = localStorage.getItem(place(this.repo, path));
      if (kept) draft = JSON.parse(kept);
    } catch {
      /* A draft that cannot be read is as good as none. */
    }
    let now: string;
    try {
      now = await read(this.repo, path);
    } catch (e) {
      // The draft holds all that is needed to go on with it.
      if (!draft) throw e;
      now = draft.base;
    }
    const base = draft?.base ?? now;
    const language = languageOf(path);
    const file: OpenFile = {
      path,
      base,
      sha: await fingerprint(base),
      original: monaco.editor.createModel(base, language),
      model: monaco.editor.createModel(draft?.text ?? base, language),
      outdated: base !== now,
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
    if (draft) this.tick++;
    this.tell();
    return file;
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
      if (this.differs(file))
        localStorage.setItem(
          key,
          JSON.stringify({ base: file.base, text: file.model.getValue() }),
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
    files: this.edited().map((f) => ({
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

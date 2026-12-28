// The reader's own copy of a project, on their computer. The browser reads it once
// they choose the folder. The files stay there: only those that differ from the
// project are sent, as any other edit is, to find out what they could affect.

/** Some editors on Windows begin a file with this invisible mark. */
const MARK = String.fromCharCode(0xfeff);
/** Files are compared without what only an editor or a system cares about. */
export const plain = (text: string) =>
  (text.startsWith(MARK) ? text.slice(1) : text).replace(/\r\n?/g, "\n");

export async function fingerprint(text: string) {
  const bytes = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(text),
  );
  return [...new Uint8Array(bytes)]
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

// What TypeScript does not know yet: only Chrome, Edge and their relatives have it.
type Asking = { mode: "read" | "readwrite" };
type Handle = FileSystemFileHandle;
type Directory = FileSystemDirectoryHandle & {
  values(): AsyncIterable<FileSystemDirectoryHandle | Handle>;
  requestPermission(how: Asking): Promise<PermissionState>;
};
type Picker = (how: Asking & { id?: string }) => Promise<Directory>;
const picker = () =>
  (window as unknown as { showDirectoryPicker?: Picker }).showDirectoryPicker;

/** Whether this browser can read a folder again after its files change. */
export const canFollow = () => !!picker();

const STRANGE =
  "None of this project's files are in that folder. Choose the project's top folder.";
const AT_ONCE = 32;

async function each<T>(all: T[], act: (one: T) => Promise<void>) {
  let next = 0;
  const work = async () => {
    while (next < all.length) await act(all[next++]);
  };
  await Promise.all(Array.from({ length: AT_ONCE }, work));
}

/** Some of the paths, from all over the project. */
function some(paths: string[], most = 40) {
  const step = Math.max(1, paths.length / most);
  const found: string[] = [];
  for (let i = 0; i < paths.length; i += step) found.push(paths[Math.floor(i)]);
  return found;
}

export class Folder {
  /** When each file was last changed, as far as was seen. */
  private seen = new Map<string, number>();
  private round = 0;

  private constructor(
    readonly name: string,
    private files: Map<string, Handle | File>,
    /** Its files can be read again, and written. */
    readonly live: boolean,
    private top?: Directory,
  ) {}

  /** Lets the reader choose. Nothing, when they change their mind. */
  static async choose(paths: string[]): Promise<Folder | undefined> {
    const pick = picker();
    if (!pick) return Folder.upload(paths);
    let top: Directory;
    try {
      top = await pick({ mode: "read", id: "codeatlas" });
    } catch (e) {
      if ((e as Error).name === "AbortError") return undefined;
      throw e;
    }
    return Folder.within(top, paths);
  }

  /** The project's files in a folder, or in one that lies directly in it. */
  static async within(top: Directory, paths: string[]) {
    const sample = some(paths);
    const count = async (at: Directory) => (await Folder.find(at, sample)).size;
    let best = { at: top, files: await count(top) };
    if (best.files < sample.length / 2)
      for await (const child of top.values()) {
        if (child.kind !== "directory" || child.name.startsWith(".")) continue;
        const files = await count(child as Directory);
        if (files > best.files) best = { at: child as Directory, files };
      }
    if (!best.files) throw Error(STRANGE);
    const files = await Folder.find(best.at, paths);
    return new Folder(best.at.name, files, true, top);
  }

  private static async find(top: Directory, paths: string[]) {
    const folders = new Map<string, Promise<FileSystemDirectoryHandle>>();
    const cut = (path: string) => {
      const at = path.lastIndexOf("/");
      return [path.slice(0, Math.max(0, at)), path.slice(at + 1)];
    };
    const folder = (path: string): Promise<FileSystemDirectoryHandle> => {
      if (!path) return Promise.resolve(top);
      let found = folders.get(path);
      if (!found) {
        const [above, name] = cut(path);
        found = folder(above).then((d) => d.getDirectoryHandle(name));
        folders.set(path, found);
      }
      return found;
    };
    const files = new Map<string, Handle>();
    await each(paths, async (path) => {
      const [above, name] = cut(path);
      try {
        files.set(path, await (await folder(above)).getFileHandle(name));
      } catch {
        /* Not in this folder. */
      }
    });
    return files;
  }

  /** For browsers that only hand over the files as they are now. */
  private static upload(paths: string[]): Promise<Folder | undefined> {
    return new Promise((resolve, reject) => {
      const input = document.createElement("input");
      input.type = "file";
      input.webkitdirectory = true;
      input.oncancel = () => resolve(undefined);
      input.onchange = () => {
        const known = new Set(paths);
        const given = [...(input.files ?? [])];
        // The folder's own name comes first, and maybe one more above the project.
        const found = [1, 2]
          .map((above) => {
            const files = new Map<string, File>();
            for (const f of given) {
              const path = f.webkitRelativePath.split("/").slice(above);
              if (known.has(path.join("/"))) files.set(path.join("/"), f);
            }
            return files;
          })
          .reduce((a, b) => (b.size > a.size ? b : a));
        if (!found.size) return reject(Error(STRANGE));
        const [name] = given[0].webkitRelativePath.split("/");
        resolve(new Folder(name, found, false));
      };
      input.click();
    });
  }

  has = (path: string) => this.files.has(path);

  private async open(path: string) {
    const f = this.files.get(path)!;
    return f instanceof File ? f : f.getFile();
  }

  async read(path: string) {
    const f = await this.open(path);
    this.seen.set(path, f.lastModified);
    return plain(await f.text());
  }

  /** The files that are not as the project has them, the last changed first. */
  async differing(prints: Record<string, string>) {
    const all = [...this.files.keys()].filter((p) => p in prints);
    const found: { path: string; at: number }[] = [];
    await each(all, async (path) => {
      try {
        const text = await this.read(path);
        if ((await fingerprint(text)) !== prints[path])
          found.push({ path, at: this.seen.get(path)! });
      } catch {
        /* Gone since a moment ago. */
      }
    });
    return found.sort((a, b) => b.at - a.at).map((f) => f.path);
  }

  /** Files that another program saved since they were last read. The open ones are
   *  looked at every time, and of the others a few hundred at a time. */
  async changed(open: string[], most = 400) {
    if (!this.live) return [];
    const all = [...this.files.keys()];
    const start = this.round;
    this.round = start + most >= all.length ? 0 : start + most;
    const look = new Set([
      ...open.filter(this.has),
      ...all.slice(start, start + most),
    ]);
    const found: string[] = [];
    await each([...look], async (path) => {
      try {
        const { lastModified } = await this.open(path);
        if (this.seen.get(path) !== lastModified) found.push(path);
      } catch {
        // An editor that replaces a file leaves a moment without one.
      }
    });
    return found;
  }

  /** Asks to write. The browser only shows its question right after a click. */
  async mayWrite() {
    const answer = await this.top?.requestPermission({ mode: "readwrite" });
    return answer === "granted";
  }

  /** Writes a file, with the line ends and the first mark that it had. */
  async write(path: string, text: string) {
    const handle = this.files.get(path) as Handle;
    const bytes = await (await handle.getFile()).arrayBuffer();
    const old = new TextDecoder("utf-8", { ignoreBOM: true }).decode(bytes);
    const out = await handle.createWritable();
    await out.write(
      (old.startsWith(MARK) ? MARK : "") +
        (old.includes("\r\n") ? text.replace(/\n/g, "\r\n") : text),
    );
    await out.close();
    this.seen.set(path, (await handle.getFile()).lastModified);
  }
}

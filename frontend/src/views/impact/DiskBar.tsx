import React from "react";
import { Icon } from "../../components/Icons";
import { MOST, type Drafts } from "../../lib/drafts";
import { Folder, canFollow } from "../../lib/folder";

const PAUSE = 1000;
const files = (n: number) =>
  n === 1 ? "1 file" : n.toLocaleString() + " files";
const reason = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** Works on the reader's own files: edits from any program are checked as they are
 *  saved, and edits made here can be written back. */
export default function DiskBar({
  drafts,
  paths,
  first,
  show,
  fail,
}: {
  drafts: Drafts;
  /** The files of the project. */
  paths: string[];
  /** The one to begin with, when none is open. */
  first: string;
  show: (path: string) => void;
  fail: (problem: string) => void;
}) {
  const [busy, setBusy] = React.useState("");
  const [note, setNote] = React.useState("");
  const folder = drafts.folder;

  async function choose() {
    fail("");
    try {
      const chosen = await Folder.choose(paths);
      if (!chosen) return;
      setBusy("Comparing your files with the project…");
      const { count, last } = await drafts.link(chosen);
      setNote(
        !count
          ? "Your files are the same as the project. Edit one, and see what it could affect."
          : count > MOST
            ? `${files(count)} differ from the project. The ${MOST} changed last are checked.`
            : `${files(count)} ${count === 1 ? "differs" : "differ"} from the project already.`,
      );
      if (last) show(last);
      else if (!drafts.files.size) show(first);
    } catch (e) {
      fail(reason(e));
    } finally {
      setBusy("");
    }
  }

  // Looks again a second after the last look ended, however long that took.
  React.useEffect(() => {
    if (!folder?.live) return;
    let timer = 0,
      live = true;
    const look = async () => {
      const taken = await drafts.follow().catch(() => []);
      if (!live) return;
      if (taken.length) {
        const name = taken[0].split("/").pop();
        setNote(
          (taken.length === 1 ? name : files(taken.length)) +
            " saved at " +
            new Date().toLocaleTimeString(),
        );
        // Not while somebody types here: that would take the text from under them.
        if (!document.activeElement?.closest(".bench-editor")) show(taken[0]);
      }
      timer = window.setTimeout(look, PAUSE);
    };
    void look();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [folder]);

  const unsaved = folder
    ? [...drafts.files.values()].filter(
        (f) => f.disk !== undefined && drafts.unsaved(f),
      )
    : [];
  async function writeOut() {
    fail("");
    try {
      const { written, held } = await drafts.writeOut();
      setNote(
        files(written) +
          " written to your folder" +
          (held
            ? `. ${files(held)} changed there meanwhile: choose below.`
            : ""),
      );
    } catch (e) {
      fail(reason(e));
    }
  }

  return (
    <div
      className={"bench-disk" + (folder ? " on" : "")}
      role="group"
      aria-label="Your own files"
    >
      <Icon name="folder" size={16} />
      {busy ? (
        <span role="status">{busy}</span>
      ) : folder ? (
        <>
          <span role="status">
            <b>
              {folder.live && <i aria-hidden="true" />}
              {folder.live ? "Following " : "Read "}
              {folder.name}
            </b>{" "}
            {note}
            {!folder.live &&
              " This browser cannot follow a folder. Open it again after you save, or use Chrome or Edge."}
          </span>
          {folder.live ? (
            <button
              className={unsaved.length ? "primary" : ""}
              disabled={!unsaved.length}
              title="Write the edits made here to the files on your computer"
              onClick={writeOut}
            >
              Save to my folder{unsaved.length ? ` (${unsaved.length})` : ""}
            </button>
          ) : (
            <button onClick={choose}>Open again</button>
          )}
          <button
            onClick={() => {
              drafts.unlink();
              setNote("");
            }}
          >
            Stop
          </button>
        </>
      ) : (
        <>
          <span>
            <b>Work on your own files.</b>{" "}
            {canFollow()
              ? "Open the project’s folder and edit here or in your own editor. Each save is checked at once."
              : "Open the project’s folder to edit and check the files as they are on your computer."}
          </span>
          <button
            title="Your files stay on your computer. Only those that differ from the project are sent to be checked."
            onClick={choose}
          >
            Open my folder
          </button>
        </>
      )}
    </div>
  );
}

import React, { useState } from "react";
import { api } from "../lib/client";
import type { components } from "../api/schema";
import { Icon } from "./Icons";
import "./import-dialog.css";

/** Asks before a project is taken out of CodeAtlas. */
export function RemoveProject({
  project,
  close,
  removed,
}: {
  project: components["schemas"]["Repo"];
  close: () => void;
  removed: (id: string) => void;
}) {
  const dialog = React.useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  React.useLayoutEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  async function remove() {
    setBusy(true);
    setError("");
    try {
      const { response } = await api.DELETE("/repos/{repo}", {
        params: { path: { repo: project.id } },
      });
      // Gone already, from another tab for example, is what was asked for.
      if (!response.ok && response.status !== 404)
        throw Error(`It could not be deleted (${response.status}).`);
      removed(project.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }
  return (
    <dialog
      ref={dialog}
      className="import-dialog"
      aria-labelledby="remove-title"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
    >
      <div className="index-form">
        <div className="import-head">
          <h2 id="remove-title">Delete {project.name}?</h2>
        </div>
        <p className="import-lead">
          {import.meta.env.VITE_HOSTED
            ? "This deletes the stored copy and its map. You can add the project again."
            : "This takes the project and its map out of CodeAtlas. A folder on this computer stays as it is. A copy that CodeAtlas downloaded or unpacked is deleted, with any edits made in it."}
        </p>
        {error && (
          <p role="alert" className="import-error">
            <Icon name="alert" />
            <span>{error}</span>
          </p>
        )}
        <div className="import-foot">
          <small />
          <button type="button" autoFocus disabled={busy} onClick={close}>
            Cancel
          </button>
          <button className="danger" disabled={busy} onClick={remove}>
            {busy ? "Deleting…" : "Delete"}
          </button>
        </div>
      </div>
    </dialog>
  );
}

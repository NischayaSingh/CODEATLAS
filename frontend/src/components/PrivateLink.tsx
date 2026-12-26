import React, { useState } from "react";
import { openKey, ownKey, privateLink } from "../lib/access";
import { Icon } from "./Icons";

/** Copies the link that opens this browser's projects somewhere else. */
export function CopyPrivateLink() {
  const [link, setLink] = useState(""),
    [copied, setCopied] = useState(false),
    [error, setError] = useState("");
  async function copy() {
    setError("");
    try {
      const made = link || privateLink(await ownKey());
      setLink(made);
      try {
        await navigator.clipboard.writeText(made);
        setCopied(true);
        setTimeout(() => setCopied(false), 2200);
      } catch {
        // The link is shown below, so it can be copied by hand.
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  return (
    <div className="private-link">
      <button type="button" onClick={copy}>
        <Icon name="link" size={16} />
        {copied ? "Copied" : "Copy private link"}
      </button>
      <small>
        Opens these projects in another browser, or here again after you clear
        your cookies. Anyone with the link can see, add and remove them, so keep
        it like a password.
      </small>
      {link && (
        <input
          readOnly
          aria-label="Private link to your projects"
          value={link}
          onFocus={(e) => e.target.select()}
        />
      )}
      {error && (
        <p role="alert" className="import-error">
          <Icon name="alert" />
          <span>{error}</span>
        </p>
      )}
    </div>
  );
}

/** Asks before a private link replaces what this browser shows. */
export function OpenPrivateLink({
  accessKey,
  projects,
  close,
}: {
  accessKey: string;
  /** How many projects this browser has now. */
  projects: number;
  close: () => void;
}) {
  const dialog = React.useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  React.useLayoutEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  async function open() {
    setBusy(true);
    setError("");
    try {
      await openKey(accessKey);
      location.reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }
  return (
    <dialog
      ref={dialog}
      className="import-dialog"
      aria-labelledby="access-title"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
    >
      <div className="index-form">
        <div className="import-head">
          <h2 id="access-title">Open the projects behind this link?</h2>
        </div>
        <p className="import-lead">
          Only continue if you made this link yourself, or trust who sent it.
          Projects you add from now on can be seen by everyone who has it.
        </p>
        {projects > 0 && (
          <>
            <p className="import-lead">
              {projects === 1
                ? "The project now in this browser"
                : `The ${projects} projects now in this browser`}{" "}
              will no longer be shown here. To come back to{" "}
              {projects === 1 ? "it" : "them"}, copy{" "}
              {projects === 1 ? "its" : "their"} own link first.
            </p>
            <CopyPrivateLink />
          </>
        )}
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
          <button className="primary" disabled={busy} onClick={open}>
            {busy ? "Opening…" : "Open the projects"}
          </button>
        </div>
      </div>
    </dialog>
  );
}

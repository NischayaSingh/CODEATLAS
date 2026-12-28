import React, { useState } from "react";
import { api } from "../lib/client";
import type { components } from "../api/schema";
import { uploadZip } from "../lib/upload";
import { Icon } from "./Icons";
import { CopyPrivateLink } from "./PrivateLink";
import "./import-dialog.css";

type Job = components["schemas"]["Job"];
type Repo = components["schemas"]["Repo"];
const hosted = !!import.meta.env.VITE_HOSTED;
const megabytes = hosted ? 60 : 100;
const examples = ["pallets/flask", "pallets/click"];

/** Adds a project from a GitHub link, a folder on this computer or a ZIP. */
export function ImportDialog({
  close,
  done,
  repos,
  removed,
}: {
  close: () => void;
  done: (job: Job, sample?: boolean) => void;
  repos: Repo[];
  removed: (id: string) => void;
}) {
  const dialog = React.useRef<HTMLDialogElement>(null);
  const upload = React.useRef<HTMLInputElement>(null);
  const [path, setPath] = useState(""),
    [file, setFile] = useState<File>(),
    [over, setOver] = useState(false),
    [progress, setProgress] = useState(""),
    [error, setError] = useState("");
  const busy = !!progress;
  React.useLayoutEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  function choose(next?: File) {
    setError("");
    if (next && !/\.zip$/i.test(next.name)) {
      setError("That is not a ZIP file. Compress the project folder first.");
      next = undefined;
    } else if (next && next.size > megabytes * 1e6) {
      setError(
        `That ZIP is ${Math.ceil(next.size / 1e6)} MB, and the limit is ${megabytes} MB. ` +
          (hosted
            ? "Leave out images, libraries and build output, or add one folder of it."
            : "Leave out images, libraries and build output, or enter the folder instead."),
      );
      next = undefined;
    }
    setFile(next);
    if (next) setPath("");
    else if (upload.current) upload.current.value = "";
  }
  async function submit(e?: React.FormEvent, sample = false) {
    e?.preventDefault();
    if (busy) return;
    setError("");
    try {
      let job: Job;
      if (sample) {
        setProgress("Adding the sample");
        const r = await api.POST("/repos/sample");
        if (!r.data)
          throw Error(`The sample could not be added (${r.response.status}).`);
        job = r.data;
      } else if (file) {
        job = await uploadZip(file, hosted, setProgress);
      } else {
        setProgress("Fetching the code");
        const address = path.trim();
        const r = await api.POST("/repos", {
          body:
            hosted || address.startsWith("https://")
              ? { url: address, path: "" }
              : { path: address, url: "" },
        });
        if (!r.data) {
          const { detail } = r.error as { detail?: unknown };
          throw Error(
            typeof detail === "string"
              ? detail
              : `The server refused the import (${r.response.status})`,
          );
        }
        job = r.data;
      }
      while (job.state !== "done" && job.state !== "failed") {
        setProgress(job.message || "Working");
        await new Promise((r) => setTimeout(r, 300));
        const r = await api.GET("/jobs/{key}", {
          params: { path: { key: job.id } },
        });
        if (!r.data) throw Error("The import was interrupted. Try again.");
        job = r.data;
      }
      if (job.state === "failed") throw Error(job.message);
      done(job, sample);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setProgress("");
    }
  }
  return (
    <dialog
      ref={dialog}
      className="import-dialog"
      aria-labelledby="import-title"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
      onClose={() => {
        // A browser closes a dialog by itself when Esc is pressed again and again.
        if (dialog.current?.open) return;
        if (busy) dialog.current?.showModal();
        else close();
      }}
      onClick={(e) => {
        // A click on the dimmed page around the dialog closes it.
        if (e.target === dialog.current && !busy) close();
      }}
    >
      <form onSubmit={submit} className="index-form">
        <div className="import-head">
          <h2 id="import-title">Add a repository</h2>
          <button
            type="button"
            aria-label="Close"
            disabled={busy}
            onClick={close}
          >
            <Icon name="close" />
          </button>
        </div>
        <p className="import-lead">
          CodeAtlas reads the code and draws its map. Nothing in it is run.
        </p>
        <label className="import-field">
          <span>
            {hosted
              ? "Public GitHub link"
              : "GitHub link, or a folder on this computer"}
          </span>
          <span className="import-input">
            <Icon name="link" />
            <input
              autoFocus
              value={path}
              disabled={busy}
              onChange={(e) => {
                setPath(e.target.value);
                // The address typed last wins over a file chosen earlier.
                if (file) choose();
              }}
              placeholder={
                hosted
                  ? "https://github.com/owner/repo"
                  : "https://github.com/owner/repo or /path/to/project"
              }
            />
          </span>
        </label>
        <p className="import-examples">
          Try{" "}
          {examples.map((name) => (
            <button
              key={name}
              type="button"
              disabled={busy}
              onClick={() => {
                choose();
                setPath("https://github.com/" + name);
              }}
            >
              {name}
            </button>
          ))}
          <button
            type="button"
            disabled={busy}
            title="A small shop that comes with CodeAtlas, to try AI Impact on"
            onClick={() => submit(undefined, true)}
          >
            the sample shop
          </button>
        </p>
        <div className="import-or">
          <span>or</span>
        </div>
        <label
          className={
            "import-drop" + (over ? " over" : "") + (file ? " chosen" : "")
          }
          onDragOver={() => setOver(true)}
          onDragLeave={() => setOver(false)}
          onDrop={() => setOver(false)}
        >
          <Icon name={file ? "check" : "upload"} size={22} />
          <b>{file ? file.name : "Drop a ZIP of the project here"}</b>
          <small>
            {file
              ? Math.max(1, Math.round(file.size / 1024)).toLocaleString() +
                " KB · click to choose another"
              : "or click to choose one · up to " + megabytes + " MB"}
          </small>
          <input
            ref={upload}
            type="file"
            accept=".zip"
            disabled={busy}
            aria-label="Upload ZIP repository"
            onChange={(e) => choose(e.target.files?.[0])}
          />
        </label>
        {error && (
          <p role="alert" className="import-error">
            <Icon name="alert" />
            <span>{error}</span>
          </p>
        )}
        <div className="import-foot">
          <small>
            Reads Python, Java, TypeScript, JavaScript, Solidity, COBOL, JCL and
            FORTRAN.
            {hosted &&
              " The code and its map are kept in private storage tied to this browser."}
          </small>
          <button type="button" disabled={busy} onClick={close}>
            Cancel
          </button>
          <button
            className="primary"
            disabled={busy || (!file && !path.trim())}
          >
            {busy ? (
              <>
                <i className="spinner" aria-hidden="true" />
                {progress}…
              </>
            ) : (
              "Create map"
            )}
          </button>
        </div>
      </form>
      {repos.length > 0 && (
        <Projects repos={repos} disabled={busy} removed={removed} />
      )}
    </dialog>
  );
}

/** The projects already here, each with a way to take it out again. */
function Projects({
  repos,
  disabled,
  removed,
}: {
  repos: Repo[];
  disabled: boolean;
  removed: (id: string) => void;
}) {
  const [asking, ask] = useState(""),
    [working, setWorking] = useState(false),
    [error, setError] = useState("");
  async function remove(id: string) {
    setWorking(true);
    setError("");
    try {
      const { response } = await api.DELETE("/repos/{repo}", {
        params: { path: { repo: id } },
      });
      if (!response.ok && response.status !== 404)
        throw Error(`It could not be removed (${response.status}).`);
      ask("");
      removed(id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setWorking(false);
    }
  }
  return (
    <details className="import-projects">
      <summary>Your projects ({repos.length})</summary>
      <ul>
        {repos.map((r) => (
          <li key={r.id}>
            <span title={r.name}>{r.name}</span>
            {asking === r.id ? (
              <>
                <button
                  className="danger"
                  disabled={working}
                  onClick={() => remove(r.id)}
                >
                  Remove it
                </button>
                <button autoFocus disabled={working} onClick={() => ask("")}>
                  Keep it
                </button>
                <small>
                  {hosted
                    ? "This deletes the stored copy. You can add the project again."
                    : "A folder on this computer stays as it is. A copy that CodeAtlas downloaded or unpacked is deleted, with any edits made in it."}
                </small>
              </>
            ) : (
              <button
                aria-label={"Remove " + r.name}
                disabled={disabled || working}
                onClick={() => ask(r.id)}
              >
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>
      {hosted && <CopyPrivateLink />}
      {error && (
        <p role="alert" className="import-error">
          <Icon name="alert" />
          <span>{error}</span>
        </p>
      )}
    </details>
  );
}

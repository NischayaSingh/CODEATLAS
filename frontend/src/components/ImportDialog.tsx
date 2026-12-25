import React, { useState } from "react";
import { api } from "../lib/client";
import type { components } from "../api/schema";
import { Icon } from "./Icons";
import "./import-dialog.css";

type Job = components["schemas"]["Job"];
const hosted = !!import.meta.env.VITE_HOSTED;
const examples = ["pallets/flask", "pallets/click"];

/** Adds a project from a GitHub link, a folder on this computer or a ZIP. */
export function ImportDialog({
  close,
  done,
}: {
  close: () => void;
  done: (job: Job) => void;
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
    }
    setFile(next);
    if (next) setPath("");
    else if (upload.current) upload.current.value = "";
  }
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError("");
    try {
      let job: Job;
      if (file) {
        setProgress("Uploading " + file.name);
        const form = new FormData();
        form.append("file", file);
        const response = await fetch("/api/repos/upload", {
          method: "POST",
          body: form,
        });
        const reply = await response.json().catch(() => undefined);
        if (!response.ok)
          throw Error(reply?.detail ?? `Upload failed (${response.status})`);
        job = reply;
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
      done(job);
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
              : "or click to choose one · up to " +
                (hosted ? "20" : "100") +
                " MB"}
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
            Reads Python, Java, COBOL, JCL and FORTRAN.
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
    </dialog>
  );
}

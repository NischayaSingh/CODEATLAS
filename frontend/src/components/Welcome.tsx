import React from "react";
import { Icon } from "./Icons";
import "./welcome.css";

const storageKey = "codeatlas.welcome.seen";
export function firstVisit() {
  try {
    return localStorage.getItem(storageKey) !== "1";
  } catch {
    return true;
  }
}

export type Walkthrough = "explore" | "ask" | "impact";
const guides = {
  explore: {
    title: "Explore the map",
    steps: [
      ['[aria-label="Repository"]', "Choose a repository to explore."],
      [
        '[aria-label="Search or ask"]',
        "Search for a function, file, or endpoint by name.",
      ],
      [
        '[data-guide="lens"]',
        "Change the lens to color the Atlas map by domain, language, or complexity.",
      ],
    ],
  },
  ask: {
    title: "Ask a question",
    steps: [
      [
        ".copilot-suggestions",
        "Choose a suggested question to ask about the repository.",
      ],
      [
        '[aria-label="Search or ask"]',
        "Or write your own question about the selected code.",
      ],
      [
        '[aria-label="Search or ask"]',
        "Press Shift+Enter to get an answer with links to the symbols it cites.",
      ],
    ],
  },
  impact: {
    title: "Check what a change breaks",
    steps: [
      [
        '[aria-label="Search or ask"]',
        "Search for the code you plan to change and select it from the results.",
      ],
      [
        '[aria-label="Impact"]',
        "Open Impact to get a change report: the verdict, what breaks, the rules and the missing tests.",
      ],
      [
        '[data-guide="change"]',
        "Pick another function here, or paste a diff to check everything it changes at once.",
      ],
    ],
  },
} as const;

const modes: Walkthrough[] = ["explore", "ask", "impact"];
const descriptions = {
  explore: "See how your system fits together",
  ask: "Get answers backed by real code",
  impact: "Find out what a change could break",
};
const icons = {
  explore:
    "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Z M16 8l-2.5 5.5L8 16l2.5-5.5Z",
  ask: "M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-6 4V6a2 2 0 0 1 2-2Z M7 9h10 M7 13h6",
  impact: "M12 2l8 3v6c0 5-4 8-8 11-4-3-8-6-8-11V5Z M12 7v6 M12 16v1",
};

export function Welcome({
  start,
  close,
  addProject,
}: {
  addProject: () => void;
  start: (guide: Walkthrough) => void;
  close: () => void;
}) {
  const [remember, setRemember] = React.useState(true);
  function begin(key: Walkthrough) {
    start(key);
    setGuide(key);
  }
  const dialog = React.useRef<HTMLDialogElement>(null);
  const note = React.useRef<HTMLDivElement>(null);
  const [guide, setGuide] = React.useState<Walkthrough | null>(null);
  const [index, setIndex] = React.useState(0);
  const [rect, setRect] = React.useState<DOMRect | null>(null);
  const current = guide && guides[guide].steps[index];
  const selector = current?.[0];
  React.useLayoutEffect(() => {
    const el = dialog.current!;
    el.showModal();
    try {
      localStorage.setItem(storageKey, "1");
    } catch {
      /* Storage can be disabled. */
    }
    return () => el.close();
  }, []);
  const [available, setAvailable] = React.useState(true);
  React.useLayoutEffect(() => {
    if (!selector) return;
    let target: HTMLElement | null = null;
    let frame = 0;
    const measure = () => {
      const control = document.querySelector<HTMLElement>(selector);
      // A fresh workspace has no impact report until a repository is indexed.
      const next =
        control ?? document.querySelector<HTMLElement>('[data-guide="index"]');
      if (next !== target) {
        target = next;
        target?.scrollIntoView({ block: "nearest", inline: "nearest" });
      }
      setAvailable(!!control);
      const box = target?.getBoundingClientRect();
      setRect(box ?? null);
      if (!box || !note.current) return;
      const el = note.current;
      const bottom = box.bottom + 12;
      const top =
        bottom + el.offsetHeight <= window.innerHeight
          ? bottom
          : box.top - el.offsetHeight - 12;
      el.style.top =
        Math.max(8, Math.min(window.innerHeight - el.offsetHeight - 8, top)) +
        "px";
      el.style.left =
        Math.max(
          8,
          Math.min(window.innerWidth - el.offsetWidth - 8, box.left),
        ) + "px";
    };
    const schedule = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(measure);
    };
    measure();
    const observer = new MutationObserver(schedule);
    observer.observe(document.querySelector(".workspace-shell")!, {
      subtree: true,
      childList: true,
    });
    const resize = new ResizeObserver(schedule);
    resize.observe(document.body);
    if (note.current) resize.observe(note.current);
    window.addEventListener("scroll", schedule, true);
    window.addEventListener("resize", schedule);
    return () => {
      observer.disconnect();
      resize.disconnect();
      window.removeEventListener("scroll", schedule, true);
      window.removeEventListener("resize", schedule);
      cancelAnimationFrame(frame);
    };
  }, [selector]);
  return (
    <dialog
      ref={dialog}
      className={guide ? "welcome coach" : "welcome"}
      aria-labelledby="welcome-heading"
      onKeyDown={(event) => {
        if (guide || event.altKey || event.ctrlKey || event.metaKey) return;
        if (["1", "2", "3"].includes(event.key)) {
          event.preventDefault();
          begin(modes[Number(event.key) - 1]);
        }
        if (event.key === "Tab") {
          const controls =
            event.currentTarget.querySelectorAll<HTMLElement>("button, input");
          const first = controls[0],
            last = controls[controls.length - 1];
          if (document.activeElement === (event.shiftKey ? first : last)) {
            event.preventDefault();
            (event.shiftKey ? last : first).focus();
          }
        }
      }}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      {!guide ? (
        <div className="welcome-home">
          <div className="welcome-intro">
            <span className="welcome-mark">
              <Icon name="mark" size={28} />
            </span>
            <h2 id="welcome-heading">Welcome to CodeAtlas</h2>
            <p>Your code, as a map you can explore, question and trust.</p>
            <small>Pick a starting point. It takes about 30 seconds.</small>
          </div>
          <div className="welcome-cards">
            {modes.map((key) => (
              <button key={key} onClick={() => begin(key)}>
                <span className="welcome-icon">
                  <svg
                    aria-hidden="true"
                    width="40"
                    height="40"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.4"
                    strokeLinejoin="round"
                    strokeLinecap="round"
                  >
                    <path d={icons[key]} />
                  </svg>
                </span>
                {key === "explore" && (
                  <span className="welcome-badge">Start here</span>
                )}
                <strong>{guides[key].title}</strong>
                <span className="welcome-description">{descriptions[key]}</span>
                <span className="welcome-meta">
                  <span>3 steps</span>
                  <i aria-hidden="true">→</i>
                </span>
              </button>
            ))}
          </div>
          <div className="welcome-footer">
            <button className="welcome-own" onClick={addProject}>
              <Icon name="plus" size={16} />
              Use my own repository
            </button>
            <button onClick={close}>Skip for now</button>
            <small>Press ? any time to reopen</small>
            <label>
              <input
                type="checkbox"
                checked={remember}
                onChange={(event) => {
                  const checked = event.target.checked;
                  setRemember(checked);
                  try {
                    if (checked) localStorage.setItem(storageKey, "1");
                    else localStorage.removeItem(storageKey);
                  } catch {
                    /* Storage can be disabled. */
                  }
                }}
              />{" "}
              Don't show again
            </label>
          </div>
        </div>
      ) : (
        <>
          {rect && (
            <div
              aria-hidden="true"
              className="coach-ring"
              style={{
                top: rect.top - 3,
                left: rect.left - 3,
                width: rect.width + 6,
                height: rect.height + 6,
              }}
            />
          )}
          <div className="coach-note" ref={note} aria-live="polite">
            <small>Step {index + 1} of 3</small>
            <h2 id="welcome-heading">{guides[guide].title}</h2>
            <p>
              {available
                ? current?.[1]
                : "Add a repository to enable change analysis."}
            </p>
            <button onClick={close}>Skip</button>{" "}
            <button
              autoFocus
              onClick={() => (index === 2 ? close() : setIndex(index + 1))}
            >
              {index === 2 ? "Finish" : "Next"}
            </button>
          </div>
        </>
      )}
    </dialog>
  );
}

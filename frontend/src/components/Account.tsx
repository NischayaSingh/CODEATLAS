import React from "react";
import {
  askToSignIn,
  claim,
  dismissNotice,
  leaveCopilot,
  signIn,
  signOut,
  stopAsking,
  useAccount,
  type Reason,
} from "../lib/account";
import { Icon } from "./Icons";
import { useModel } from "../lib/assistant";
import "./account.css";

function GitHubMark({ size = 18 }: { size?: number }) {
  return (
    <svg
      className="icon"
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="currentColor"
    >
      <path d="M12 .3a12 12 0 0 0-3.8 23.4c.6.1.8-.3.8-.6v-2c-3.3.7-4-1.6-4-1.6-.6-1.4-1.4-1.8-1.4-1.8-1-.7.1-.7.1-.7 1.2 0 1.9 1.2 1.9 1.2 1 1.8 2.8 1.3 3.5 1 0-.8.4-1.3.7-1.6-2.7-.3-5.5-1.3-5.5-6 0-1.2.5-2.3 1.3-3.1-.2-.4-.6-1.6 0-3.2 0 0 1-.3 3.4 1.2a11.5 11.5 0 0 1 6 0c2.3-1.5 3.3-1.2 3.3-1.2.6 1.6.2 2.8 0 3.2.9.8 1.3 1.9 1.3 3.2 0 4.6-2.8 5.6-5.5 5.9.5.4.9 1 .9 2.2v3.3c0 .3.1.7.8.6A12 12 0 0 0 12 .3" />
    </svg>
  );
}

/** A request that says itself when it fails. */
function useAction() {
  const [problem, setProblem] = React.useState("");
  const run = (action: () => Promise<void>) => () => {
    setProblem("");
    action().catch((e) => setProblem(e instanceof Error ? e.message : ""));
  };
  return [problem, run] as const;
}

/** In the header: a way in, or who is signed in and what answers them. */
export function AccountMenu() {
  const { session } = useAccount();
  const menu = React.useRef<HTMLDivElement>(null);
  const [open, setOpen] = React.useState(false);
  const [missing, setMissing] = React.useState("");
  const [problem, run] = useAction();
  React.useEffect(() => {
    if (!open) return;
    // Not on blur: Safari gives a button no focus when it is clicked, so there it
    // would close under the pointer.
    const away = (e: Event) => {
      if (!menu.current?.contains(e.target as globalThis.Node)) setOpen(false);
    };
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      menu.current?.querySelector("button")?.focus();
    };
    addEventListener("pointerdown", away, true);
    addEventListener("focusin", away);
    addEventListener("keydown", key);
    return () => {
      removeEventListener("pointerdown", away, true);
      removeEventListener("focusin", away);
      removeEventListener("keydown", key);
    };
  }, [open]);
  if (!session?.available) return null;
  const { person, copilot } = session;
  // A picture that does not load leaves nothing to click.
  const picture = person?.picture !== missing && person?.picture;
  if (!person)
    return (
      <button className="sign-in" onClick={() => askToSignIn("account")}>
        <GitHubMark size={16} />
        <span>Sign in</span>
      </button>
    );
  return (
    <div ref={menu} className="account-menu">
      <button
        className="account-face"
        aria-label={"Account of " + person.login}
        aria-expanded={open}
        title={"Signed in as " + person.login}
        onClick={() => setOpen(!open)}
      >
        {picture ? (
          // A hand that moves while it clicks would drag the picture away instead.
          <img
            src={picture}
            alt=""
            width={26}
            height={26}
            draggable={false}
            onError={() => setMissing(picture)}
          />
        ) : (
          <GitHubMark size={22} />
        )}
        {copilot === "on" && <i title="Your GitHub Copilot answers" />}
      </button>
      <div hidden={!open}>
        <p>
          <b>{person.name}</b>
          <small>@{person.login}</small>
          {!session.local && (
            <a
              href={"https://github.com/" + encodeURIComponent(person.login)}
              target="_blank"
              rel="noreferrer"
            >
              Your profile on GitHub
            </a>
          )}
        </p>
        {(session.copilot_offered || session.local) && (
          <section>
            <b>
              <Icon name="spark" size={15} />
              GitHub Copilot {copilot === "on" ? "is on" : "is off"}
            </b>
            <small>
              {copilot === "on"
                ? "It answers in Ask AI and AI Impact, and counts towards your plan."
                : copilot === "expired"
                  ? "GitHub’s permission ran out. Turn it on again to go on."
                  : "Rules answer your questions, without AI."}
            </small>
            {copilot === "on" ? (
              <button onClick={run(leaveCopilot)}>Turn off</button>
            ) : (
              <button
                onClick={() => {
                  setOpen(false);
                  askToSignIn("copilot");
                }}
              >
                Turn on
              </button>
            )}
          </section>
        )}
        {problem && <small role="alert">{problem}</small>}
        <button onClick={run(signOut)}>Sign out</button>
      </div>
    </div>
  );
}

const titles: Record<Reason, string> = {
  account: "Sign in to CodeAtlas",
  project: "Sign in to add your own code",
  copilot: "Get answers from your GitHub Copilot",
};

/** Asks before anybody is sent to GitHub, and says what their Copilot is used for. */
export function SignIn() {
  const { session, asked } = useAccount();
  return asked ? <SignInDialog reason={asked} session={session} /> : null;
}

function SignInDialog({
  reason,
  session,
}: {
  reason: Reason;
  session: ReturnType<typeof useAccount>["session"];
}) {
  const dialog = React.useRef<HTMLDialogElement>(null);
  const [leaving, setLeaving] = React.useState(false);
  const [problem, setProblem] = React.useState("");
  React.useLayoutEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  function go(withCopilot: boolean) {
    setLeaving(true);
    setProblem("");
    signIn(withCopilot)
      .catch((e) => setProblem(e instanceof Error ? e.message : String(e)))
      // On the way to GitHub this page is left, so the button stays as it is.
      .finally(() => session?.local && setLeaving(false));
  }
  const person = session?.person;
  const local = session?.local;
  const getting = local && session?.copilot_getting;
  // On one's own computer what is missing is downloaded on the way.
  const offered = session?.copilot_offered || local;
  const missing = local && !session?.copilot_offered;
  const trouble = problem || (!getting && session?.copilot_problem);
  return (
    <dialog
      ref={dialog}
      className="import-dialog sign-in-dialog"
      aria-labelledby="sign-in-title"
      onCancel={(e) => {
        e.preventDefault();
        stopAsking();
      }}
      onClick={(e) => {
        if (e.target === dialog.current) stopAsking();
      }}
    >
      <div className="index-form">
        <div className="import-head">
          <h2 id="sign-in-title">{titles[reason]}</h2>
          <button type="button" aria-label="Close" onClick={stopAsking}>
            <Icon name="close" />
          </button>
        </div>
        {!session?.available ? (
          <p className="import-lead">
            Signing in is not set up on this site yet. The sample projects are
            open to everyone.
          </p>
        ) : (
          <>
            <ul>
              {!person && (
                <li>
                  <Icon name="folder" />
                  {local ? (
                    <span>
                      <b>With the GitHub account of this computer</b>
                      It is the one that the <code>gh</code> command is signed
                      in with. Your projects stay on this computer.
                    </span>
                  ) : (
                    <span>
                      <b>Your projects, private to you</b>
                      CodeAtlas reads your name and picture from GitHub, and
                      none of your repositories. GitHub asks for your password
                      and your two-factor code itself, when it needs them.
                      CodeAtlas never sees them.
                    </span>
                  )}
                </li>
              )}
              {offered && (
                <li>
                  <Icon name="spark" />
                  <span>
                    <b>Answers from your own Copilot</b>
                    It answers in Ask AI and explains edits in AI Impact. This
                    needs a GitHub Copilot plan and counts towards it. Your
                    questions and the code they are about are sent to GitHub.
                  </span>
                </li>
              )}
              {missing && (
                <li>
                  <Icon name="download" />
                  <span>
                    <b>A download, once</b>
                    Copilot’s own program is not on this computer yet. It is
                    about 160 MB and comes from Microsoft and GitHub.
                  </span>
                </li>
              )}
            </ul>
            {getting && (
              <p role="status" className="import-lead">
                {missing
                  ? "Downloading GitHub Copilot. This can take a few minutes, and you can close this window meanwhile."
                  : "Asking GitHub whether Copilot works for your account…"}
              </p>
            )}
            {trouble && (
              <p role="alert" className="import-error">
                <Icon name="alert" />
                <span>{trouble}</span>
              </p>
            )}
            <div className="sign-in-ways">
              <button
                className="primary"
                autoFocus
                hidden={!!person && !offered}
                disabled={leaving || getting}
                onClick={() => go(!!offered)}
              >
                <GitHubMark />
                {getting
                  ? "Getting Copilot ready…"
                  : leaving
                    ? local
                      ? "Signing in…"
                      : "Opening GitHub…"
                    : person
                      ? missing
                        ? "Download and turn on my Copilot"
                        : "Turn on my Copilot"
                      : offered
                        ? "Sign in and use my Copilot"
                        : "Sign in with GitHub"}
              </button>
              {offered && !person && (
                <button disabled={leaving || getting} onClick={() => go(false)}>
                  Sign in without Copilot
                </button>
              )}
            </div>
          </>
        )}
      </div>
    </dialog>
  );
}

/** Where questions are asked: the reader's own Copilot could answer them. */
export function OfferCopilot() {
  const { session } = useAccount();
  const model = useModel();
  if (!session?.available || session.copilot === "on") return null;
  if (!session.copilot_offered && !session.local) return null;
  const expired = session.copilot === "expired";
  const failed = session.copilot_problem;
  return (
    <p className="offer-copilot">
      <span>
        {session.copilot_getting
          ? "Getting your GitHub Copilot ready. This can take a few minutes."
          : expired
            ? "GitHub’s permission to use your Copilot ran out."
            : failed
              ? "Your GitHub Copilot could not be turned on."
              : model
                ? "Your own GitHub Copilot can answer instead."
                : "Rules answer here. Your GitHub Copilot can do it instead."}
      </span>
      <button type="button" onClick={() => askToSignIn("copilot")}>
        <GitHubMark size={14} />
        {session.copilot_getting
          ? "Show"
          : expired
            ? "Turn it on again"
            : failed
              ? "See why"
              : session.person
                ? "Use my Copilot"
                : "Sign in to use my Copilot"}
      </button>
    </p>
  );
}

/** What there is to say after signing in. */
export function AccountNotice() {
  const { session } = useAccount();
  if (!session?.notice) return null;
  return (
    <div
      className={"toast" + (session.notice.good ? " good" : "")}
      role="status"
    >
      <Icon name={session.notice.good ? "check" : "alert"} />
      <p>{session.notice.text}</p>
      <button aria-label="Dismiss" onClick={dismissNotice}>
        <Icon name="close" size={16} />
      </button>
    </div>
  );
}

const LATER = "codeatlas.earlier";
function saidLater() {
  try {
    return localStorage.getItem(LATER) === "later";
  } catch {
    return false;
  }
}

/** Among the projects: those that this browser added before anybody could sign in. */
export function EarlierProjects() {
  const { session } = useAccount();
  const [later, setLater] = React.useState(saidLater);
  const [moving, setMoving] = React.useState(false);
  const [problem, run] = useAction();
  const count = session?.unclaimed ?? 0;
  if (!count || !session?.person) return null;
  const one = count === 1;
  const names = session.unclaimed_names ?? [];
  // The page is loaded again once they are moved.
  const move = run(() => {
    setMoving(true);
    return claim().catch((e) => {
      setMoving(false);
      throw e;
    });
  });
  if (later)
    return (
      <p className="home-later">
        {problem ||
          (one
            ? "A project that you added before you signed in is not in your account."
            : `${count} projects that you added before you signed in are not in your account.`)}{" "}
        <button disabled={moving} onClick={move}>
          Move {one ? "it" : "them"} here
        </button>
      </p>
    );
  return (
    <div className="home-earlier">
      <Icon name="folder" size={20} />
      <p>
        <b>
          {one
            ? "You added a project before you signed in"
            : `You added ${count} projects before you signed in`}
        </b>
        <span role={problem ? "alert" : undefined}>
          {problem ||
            (names.length ? names.join(", ") + ". " : "") +
              `Move ${one ? "it" : "them"} to your account to open ${one ? "it" : "them"} here and wherever you sign in.`}
        </span>
      </p>
      <div>
        <button className="primary" disabled={moving} onClick={move}>
          {moving ? "Moving…" : "Move to my account"}
        </button>
        <button
          disabled={moving}
          onClick={() => {
            setLater(true);
            try {
              localStorage.setItem(LATER, "later");
            } catch {
              /* Then it is offered again next time. */
            }
          }}
        >
          Not now
        </button>
      </div>
    </div>
  );
}

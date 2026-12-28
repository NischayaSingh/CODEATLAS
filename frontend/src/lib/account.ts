import React from "react";
import { modelChanged } from "./assistant";

export const hosted = !!import.meta.env.VITE_HOSTED;

type Session = {
  /** Whether this site has signing in set up. */
  available: boolean;
  /** On one's own computer: the account is that of the computer, and guards nothing. */
  local?: boolean;
  person: { id: string; login: string; name: string; picture: string } | null;
  /** Whether visitors can be answered by their own GitHub Copilot. */
  copilot_offered: boolean;
  copilot: "" | "on" | "expired";
  /** On one's own computer: it is being got ready, or why it could not be. */
  copilot_getting?: boolean;
  copilot_problem?: string;
  /** Projects this browser saved before there were accounts. */
  unclaimed?: number;
  /** What they are called, for whoever is signed in. */
  unclaimed_names?: string[];
  /** What the server has to say after coming back from GitHub. */
  notice?: { text: string; good: boolean } | null;
};
/** Why somebody is asked to sign in. */
export type Reason = "account" | "project" | "copilot";
type Account = { session?: Session; asked?: Reason };

let account: Account = {};
const listeners = new Set<() => void>();
function change(next: Partial<Account>) {
  account = { ...account, ...next };
  listeners.forEach((tell) => tell());
}
function subscribe(tell: () => void) {
  listeners.add(tell);
  return () => {
    listeners.delete(tell);
  };
}

async function load() {
  // Links of the time before accounts carried a key to somebody's projects.
  const old = /^#access=/.test(location.hash);
  if (old) history.replaceState(null, "", location.pathname);
  const response = await fetch("/api/session");
  if (!response.ok) return;
  const session: Session = await response.json();
  if (old)
    session.notice = {
      text: "Private links no longer work. Sign in with the browser that made this one to keep its projects.",
      good: false,
    };
  change({ session });
}
// Read once, before the page changes its address.
void load()
  .then(() => (account.session?.copilot_getting ? follow() : undefined))
  .catch(() => {});

let following = false;
/** Looks again until Copilot is ready. The first time it is downloaded, which takes
 *  minutes, and the page stays usable. */
async function follow() {
  if (following) return;
  following = true;
  while (account.session?.copilot_getting) {
    await new Promise((done) => setTimeout(done, 1500));
    await load().catch(() => {});
  }
  following = false;
  modelChanged();
  if (account.session?.copilot !== "on") return;
  const text = "Your GitHub Copilot answers now, in Ask AI and AI Impact.";
  change({
    session: { ...account.session, notice: { text, good: true } },
    asked: undefined,
  });
}

/** Who is signed in. Without a session it is not known yet. */
export const useAccount = () =>
  React.useSyncExternalStore(subscribe, () => account);

export function askToSignIn(asked: Reason) {
  change({ asked });
  // Copilot may have been installed since the page was opened.
  if (account.session?.local) void load().catch(() => {});
}
export const stopAsking = () => change({ asked: undefined });

/** Whether adding a project has to wait until somebody signed in. */
export const mustSignIn = () => {
  const { session } = account;
  return !!session && !session.local && !session.person;
};

/** Uses the account of this computer, or goes to GitHub, which sends people back. */
export async function signIn(withCopilot: boolean) {
  if (account.session?.local) return choose(withCopilot);
  const query = new URLSearchParams({ next: location.hash });
  if (withCopilot) query.set("copilot", "true");
  location.assign("/api/auth/github?" + query);
}

async function post(address: string, method = "POST", body?: object) {
  const response = await fetch("/api/" + address, {
    method,
    ...(body && {
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  });
  if (response.ok) return;
  const reply = await response.json().catch(() => undefined);
  throw Error(
    typeof reply?.detail === "string"
      ? reply.detail
      : `That did not work (${response.status}).`,
  );
}
async function choose(copilot: boolean) {
  await post("session", "POST", { copilot });
  await load();
  if (copilot) return follow();
  modelChanged();
  stopAsking();
}
export async function signOut() {
  if (account.session?.local) {
    await post("session", "DELETE");
    return location.reload();
  }
  await post("auth/out");
  // The projects on screen are no longer open to this browser.
  history.replaceState(null, "", "#home");
  location.reload();
}
export async function leaveCopilot() {
  if (account.session?.local) return choose(false);
  await post("auth/copilot/out");
  location.reload();
}
/** Moves projects from before there were accounts into this one. */
export async function claim() {
  await post("claim");
  location.reload();
}
export function dismissNotice() {
  if (account.session)
    change({ session: { ...account.session, notice: null } });
}

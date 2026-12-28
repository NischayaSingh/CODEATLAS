// The address bar says what is on screen: project, view and selected symbol.
// That makes any view shareable and gives the browser's back button meaning.
import React from "react";

export type Link = { repo: string; view: string; at: string };

export function readLink(hash = location.hash): Link {
  const q = new URLSearchParams(hash.replace(/^#/, ""));
  return {
    repo: q.get("repo") ?? "",
    view: q.get("view") ?? "",
    at: q.get("at") ?? "",
  };
}

/** The front page, which belongs to no project. */
export const HOME: Link = { repo: "", view: "", at: "" };

export function writeLink(link: Link) {
  if (!link.repo) return "#home";
  const q = new URLSearchParams({ repo: link.repo, view: link.view });
  if (link.at) q.set("at", link.at);
  return "#" + q.toString();
}

/**
 * Record each change of project, view or selection in the history, and hand
 * back a link when the user goes back or forward.
 */
export function useHistory(
  link: Link | undefined,
  onNavigate: (to: Link) => void,
) {
  const navigate = React.useRef(onNavigate);
  navigate.current = onNavigate;
  const started = React.useRef(false);
  const next = link ? writeLink(link) : "";
  React.useEffect(() => {
    if (!next) return;
    // Several values change one after another; record only where they settle.
    const timer = setTimeout(() => {
      if (location.hash !== next)
        history[started.current ? "pushState" : "replaceState"](null, "", next);
      started.current = true;
    }, 120);
    return () => clearTimeout(timer);
  }, [next]);
  React.useEffect(() => {
    const back = () => navigate.current(readLink());
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);
}

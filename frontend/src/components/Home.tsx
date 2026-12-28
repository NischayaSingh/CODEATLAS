import type { components } from "../api/schema";
import { Icon } from "./Icons";
import { askToSignIn, hosted, useAccount } from "../lib/account";
import { Samples } from "./Samples";
import { EarlierProjects } from "./Account";
import "./home.css";

type Repo = components["schemas"]["Repo"];

const uses = [
  [
    "explore",
    "Explore",
    "The architecture, the dependencies and a 3D map, all drawn from the source.",
  ],
  [
    "trace",
    "Trace",
    "Follow a request from its entry point to the data, step by step.",
  ],
  [
    "impact",
    "Check a change",
    "See what depends on the code before you edit it, and which tests to run.",
  ],
  [
    "spark",
    "Ask the code",
    "Ask in plain words. Answers link to the lines they come from.",
  ],
  [
    "history",
    "Look back",
    "Step through earlier versions, or compare two of them.",
  ],
  [
    "trust",
    "Know the limits",
    "How often the links are right, measured on real projects.",
  ],
] as const;

/** The front page: what CodeAtlas is, and the projects that are here. */
export function Home({
  repos: all,
  loaded,
  city,
  open,
  add,
  added,
  remove,
}: {
  repos: Repo[];
  /** Whether the list of projects has arrived. */
  loaded: boolean;
  /** Whether the city stands behind this page. */
  city: boolean;
  open: (id: string, guided?: boolean) => void;
  add: () => void;
  /** A sample was added. The guided one opens on AI Impact. */
  added: (job: components["schemas"]["Job"], guided: boolean) => void;
  remove: (repo: Repo) => void;
}) {
  const { session } = useAccount();
  // On the hosted copy the samples are open to everyone, and stand further below.
  const repos = hosted ? all.filter((r) => !r.sample) : all;
  const nameOf = (id: string) => repos.find((r) => r.id === id)?.name;
  return (
    <main className="home">
      <div className="home-hero">
        <div data-covers="left">
          <h1>
            {city
              ? "Walk through your code like a city"
              : "See how a codebase really fits together"}
          </h1>
          <p>
            {city
              ? "Every file is a building and every function a floor. Follow a request from door to data, and find out what a change could break."
              : "CodeAtlas draws the architecture, follows requests through the code and shows what a change could break."}
          </p>
          <button className="primary" onClick={add}>
            <Icon name="plus" size={16} />
            Add a repository
          </button>
          {city && (
            <small>
              The city you see is CodeAtlas itself.{" "}
              <span>Drag it to look around, or click a building.</span>
            </small>
          )}
        </div>
      </div>
      <div className="home-body" data-covers="bottom">
        <section aria-labelledby="home-projects">
          <h2 id="home-projects">
            Your projects
            {repos.length > 0 && <small>{repos.length}</small>}
          </h2>
          <EarlierProjects />
          {repos.length > 0 ? (
            <ul className="home-projects">
              {repos.map((r) => (
                <li key={r.id}>
                  <button
                    className="home-open"
                    title={"Open " + r.name}
                    onClick={() => open(r.id)}
                  >
                    <Icon name="folder" />
                    <span>
                      <b>{r.name}</b>
                      {r.version_of && (
                        <small>
                          Saved version
                          {nameOf(r.version_of) &&
                            " of " + nameOf(r.version_of)}
                        </small>
                      )}
                    </span>
                  </button>
                  {(!hosted || r.role === "owner") && (
                    <button
                      className="home-delete"
                      aria-label={"Delete " + r.name}
                      title={"Delete " + r.name}
                      onClick={() => remove(r)}
                    >
                      <Icon name="trash" size={16} />
                    </button>
                  )}
                </li>
              ))}
            </ul>
          ) : hosted && session && !session.person ? (
            <p className="home-none">
              {(session.unclaimed ?? 0) > 0
                ? "Projects you added in this browser before are waiting for you. "
                : "Your own projects stand here, private to you. "}
              <button
                className="home-sign-in"
                onClick={() => askToSignIn("project")}
              >
                Sign in
              </button>
            </p>
          ) : (
            <p className="home-none">
              {loaded
                ? "Nothing here yet. Add a repository to see its map."
                : "Loading your projects…"}
            </p>
          )}
        </section>
        <Samples open={open} added={added} />
        <section aria-labelledby="home-uses">
          <h2 id="home-uses">What you can do</h2>
          <ul className="home-uses">
            {uses.map(([icon, title, text]) => (
              <li key={title}>
                <Icon name={icon} size={20} />
                <b>{title}</b>
                <span>{text}</span>
              </li>
            ))}
          </ul>
        </section>
        <p className="home-reads">
          Reads Python, Java, TypeScript, JavaScript, Solidity, COBOL, JCL and
          FORTRAN. Code is analyzed, never run.
        </p>
      </div>
    </main>
  );
}

import type { components } from "../api/schema";
import { Icon } from "./Icons";
import { askToSignIn, hosted, useAccount } from "../lib/account";
import { EarlierProjects } from "./Account";
import type { Place } from "../lib/place";
import { AI_IMPACT, GUIDED, Samples, Situations, useSamples } from "./Samples";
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
    "See what depends on the code before you edit it, how risky it is and why, and which tests to run.",
  ],
  [
    "spark",
    "AI Impact",
    "Edit the code and let AI say what the edit does. Its quotes are checked against the source.",
  ],
  [
    "help",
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
    "How often the links are right, and what the risk score is based on.",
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
  open: (id: string, place?: Place) => void;
  add: () => void;
  /** A sample was added, to be opened on some screen. */
  added: (job: components["schemas"]["Job"], place: Place) => void;
  remove: (repo: Repo) => void;
}) {
  const { session } = useAccount();
  const shelf = useSamples({ open, added });
  const guided = shelf.all.some((s) => s.id === GUIDED);
  // On the hosted copy the samples are open to everyone, and stand further below.
  const repos = hosted ? all.filter((r) => !r.sample) : all;
  const nameOf = (id: string) => repos.find((r) => r.id === id)?.name;
  return (
    <main className="home">
      <div className="home-hero">
        <div data-covers="left">
          <h1>Know what a change breaks before you make it</h1>
          <p>
            For teams who have to change a system they did not write, such as a
            bank’s COBOL.{" "}
            {city
              ? "Walk through the code like a city: every file is a building. Pick one to see what depends on it, how risky a change is and what to test."
              : "See what depends on a piece of code, how risky a change is and what to test."}
          </p>
          <div className="home-start">
            <button className="primary" onClick={add}>
              <Icon name="plus" size={16} />
              Add a repository
            </button>
            {guided && (
              <button
                disabled={!!shelf.adding}
                onClick={() => shelf.start(GUIDED, GUIDED, AI_IMPACT)}
              >
                <Icon name="spark" size={16} />
                Try AI Impact
              </button>
            )}
          </div>
          {city && (
            <small>
              The city you see is CodeAtlas itself.{" "}
              <span>Drag it to look around, or click a building.</span>
            </small>
          )}
        </div>
      </div>
      <div className="home-body" data-covers="bottom">
        <Situations shelf={shelf} />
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
        <Samples shelf={shelf} />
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

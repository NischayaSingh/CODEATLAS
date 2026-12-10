import React from "react";
import { createRoot } from "react-dom/client";
import createClient from "openapi-fetch";
import type { paths } from "./api/schema";
import "./style.css";
const api = createClient<paths>({ baseUrl: "/api" });
function App() {
  const [status, setStatus] = React.useState("Connecting");
  React.useEffect(() => {
    api
      .GET("/health")
      .then((r) => setStatus(r.data?.status ?? "Unavailable"))
      .catch(() => setStatus("Unavailable"));
  }, []);
  return (
    <>
      <header>
        ⌖　CodeAtlas <small>Repository intelligence</small>
      </header>
      <main>
        <aside>Explorer</aside>
        <section>
          <h1>Repository atlas</h1>
          <p>Index a repository to explore its source.</p>
        </section>
        <aside>Inspector</aside>
      </main>
      <footer>Analysis engine · {status}</footer>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);

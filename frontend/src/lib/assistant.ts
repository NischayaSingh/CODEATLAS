import React from "react";
import { api } from "./client";

let asked: Promise<string> | undefined;

/** The language model that is set up, or an empty text. Without one, answers come from
 *  rules that read the code, and must not be called AI. */
export function useModel() {
  const [model, setModel] = React.useState("");
  React.useEffect(() => {
    let live = true;
    asked ??= api
      .GET("/drafts/assistant")
      .then((r) => r.data?.model ?? "")
      .catch(() => "");
    void asked.then((found) => live && setModel(found));
    return () => {
      live = false;
    };
  }, []);
  return model;
}

/** What asking a question is called: AI only when a model answers. */
export const askName = (model: string) => (model ? "Ask AI" : "Ask the code");

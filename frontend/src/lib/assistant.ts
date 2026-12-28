import React from "react";
import { api } from "./client";

let asked: Promise<string> | undefined;
const readers = new Set<() => void>();

/** The language model that is set up, or an empty text. Without one, answers come from
 *  rules that read the code, and must not be called AI. */
export const useModel = () => useKnownModel() ?? "";

/** The same, but undefined until the server has said which one it is. */
export function useKnownModel() {
  const [model, setModel] = React.useState<string>();
  React.useEffect(() => {
    let live = true;
    const read = () => {
      asked ??= api
        .GET("/drafts/assistant")
        .then((r) => r.data?.model ?? "")
        .catch(() => "");
      void asked.then((found) => live && setModel(found));
    };
    read();
    readers.add(read);
    return () => {
      live = false;
      readers.delete(read);
    };
  }, []);
  return model;
}

/** Asks again which model answers, after it was turned on or off on this page. */
export function modelChanged() {
  asked = undefined;
  readers.forEach((read) => read());
}

/** What asking a question is called: AI only when a model answers. */
export const askName = (model: string) => (model ? "Ask AI" : "Ask the code");

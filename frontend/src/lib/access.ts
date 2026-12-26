/**
 * A private link opens the projects of one browser in another. The key sits after
 * the # sign, a part of the address that browsers never send to a server.
 */
const PATTERN = /^#access=([a-f0-9]{64})$/;

export const privateLink = (key: string) =>
  location.origin + location.pathname + "#access=" + key;

/** The key in the address, taken out of it so that it is not copied or kept. */
export function takeKey() {
  const key = PATTERN.exec(location.hash)?.[1] ?? "";
  if (key) history.replaceState(null, "", location.pathname + location.search);
  return key;
}

/** Read before anything else on the page changes the address. */
export const firstKey = takeKey();

export async function ownKey(): Promise<string> {
  const response = await fetch("/api/access");
  if (!response.ok) throw Error("The link could not be made. Try again.");
  return (await response.json()).key;
}

export async function openKey(key: string) {
  const response = await fetch("/api/access", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ key }),
  });
  if (response.ok) return;
  const reply = await response.json().catch(() => undefined);
  throw Error(reply?.detail ?? `The link did not open (${response.status}).`);
}

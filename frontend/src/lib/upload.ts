// Vercel refuses a request over 4.5 MB, so a larger ZIP goes up in pieces.
const PIECE = 4_000_000;

async function answer(response: Response) {
  const reply = await response.json().catch(() => undefined);
  if (!response.ok)
    throw Error(reply?.detail ?? `Upload failed (${response.status})`);
  return reply;
}

/** Sends a ZIP to be read, and says how far it is. */
export async function uploadZip(
  file: File,
  hosted: boolean,
  report: (progress: string) => void,
) {
  if (!hosted || file.size <= PIECE) {
    report("Uploading " + file.name);
    const form = new FormData();
    form.append("file", file);
    return answer(
      await fetch("/api/repos/upload", { method: "POST", body: form }),
    );
  }
  const id = [...crypto.getRandomValues(new Uint8Array(16))]
    .map((n) => n.toString(16).padStart(2, "0"))
    .join("");
  const count = Math.ceil(file.size / PIECE);
  for (let n = 0; n < count; n++) {
    report(`Uploading ${file.name}, ${Math.round((n / count) * 100)}%`);
    const send = async () => {
      const response = await fetch(`/api/uploads/${id}/${n}`, {
        method: "PUT",
        body: file.slice(n * PIECE, (n + 1) * PIECE),
      });
      if (!response.ok) await answer(response);
    };
    // One lost connection should not cost the whole upload.
    await send().catch(send);
  }
  report("Reading the code");
  return answer(
    await fetch("/api/uploads/" + id, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: file.name, count }),
    }),
  );
}

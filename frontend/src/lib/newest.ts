/** Keeps the newest of the answers that come in. The server can be slower with an early
 *  question than with a later one, and its answer must not replace the later one. */
export class Newest<T> {
  value?: T;
  private revision = -1;

  /** Takes an answer about this revision of the edits. Says no if it comes too late. */
  take(revision: number, value: T | undefined) {
    if (revision < this.revision) return false;
    this.revision = revision;
    this.value = value;
    return true;
  }
}

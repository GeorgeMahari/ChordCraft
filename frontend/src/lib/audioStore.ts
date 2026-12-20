/**
 * Keeps the user's own audio files in this browser (IndexedDB), so an arrangement can be played
 * along with its recording later. The server deletes uploads after analysis and never serves them.
 * Every function degrades to "not stored" when IndexedDB is unavailable (e.g. private mode).
 */
const DB_NAME = "chordcraft-audio";
const STORE = "files";
const MAX_FILES = 15;

interface Entry {
  key: string;
  name: string;
  blob: Blob;
  savedAt: number;
}

function request<T>(req: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function withStore<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => Promise<T>): Promise<T | null> {
  try {
    const open = indexedDB.open(DB_NAME, 1);
    open.onupgradeneeded = () => open.result.createObjectStore(STORE, { keyPath: "key" });
    const db = await request(open);
    try {
      const transaction = db.transaction(STORE, mode);
      const finished = new Promise<void>((resolve, reject) => {
        transaction.oncomplete = () => resolve();
        transaction.onabort = transaction.onerror = () => reject(transaction.error);
      });
      const [result] = await Promise.all([work(transaction.objectStore(STORE)), finished]);
      return result;
    } finally {
      db.close();
    }
  } catch {
    return null;
  }
}

export const jobKey = (jobId: string) => `job:${jobId}`;
/** Keys include the user, so accounts sharing a browser do not see each other's files. */
export const arrangementKey = (userId: number, arrangementId: number) => `arrangement:${userId}:${arrangementId}`;

export async function saveAudio(key: string, file: Blob, name: string): Promise<boolean> {
  const saved = await withStore("readwrite", async (store) => {
    await request(store.put({ key, name, blob: file, savedAt: Date.now() } satisfies Entry));
    const entries = (await request(store.getAll())) as Entry[];
    const old = entries.sort((a, b) => b.savedAt - a.savedAt).slice(MAX_FILES);
    await Promise.all(old.map((entry) => request(store.delete(entry.key))));
    return true;
  });
  return saved ?? false;
}

export async function loadAudio(key: string): Promise<File | null> {
  const entry = await withStore("readonly", (store) => request(store.get(key)) as Promise<Entry | undefined>);
  return entry ? new File([entry.blob], entry.name, { type: entry.blob.type }) : null;
}

export async function removeAudio(key: string): Promise<void> {
  await withStore("readwrite", (store) => request(store.delete(key)));
}

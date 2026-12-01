/**
 * Runs one task at a time across the tabs of the shop.
 *
 * Refresh tokens rotate, and core-api ends every session of a user who presents a rotated one
 * (B5 2-1). Two tabs refreshing at once would do exactly that, so everything that changes the
 * refresh cookie runs under this lock.
 */
export type Lock = <T>(task: () => Promise<T>) => Promise<T>;

export const LOCK_NAME = "mirra_session";

export function createLock(name = LOCK_NAME): Lock {
  const fallback = createLeaseLock(name);
  return async <T>(task: () => Promise<T>): Promise<T> => {
    if (typeof navigator !== "undefined" && navigator.locks) {
      // The browser releases the lock when the tab closes.
      return (await navigator.locks.request(name, task)) as T;
    }
    return fallback(task);
  };
}

const LEASE_MS = 10_000; // a closed tab blocks the others no longer than this
const RENEW_MS = 2_000;
const SETTLE_MS = 50; // long enough for a competing write to become visible
const POLL_MS = 100;

/**
 * For browsers without Web Locks: a lease in localStorage (it holds the random name of a tab,
 * never a token). Weaker than a real lock, because storage offers no atomic "write if free".
 */
export function createLeaseLock(
  key: string,
  owner: string = Math.random().toString(36).slice(2),
): Lock {
  let queue: Promise<unknown> = Promise.resolve(); // one task at a time within this tab

  async function run<T>(task: () => Promise<T>): Promise<T> {
    const storage = usableStorage(key);
    if (!storage) return task(); // no way to see other tabs
    const take = () =>
      storage.setItem(key, JSON.stringify({ owner, until: Date.now() + LEASE_MS }));
    const mine = () => readLease(storage, key)?.owner === owner;
    for (;;) {
      const lease = readLease(storage, key);
      if (!lease || lease.until <= Date.now()) {
        take();
        await sleep(SETTLE_MS);
        if (mine()) break;
      }
      await sleep(POLL_MS);
    }
    const renewal = setInterval(() => {
      if (mine()) take();
    }, RENEW_MS);
    try {
      return await task();
    } finally {
      clearInterval(renewal);
      if (mine()) storage.removeItem(key);
    }
  }

  return <T>(task: () => Promise<T>): Promise<T> => {
    const result = queue.then(() => run(task));
    // The caller receives a failure; the queue only needs to know that the task is over.
    queue = result.catch(() => undefined);
    return result;
  };
}

type Lease = { owner: string; until: number };

function readLease(storage: Storage, key: string): Lease | null {
  const text = storage.getItem(key);
  if (!text) return null;
  try {
    return JSON.parse(text) as Lease;
  } catch {
    return null; // not something we wrote: treat the lock as free
  }
}

/** Storage can be missing or refuse writes (private windows, blocked site data). */
function usableStorage(key: string): Storage | null {
  try {
    localStorage.setItem(`${key}:probe`, "1");
    localStorage.removeItem(`${key}:probe`);
    return localStorage;
  } catch {
    return null;
  }
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

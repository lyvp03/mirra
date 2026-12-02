// The guest's cart joins the account's after a sign-in (UC06.3, plan C4 rule 7).
import { createLock, type Lock } from "@/lib/auth/lock";

import type { CartApi } from "./api";
import type { GuestStorage } from "./guest";
import type { MergeAnswer } from "./schemas";

export const MERGE_LOCK = "mirra_cart_merge";

export type MergeOptions = {
  lock?: Lock;
  newKey?: () => string;
};

const defaultLock = createLock(MERGE_LOCK);

/**
 * Sends the browser's lines once, whatever the number of tabs: under a lock, each tab reads the
 * lines again, so the tabs after the first find nothing left to send. The key is kept beside the
 * lines until core-api has answered; a failure leaves both for the next try.
 *
 * @returns core-api's answer, or `null` when there was nothing to merge.
 */
export function mergeGuestCart(
  api: CartApi,
  storage: GuestStorage,
  { lock = defaultLock, newKey = () => crypto.randomUUID() }: MergeOptions = {},
): Promise<MergeAnswer | null> {
  return lock(async () => {
    const saved = storage.read();
    if (!saved.lines.length) return null;
    const key = saved.merge_key ?? newKey();
    if (!saved.merge_key) storage.write({ ...saved, merge_key: key });
    const answer = await api.merge(saved.lines, key);
    // A guest tab may have changed the lines meanwhile: what it added waits for the next merge.
    const sent = (line: { variant_id: string; quantity: number }) =>
      saved.lines.some(
        (item) => item.variant_id === line.variant_id && item.quantity === line.quantity,
      );
    storage.write({ lines: storage.read().lines.filter((line) => !sent(line)), merge_key: null });
    return answer;
  });
}

// incident 655: once an extraction is done, S-NV2-002 reads the page again until the server's `latest` is that upload's
// result, a bounded number of times, then says so (docs/18: bounded retries, and a visible end). Plain timers, no React,
// so the whole wait is tested with fake timers (resultWait.test.ts).

/** How often the page is read again, and how many reads there are in all, the first included. */
export const REFRESH_EVERY_MS = 4_000;
export const REFRESH_TRIES = 8;

export type ResultWaitOptions = {
  /** Reads the page again (router.refresh()). */
  refresh: () => void;
  /** Whether the page's read is now this upload's result (showsUploadResult on the latest render). */
  isFresh: () => boolean;
  /** Called once, when every read has been made and none was the result. */
  onGiveUp: () => void;
  every?: number;
  tries?: number;
};

/**
 * Reads the page once now, whatever it holds (the rest of the screen follows the new artwork too), then every `every`
 * ms while the result is not fresh, `tries` reads in all; after the last read's interval, `onGiveUp` once. Returns a
 * cancel, for a new upload, a retry's new generation, or leaving the screen: nothing is read or reported after it.
 * Once `isFresh()` is true the wait ends for good: it is assumed never to turn false again for the same wait, which
 * holds for showsUploadResult, since an upload's version number only goes from unknown to known.
 */
export function waitForResult({
  refresh,
  isFresh,
  onGiveUp,
  every = REFRESH_EVERY_MS,
  tries = REFRESH_TRIES,
}: ResultWaitOptions): () => void {
  let made = 0;
  let stopped = false;
  let timer: ReturnType<typeof setTimeout> | null = null;
  const read = () => {
    made += 1;
    refresh();
    timer = setTimeout(step, every);
  };
  const step = () => {
    timer = null;
    if (stopped || isFresh()) return;
    if (made >= tries) {
      stopped = true;
      onGiveUp();
      return;
    }
    read();
  };
  read();
  return () => {
    stopped = true;
    if (timer) clearTimeout(timer);
  };
}

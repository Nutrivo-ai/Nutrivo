// incident 655: the bounded wait for an upload's result on S-NV2-002, driven by fake timers (docs/18).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { REFRESH_EVERY_MS, REFRESH_TRIES, waitForResult } from "./resultWait";

const setup = (fresh: () => boolean) => {
  const refresh = vi.fn();
  const onGiveUp = vi.fn();
  const cancel = waitForResult({ refresh, isFresh: fresh, onGiveUp });
  return { refresh, onGiveUp, cancel };
};

describe("the wait for an upload's result (incident 655)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("[incident 655] a read that stays stale: every try is made, then one give-up, then nothing more", () => {
    const { refresh, onGiveUp } = setup(() => false);
    expect(refresh).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(REFRESH_EVERY_MS * (REFRESH_TRIES - 1));
    expect(refresh).toHaveBeenCalledTimes(REFRESH_TRIES);
    expect(onGiveUp).not.toHaveBeenCalled();
    vi.advanceTimersByTime(REFRESH_EVERY_MS);
    expect(onGiveUp).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(REFRESH_EVERY_MS * 20);
    expect(refresh).toHaveBeenCalledTimes(REFRESH_TRIES);
    expect(onGiveUp).toHaveBeenCalledTimes(1);
  });

  it("[incident 655] a read that catches up stops the wait, and never gives up", () => {
    // The third read brings the upload's version back.
    const { refresh, onGiveUp } = setup(() => refresh.mock.calls.length >= 3);
    vi.advanceTimersByTime(REFRESH_EVERY_MS * 2);
    expect(refresh).toHaveBeenCalledTimes(3);
    vi.advanceTimersByTime(REFRESH_EVERY_MS * 20);
    expect(refresh).toHaveBeenCalledTimes(3);
    expect(onGiveUp).not.toHaveBeenCalled();
  });

  it("[incident 655] already fresh: one read for the rest of the screen, then nothing", () => {
    const { refresh, onGiveUp } = setup(() => true);
    vi.advanceTimersByTime(REFRESH_EVERY_MS * 20);
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(onGiveUp).not.toHaveBeenCalled();
  });

  it("[incident 655] cancelled (a retry's new generation, a new upload, leaving): nothing is read or reported after", () => {
    const first = setup(() => false);
    vi.advanceTimersByTime(REFRESH_EVERY_MS * 3);
    first.cancel();
    vi.advanceTimersByTime(REFRESH_EVERY_MS * 20);
    expect(first.refresh).toHaveBeenCalledTimes(4);
    expect(first.onGiveUp).not.toHaveBeenCalled();
    // The next generation starts its own wait from its first read, with every try of its own.
    const second = setup(() => false);
    vi.advanceTimersByTime(REFRESH_EVERY_MS * REFRESH_TRIES);
    expect(second.refresh).toHaveBeenCalledTimes(REFRESH_TRIES);
    expect(second.onGiveUp).toHaveBeenCalledTimes(1);
  });

  it("[incident 655] the wait is bounded: a handful of reads over about half a minute (docs/18)", () => {
    expect(REFRESH_TRIES).toBeGreaterThan(1);
    expect(REFRESH_TRIES * REFRESH_EVERY_MS).toBeLessThanOrEqual(60_000);
  });
});

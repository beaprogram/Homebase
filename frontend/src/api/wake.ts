import { isAxiosError } from 'axios'

/**
 * Requests to a demo server that may be asleep.
 *
 * The free host stops the backend when nobody uses it and starts it again on the next request. A start
 * took more than three minutes on 2026-12-26. One long request would hide every other failure for that
 * whole time, so this sends shorter requests until the server answers or the budget runs out.
 */
export const WAKE = {
  /** Longest total wait before the visitor is told that the server did not start. */
  budgetMs: 300_000,
  /** Longest wait for a single request. */
  attemptMs: 60_000,
  /** Pause before the next request. The last value repeats. */
  pausesMs: [2_000, 4_000, 8_000, 15_000],
}

export interface AttemptOptions {
  signal?: AbortSignal
  timeout: number
}

/** True when the server gave no answer, or its host answered for it while it was starting. */
export const mayBeStarting = (error: unknown): boolean => {
  if (!isAxiosError(error) || error.code === 'ERR_CANCELED') return false
  if (!error.response) return true
  return [502, 503, 504].includes(error.response.status)
}

const pause = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, ms)
    signal?.addEventListener('abort', () => { clearTimeout(timer); resolve() }, { once: true })
  })

export async function untilAwake<T>(
  request: (options: AttemptOptions) => Promise<T>,
  signal?: AbortSignal,
): Promise<T> {
  const deadline = Date.now() + WAKE.budgetMs

  for (let attempt = 0; ; attempt++) {
    try {
      const timeout = Math.min(WAKE.attemptMs, Math.max(1, deadline - Date.now()))
      return await request({ signal, timeout })
    } catch (error) {
      const wait = WAKE.pausesMs[Math.min(attempt, WAKE.pausesMs.length - 1)]
      if (signal?.aborted || !mayBeStarting(error) || Date.now() + wait >= deadline) throw error
      await pause(wait, signal)
      if (signal?.aborted) throw error
    }
  }
}

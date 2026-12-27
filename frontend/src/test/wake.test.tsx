import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { AxiosError, type AxiosRequestConfig, type AxiosResponse } from 'axios'
import client from '../api/client'
import { untilAwake, WAKE } from '../api/wake'
import HomePage from '../pages/HomePage'

const failure = (code: string, status?: number) =>
  new AxiosError('failed', code, undefined, undefined, status ? ({ status } as AxiosResponse) : undefined)

/** A server that starts after `startsAfterMs`. Until then it holds each request until the request times out. */
const sleepingServer = <T,>(startsAfterMs: number, answer: T) => {
  const start = Date.now()
  return vi.fn(({ timeout }: { timeout: number }) =>
    new Promise<T>((resolve, reject) => {
      const untilReady = start + startsAfterMs - Date.now()
      if (untilReady <= timeout) setTimeout(() => resolve(answer), Math.max(0, untilReady))
      else setTimeout(() => reject(failure('ECONNABORTED')), timeout)
    }))
}

beforeEach(() => vi.useFakeTimers())
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks() })

describe('untilAwake', () => {
  it('keeps asking until a server that needs 200 seconds has started', async () => {
    const request = sleepingServer(200_000, 'listings')
    const result = untilAwake(request)
    await vi.advanceTimersByTimeAsync(200_000)

    await expect(result).resolves.toBe('listings')
    expect(request).toHaveBeenCalledTimes(4)
  })

  it('gives up inside the budget when the server never starts', async () => {
    const start = Date.now()
    const request = sleepingServer(Infinity, 'never')
    const outcome = untilAwake(request).catch((error: AxiosError) => ({ code: error.code, after: Date.now() - start }))
    await vi.advanceTimersByTimeAsync(WAKE.budgetMs * 2)

    const { code, after } = (await outcome) as { code: string; after: number }
    expect(code).toBe('ECONNABORTED')
    expect(after).toBeLessThanOrEqual(WAKE.budgetMs)
    expect(request.mock.calls.length).toBeLessThanOrEqual(6)
  })

  it('stays bounded when the host refuses at once', async () => {
    const request = vi.fn(() => Promise.reject(failure('ERR_BAD_RESPONSE', 503)))
    const outcome = untilAwake(request).catch(() => 'gave up')
    await vi.advanceTimersByTimeAsync(WAKE.budgetMs)

    await expect(outcome).resolves.toBe('gave up')
    expect(request.mock.calls.length).toBeLessThan(25)
  })

  it('does not repeat a request that the server answered', async () => {
    const request = vi.fn(() => Promise.reject(failure('ERR_BAD_REQUEST', 400)))

    await expect(untilAwake(request)).rejects.toThrow()
    expect(request).toHaveBeenCalledOnce()
  })

  it('stops when the visitor starts another search', async () => {
    const controller = new AbortController()
    const request = vi.fn(() => Promise.reject(failure('ERR_NETWORK')))
    const outcome = untilAwake(request, controller.signal).catch(() => 'stopped')
    await vi.advanceTimersByTimeAsync(100)
    controller.abort()

    await expect(outcome).resolves.toBe('stopped')
    expect(request).toHaveBeenCalledOnce()
  })
})

describe('the first visit to a sleeping demo', () => {
  const listing = {
    id: 1, title: 'Bright 1BR in the Annex', description: '', address: '', neighbourhood: 'Annex', price: 1850,
    bedrooms: 1, bathrooms: 1, sqft: 600, type: 'RENTAL', latitude: 0, longitude: 0, source: 'seed', createdAt: '',
  }
  const page = { content: [listing], totalElements: 1, totalPages: 1, number: 0, size: 18 }

  const open = () => render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter><HomePage /></MemoryRouter>
    </QueryClientProvider>,
  )

  it('explains the wait, then shows the listings without another click', async () => {
    const server = sleepingServer(200_000, { data: page })
    vi.spyOn(client, 'get').mockImplementation((_url: string, config?: AxiosRequestConfig) =>
      server({ timeout: config!.timeout! }) as never)
    open()

    await act(() => vi.advanceTimersByTimeAsync(6_000))
    expect(screen.getByText(/It is starting now/)).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(60_000))
    expect(screen.getByText(/Still starting/)).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    await act(() => vi.advanceTimersByTimeAsync(140_000))
    expect(screen.getByText('Bright 1BR in the Annex')).toBeInTheDocument()
  })

  it('offers a way forward when the server never starts', async () => {
    const server = sleepingServer(Infinity, { data: page })
    vi.spyOn(client, 'get').mockImplementation((_url: string, config?: AxiosRequestConfig) =>
      server({ timeout: config!.timeout! }) as never)
    open()
    await act(() => vi.advanceTimersByTimeAsync(WAKE.budgetMs + 1_000))

    expect(screen.getByRole('alert')).toHaveTextContent('did not answer in time')
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'see the project page' })).toBeInTheDocument()
  })
})

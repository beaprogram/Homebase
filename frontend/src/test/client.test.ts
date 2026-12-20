import { beforeEach, describe, expect, it } from 'vitest'
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios'
import { attachToken, endExpiredSession } from '../api/client'
import { useAuthStore } from '../store/authStore'

const request = (url: string): InternalAxiosRequestConfig => ({ url, headers: new AxiosHeaders() })

const failure = (url: string, status: number) =>
  new AxiosError('failed', undefined, request(url), undefined, {
    status, statusText: '', data: null, headers: {}, config: request(url),
  })

describe('API client session handling', () => {
  beforeEach(() => useAuthStore.getState().login('stored-token', { email: 'a@example.com', name: 'A' }))

  it('sends the token only where an account is needed', () => {
    expect(attachToken(request('/api/listings')).headers.Authorization).toBeUndefined()
    expect(attachToken(request('/api/auth/login')).headers.Authorization).toBeUndefined()
    expect(attachToken(request('/api/saved-listings/3')).headers.Authorization).toBe('Bearer stored-token')
  })

  it('signs the visitor out when the API refuses their session', async () => {
    await expect(endExpiredSession(failure('/api/saved-listings', 403))).rejects.toThrow()
    expect(useAuthStore.getState().isAuthenticated()).toBe(false)
  })

  it('keeps the session when something else fails', async () => {
    await expect(endExpiredSession(failure('/api/saved-listings', 500))).rejects.toThrow()
    await expect(endExpiredSession(failure('/api/auth/login', 401))).rejects.toThrow()
    expect(useAuthStore.getState().isAuthenticated()).toBe(true)
  })
})

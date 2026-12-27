import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios'
import { useAuthStore } from '../store/authStore'

const client = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? '/',
  // Long enough for a sleeping free-tier backend to start (over 3 minutes on 2026-12-26), but not endless: without a limit, a backend
  // that never answers leaves the page on its loading state for good.
  timeout: 240_000,
  headers: { 'Content-Type': 'application/json' },
})

// Browsing and signing in are public. Sending a stored token with them would let an old session break
// pages that need no account.
const needsAccount = (config?: InternalAxiosRequestConfig) =>
  config?.url?.startsWith('/api/saved-listings') ?? false

export const attachToken = (config: InternalAxiosRequestConfig) => {
  const { token } = useAuthStore.getState()
  if (token && needsAccount(config)) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
}

// The API answers 403, not 401, when a token is missing, expired or no longer valid.
export const endExpiredSession = (err: AxiosError) => {
  const status = err.response?.status
  if (needsAccount(err.config) && (status === 401 || status === 403)) {
    useAuthStore.getState().logout()
  }
  return Promise.reject(err)
}

client.interceptors.request.use(attachToken)
client.interceptors.response.use((res) => res, endExpiredSession)

export default client

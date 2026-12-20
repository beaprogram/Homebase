import axios from 'axios'

const client = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? '/',
  // Long enough for a sleeping free-tier backend to start, but not endless: without a limit, a backend
  // that never answers leaves the page on its loading state for good.
  timeout: 150_000,
  headers: { 'Content-Type': 'application/json' },
})

client.interceptors.request.use((config) => {
  const token = localStorage.getItem('hb_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

client.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response?.status === 401) {
      localStorage.removeItem('hb_token')
      localStorage.removeItem('hb_user')
      window.location.href = '/login'
    }
    return Promise.reject(err)
  },
)

export default client

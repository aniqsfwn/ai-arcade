// One way to call the arcade API from the page, with plain-language errors.
// A 401 triggers one refresh of the session; a 429 reads Retry-After and says how long to wait.

export interface ApiFailure {
  status: number
  message: string
  fields: Record<string, string>
  retryAfter?: number
}

const FALLBACK: Record<number, string> = {
  401: 'Please sign in.',
  404: 'That could not be found.',
  413: 'That request is too large.',
  502: 'The game had a problem. Your game is saved; please try again.',
  503: 'The game is not available right now. Please try again in a moment.',
  504: 'The game is taking too long to answer. Please try again.',
}

export function toFailure(error: unknown): ApiFailure {
  const response = (error as { response?: Response & { _data?: any } }).response
  const status = response?.status ?? 0
  const data = response?._data ?? {}
  const retryAfter = Number(response?.headers.get('retry-after')) || undefined
  let message = typeof data.error === 'string' ? data.error : FALLBACK[status]
  if (status === 429) message = `Too many tries. Try again in ${retryAfter ?? 'a few'} seconds.`
  if (!status) message = 'The arcade cannot be reached. Check your connection and try again.'
  return { status, message: message ?? 'Something went wrong. Please try again.', fields: data.fields ?? {}, retryAfter }
}

export function useApi() {
  const requestFetch = useRequestFetch()

  async function call<T>(path: string, options: { method?: 'GET' | 'POST' | 'DELETE'; body?: unknown } = {}): Promise<T> {
    // The catch-all proxy route returns raw bytes, so Nuxt cannot infer the gateway's reply type: we state it.
    const run = () =>
      requestFetch(`/api/${path}`, { method: options.method ?? 'GET', body: options.body as any }) as unknown as Promise<T>
    try {
      return await run()
    } catch (error) {
      const failure = toFailure(error)
      const canRefresh = import.meta.client && failure.status === 401 && !path.startsWith('auth/')
      if (canRefresh) {
        try {
          await requestFetch('/api/auth/refresh', { method: 'POST' })
          return await run()
        } catch {
          throw failure
        }
      }
      throw failure
    }
  }

  return { call }
}

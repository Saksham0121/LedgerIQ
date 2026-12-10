import createClient, { type Middleware } from 'openapi-fetch'
import type { components, paths } from './schema'

export type Schemas = components['schemas']

const TOKEN_KEY = 'ledgeriq.token'

// shortcut: the JWT lives in localStorage (readable by any XSS); move to an httpOnly cookie if the app ever renders untrusted HTML.
export const auth = {
  token: () => localStorage.getItem(TOKEN_KEY),
  save: (token: string) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
}

const withAuth: Middleware = {
  onRequest({ request }) {
    const token = auth.token()
    if (token) request.headers.set('Authorization', `Bearer ${token}`)
    return request
  },
  onResponse({ request, response }) {
    // An expired or revoked token: start over at login. The login call itself reports its own 401.
    if (response.status === 401 && !request.url.endsWith('/api/auth/login')) {
      auth.clear()
      if (window.location.pathname !== '/login') window.location.assign('/login')
    }
    return response
  },
}

export const api = createClient<paths>({ baseUrl: window.location.origin })
api.use(withAuth)

export class ApiError extends Error {
  readonly status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

/** FastAPI errors carry `detail` as a string, or as a list of validation errors. */
function detailOf(error: unknown): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d) => d?.msg ?? String(d)).join('; ')
  return 'Something went wrong'
}

/** Turns an openapi-fetch result into data, or throws an ApiError with the server's message. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result
  try {
    result = await call
  } catch {
    throw new ApiError('Could not reach the server', 0)
  }
  if (result.error !== undefined || !result.response.ok) {
    throw new ApiError(detailOf(result.error), result.response.status)
  }
  return result.data as T
}

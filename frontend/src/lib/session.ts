import { useQuery } from '@tanstack/react-query'
import { api, auth, unwrap } from '@/api/client'

/** Can we use the app? With AUTH_REQUIRED=false the API knows us without a token, so ask it before showing a login. */
export function useSession(): 'checking' | 'in' | 'out' {
  const hasToken = auth.token() !== null
  const me = useQuery({ queryKey: ['me'], queryFn: () => unwrap(api.GET('/api/auth/me')), enabled: !hasToken, staleTime: Infinity })
  if (hasToken || me.data) return 'in'
  return me.isPending ? 'checking' : 'out'
}

/** What the signed-in user may do. The API enforces the same rules; this only hides buttons. */
export function useRole() {
  const me = useQuery({ queryKey: ['me'], queryFn: () => unwrap(api.GET('/api/auth/me')), staleTime: Infinity })
  const role = me.data?.role
  return { canReview: role === 'admin' || role === 'reviewer', isAdmin: role === 'admin' }
}

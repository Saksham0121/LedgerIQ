import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'
import { api, auth, unwrap } from '@/api/client'
import { Loading } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useSession } from '@/lib/session'
import { useTitle } from '@/lib/use-title'

export function LoginPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  useTitle('Sign in')
  const target: string = useLocation().state?.from ?? '/' // set by RequireAuth, so a shared link survives signing in
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  // A public demo server shares a read-only login here; anywhere else this answers 404.
  const demo = useQuery({ queryKey: ['demo-account'], queryFn: () => unwrap(api.GET('/api/auth/demo')), retry: false, staleTime: Infinity })
  const login = useMutation({
    mutationFn: (account: { email: string; password: string }) => unwrap(api.POST('/api/auth/login', { body: account })),
    onSuccess: (token) => {
      auth.save(token.access_token)
      queryClient.removeQueries({ queryKey: ['me'] }) // the role may be someone else's after an expired session
      navigate(target, { replace: true })
    },
  })

  const session = useSession()
  if (session === 'checking') return <Loading />
  if (session === 'in') return <Navigate to={target} replace />

  const submit = (event: FormEvent) => {
    event.preventDefault()
    login.mutate({ email, password })
  }

  return (
    <main className="flex min-h-svh items-center justify-center p-4">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <h1 className="text-2xl font-medium">LedgerIQ</h1>
          <CardDescription>Sign in to review your ledger.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="grid gap-4">
            <div className="grid gap-1.5">
              <Label htmlFor="email">Email</Label>
              <Input id="email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="password">Password</Label>
              <Input id="password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
            </div>
            {login.error && (
              <p role="alert" className="text-sm text-destructive">
                {login.error.message}
              </p>
            )}
            <Button type="submit" disabled={login.isPending}>
              {login.isPending ? 'Signing in…' : 'Sign in'}
            </Button>
          </form>
          {demo.data && (
            <div className="mt-6 grid gap-2 rounded-md border bg-muted/40 p-3 text-sm">
              <p className="font-medium">Try the demo</p>
              <p className="text-muted-foreground">
                A read-only account on a made-up company: <span className="font-mono text-foreground">{demo.data.email}</span> with password{' '}
                <span className="font-mono text-foreground">{demo.data.password}</span>
              </p>
              <Button variant="outline" disabled={login.isPending} onClick={() => login.mutate(demo.data)}>
                Sign in to the demo
              </Button>
            </div>
          )}
        </CardContent>
      </Card>
    </main>
  )
}

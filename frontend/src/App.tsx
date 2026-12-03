import { useEffect, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

type Health = { status: 'ok' | 'degraded'; checks: Record<string, 'ok' | 'down'> }
type ServiceState = 'ok' | 'down' | 'checking'

async function fetchHealth(): Promise<Health | null> {
  try {
    const res = await fetch('/api/health')
    // 503 still carries a JSON body describing which dependency is down
    return (await res.json()) as Health
  } catch {
    return null
  }
}

function StatusCard({ name, state }: { name: string; state: ServiceState }) {
  const variant = state === 'ok' ? 'default' : state === 'down' ? 'destructive' : 'secondary'
  return (
    <Card>
      <CardHeader>
        <CardTitle>{name}</CardTitle>
      </CardHeader>
      <CardContent>
        <Badge variant={variant}>{state}</Badge>
      </CardContent>
    </Card>
  )
}

export default function App() {
  const [health, setHealth] = useState<Health | null | undefined>(undefined)

  useEffect(() => {
    let active = true
    const load = () => fetchHealth().then((h) => active && setHealth(h))
    load()
    const id = setInterval(load, 10_000)
    return () => {
      active = false
      clearInterval(id)
    }
  }, [])

  const apiState: ServiceState = health === undefined ? 'checking' : health ? 'ok' : 'down'
  const dep = (key: string): ServiceState =>
    health === undefined ? 'checking' : (health?.checks[key] ?? 'down')

  return (
    <main className="mx-auto max-w-3xl px-4 py-12">
      <h1 className="text-3xl font-semibold tracking-tight">LedgerIQ</h1>
      <p className="mt-1 text-muted-foreground">System status</p>
      <section className="mt-8 grid gap-4 sm:grid-cols-3">
        <StatusCard name="API" state={apiState} />
        <StatusCard name="Database" state={dep('db')} />
        <StatusCard name="Redis" state={dep('redis')} />
      </section>
    </main>
  )
}

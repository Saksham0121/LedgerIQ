import { useEffect, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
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

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

// Enqueue a no-op job and poll until the worker finishes it (max ~15s).
async function runTestJob(): Promise<string> {
  const res = await fetch('/api/system/ping', { method: 'POST' })
  if (!res.ok) return `Could not enqueue job (HTTP ${res.status})`
  const { job_id } = (await res.json()) as { job_id: string }
  for (let i = 0; i < 30; i++) {
    await sleep(500)
    const job = (await (await fetch(`/api/system/ping/${job_id}`)).json()) as { status: string }
    if (job.status === 'finished') return 'Worker finished the test job'
    if (job.status === 'failed') return 'Test job failed - check the worker logs'
  }
  return 'No worker picked up the job - is the worker running?'
}

function QueueCheck() {
  const [message, setMessage] = useState<string>()
  const [running, setRunning] = useState(false)

  const run = async () => {
    setRunning(true)
    setMessage(undefined)
    try {
      setMessage(await runTestJob())
    } catch {
      setMessage('Request failed - is the API reachable?')
    } finally {
      setRunning(false)
    }
  }

  return (
    <section className="mt-8 flex items-center gap-4">
      <Button onClick={run} disabled={running}>
        {running ? 'Running…' : 'Run test job'}
      </Button>
      {message && (
        <p role="status" className="text-sm text-muted-foreground">
          {message}
        </p>
      )}
    </section>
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
      <QueueCheck />
    </main>
  )
}

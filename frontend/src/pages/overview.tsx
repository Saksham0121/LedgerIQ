import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { api, unwrap } from '@/api/client'
import { Empty, ErrorState, Loading, PageHeader } from '@/components/states'
import { buttonVariants } from '@/components/ui/button'
import { Card, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useSelectedDataset } from '@/lib/dataset'
import { money, number } from '@/lib/format'

type Kpis = { transactions: number; spend: number; findings: number; cases: number; at_risk: number; open_cases: number; high_severity_cases: number }

// shortcut: KPI cards only; the charts and top cases come with the Day 12 dashboard.
export function OverviewPage() {
  const [datasetId] = useSelectedDataset()
  const overview = useQuery({
    queryKey: ['overview', datasetId],
    enabled: datasetId !== null,
    queryFn: async () =>
      (await unwrap(api.GET('/api/datasets/{dataset_id}/overview', { params: { path: { dataset_id: datasetId! } } }))) as { kpis: Kpis },
  })

  const header = <PageHeader title="Overview" />
  if (datasetId === null)
    return (
      <>
        {header}
        <Empty title="No data yet">
          <Link className={buttonVariants()} to="/datasets">Go to datasets</Link>
        </Empty>
      </>
    )
  if (overview.isPending) return <>{header}<Loading /></>
  if (overview.error) return <>{header}<ErrorState error={overview.error} action={<Link className={buttonVariants({ variant: 'outline', size: 'sm' })} to="/datasets">Go to datasets</Link>} /></>

  const k = overview.data.kpis
  const cards = [
    ['Money at risk', money(k.at_risk)],
    ['Cases', number(k.cases)],
    ['High severity cases', number(k.high_severity_cases)],
    ['Total spend', money(k.spend)],
    ['Transactions', number(k.transactions)],
    ['Findings', number(k.findings)],
  ]
  return (
    <>
      {header}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {cards.map(([label, value]) => (
          <Card key={label}>
            <CardHeader>
              <CardDescription>{label}</CardDescription>
              <CardTitle className="text-2xl tabular-nums">{value}</CardTitle>
            </CardHeader>
          </Card>
        ))}
      </div>
    </>
  )
}

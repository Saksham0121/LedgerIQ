import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { api, unwrap } from '@/api/client'
import { BarList } from '@/components/bar-list'
import { SeverityBadge } from '@/components/case-badges'
import { MonthlyChart } from '@/components/monthly-chart'
import { ExportButtons } from '@/components/export-buttons'
import { Empty, ErrorState, Loading, PageHeader } from '@/components/states'
import { buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useOverview, useRules } from '@/lib/case-queries'
import { caseTitle, detectorLabel, type Overview, type Rules } from '@/lib/cases'
import { useSelectedDataset } from '@/lib/dataset'
import { money, moneyShort, number } from '@/lib/format'

const TOP_BARS = 8

function Kpi({ label, value, exact, note }: { label: string; value: string; exact?: string; note: string }) {
  return (
    <Card>
      <CardHeader>
        <CardDescription>{label}</CardDescription>
        <p className="text-3xl font-medium" title={exact}>
          {value}
        </p>
        <p className="text-xs text-muted-foreground">{note}</p>
      </CardHeader>
    </Card>
  )
}

function Section({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  )
}

function AtRisk({ rows, filter, label }: { rows: Overview['at_risk_by_department']; filter: string; label: (name: string) => string }) {
  const hidden = rows.length - TOP_BARS
  return (
    <>
      <BarList
        bars={rows.slice(0, TOP_BARS).map((r) => ({
          name: r.name,
          label: label(r.name),
          value: r.exposure,
          display: moneyShort(r.exposure),
          note: `${number(r.cases)} ${r.cases === 1 ? 'case' : 'cases'}`,
          to: `/findings?${new URLSearchParams({ [filter]: r.name })}`,
        }))}
      />
      {hidden > 0 && <p className="mt-2 text-xs text-muted-foreground">{hidden} smaller ones not shown</p>}
    </>
  )
}

function TopCases({ datasetId, rules }: { datasetId: number; rules: Rules }) {
  const top = useQuery({
    queryKey: ['cases', datasetId, 'top'],
    queryFn: () => unwrap(api.GET('/api/cases', { params: { query: { dataset_id: datasetId, limit: 5 } } })),
  })
  if (top.isPending) return <Loading />
  if (top.error) return <ErrorState error={top.error} />
  return (
    <ol className="divide-y">
      {top.data.items.map((c, i) => (
        <li key={c.id}>
          <Link
            to={`/cases/${c.id}`}
            className="-mx-2 flex items-center gap-3 rounded-md px-2 py-3 outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            <span className="w-4 text-muted-foreground tabular-nums">{i + 1}</span>
            <span className="min-w-0 flex-1">
              <span className="block font-medium">{caseTitle(c, rules)}</span>
              <span className="text-xs text-muted-foreground">
                {c.entity} · {c.department ?? 'No department'} · {c.findings} {c.findings === 1 ? 'transaction' : 'transactions'}
              </span>
            </span>
            <SeverityBadge severity={c.severity} />
            <span className="w-20 text-right font-medium tabular-nums">{money(Number(c.exposure))}</span>
          </Link>
        </li>
      ))}
    </ol>
  )
}

export function OverviewPage() {
  const [datasetId] = useSelectedDataset()
  const overview = useOverview(datasetId)
  const rules = useRules()

  const toDatasets = <Link className={buttonVariants({ variant: 'outline' })} to="/datasets">Go to datasets</Link>
  const exportable = datasetId !== null && Boolean(overview.data?.kpis.cases)
  const header = (
    <PageHeader
      title="Overview"
      description="Where the money at risk is, and what to look at first."
      actions={exportable && <ExportButtons datasetId={datasetId!} />}
    />
  )
  if (datasetId === null) return <>{header}<Empty title="No data yet">{toDatasets}</Empty></>
  if (overview.isPending) return <>{header}<Loading /></>
  if (overview.error) return <>{header}<ErrorState error={overview.error} action={toDatasets} /></>

  const { kpis: k, monthly, at_risk_by_department, at_risk_by_detector, dataset } = overview.data
  if (k.cases === 0)
    return (
      <>
        {header}
        <Empty title={dataset.status === 'analyzed' ? 'Nothing suspicious was found' : 'This dataset has not been analysed yet'}>{toDatasets}</Empty>
      </>
    )

  return (
    <>
      {header}
      <div className="grid gap-4">
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <Kpi label="Money at risk" value={moneyShort(k.at_risk)} exact={money(k.at_risk)} note={`across ${number(k.findings)} flagged transactions`} />
          <Kpi label="Cases to review" value={number(k.open_cases)} note={`of ${number(k.cases)}, ${number(k.high_severity_cases)} high severity`} />
          <Kpi label="Share of spend flagged" value={k.spend > 0 ? `${((k.at_risk / k.spend) * 100).toFixed(1)}%` : '–'} note="money at risk ÷ total spend" />
          <Kpi label="Total spend" value={moneyShort(k.spend)} exact={money(k.spend)} note={`${number(k.transactions)} transactions`} />
        </div>
        <Section title="Start here: top 5 cases" description="Highest risk score first.">
          <TopCases datasetId={datasetId} rules={rules} />
          <Link to="/findings" className="mt-3 inline-block text-sm underline underline-offset-4">
            See all {number(k.cases)} cases
          </Link>
        </Section>
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <Section title="Money at risk by department">
            <AtRisk rows={at_risk_by_department} filter="department" label={(name) => (name === 'unknown' ? 'No department' : name)} />
          </Section>
          <Section title="Money at risk by problem type" description="Each case counts once, under its main problem.">
            <AtRisk rows={at_risk_by_detector} filter="detector" label={(name) => detectorLabel(name, rules)} />
          </Section>
        </div>
        <Section title="Spend and flagged money by month">
          <MonthlyChart data={monthly} />
        </Section>
      </div>
    </>
  )
}
